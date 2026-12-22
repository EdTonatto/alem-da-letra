import io
import base64
import tempfile
import time
import unittest
import uuid
import wave
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from studio import app as backend
from studio.heygen import HeyGen, HeyGenError, FREE, STS, error_message, prepare_sts_audio
import httpx

VOICE = {"voice_id": "mock-voice", "name": "Eduardo — Além da Letra", "mode":"instant", "language":"pt"}

class FakeHeyGen(HeyGen):
    def __init__(self):
        super().__init__("secret-test-key")
        self.requests = 0
    def voices(self):
        return [VOICE]
    def request(self, method, path, **kwargs):
        self.requests += 1
        assert method == "POST"
        if path == "/sts":
            payload=kwargs["json"]
            assert payload["model_id"]==STS and payload["voice_id"]=="mock-voice"
            assert payload["remove_background_noise"] is True
            assert payload["audio"]["type"]=="base64" and payload["audio"]["media_type"]=="audio/wav"
            assert uuid.UUID(kwargs["headers"]["Idempotency-Key"])
            with wave.open(io.BytesIO(base64.b64decode(payload["audio"]["data"])), "rb") as wav:
                assert wav.getframerate()==24000 and wav.getnchannels()==1
            return {"data":{"audio_url":"https://files.heygen.ai/test.wav","duration":.1}}, "request-sts"
        assert path == "/tts"
        assert kwargs["json"]["model"] == FREE
        assert kwargs["json"]["language"] == "pt"
        assert kwargs["json"]["voice_id"] == "mock-voice"
        assert kwargs["json"]["text"] == "Olá, pessoal."
        return {"data":{"audio_url":"https://files.heygen.ai/test.wav","duration":.1}}, "request-test"

def fake_download(url, target):
    with wave.open(str(target), "wb") as out:
        out.setnchannels(1);out.setsampwidth(2);out.setframerate(44100);out.writeframes(b"\0\0"*4410)

class StudioTests(unittest.TestCase):
    def test_flow(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(backend, "DATA", Path(temp)), patch.object(backend, "client", FakeHeyGen()) as provider, patch("studio.heygen.download_audio", side_effect=fake_download):
            with TestClient(backend.app,base_url="http://127.0.0.1:8767") as client:
                self.assertEqual(client.get("/").status_code,200)
                self.assertEqual(client.get("/api/voices").json(), [VOICE])
                self.assertNotIn("secret-test-key",client.get("/api/status").text)
                data = {"id":str(uuid.uuid4()),"title":"Teste", "text":"Olá, pessoal.","voice_id":"mock-voice","model":FREE,"confirm_usage":True}
                headers={"X-Studio-Client":"local"}
                self.assertEqual(client.post("/api/jobs",json=data).status_code,403)
                self.assertEqual(client.post("/api/jobs",json={**data,"confirm_usage":False},headers=headers).status_code,422)
                self.assertEqual(client.post("/api/jobs",json={**data,"text":"x"*10001},headers=headers).status_code,422)
                self.assertEqual(client.post("/api/jobs",json={**data,"voice_id":"unknown"},headers=headers).status_code,400)
                self.assertEqual(client.post("/api/jobs",json=data,headers=headers).status_code,202)
                for _ in range(100):
                    job=client.get("/api/jobs/"+data["id"]).json()
                    if job["status"] in ("done","error"):break
                    time.sleep(.1)
                self.assertEqual(job["status"],"done",job)
                for fmt in ("mp3","wav"):
                    audio=client.get(f"/api/jobs/{data['id']}/audio/{fmt}?download=true")
                    self.assertEqual(audio.status_code,200)
                    self.assertGreater(len(audio.content),100)
                self.assertEqual(client.post("/api/jobs",json=data,headers=headers).status_code,202)
                self.assertEqual(provider.requests,1)
                self.assertEqual(len(client.get("/api/jobs").json()),1)
    def test_delete_narration_preserves_usage_and_other_files(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(backend, "DATA", Path(temp)), TestClient(
                backend.app, base_url="http://127.0.0.1:8767", headers={"X-Studio-Client": "local"}) as client:
            from datetime import datetime, timezone
            root = Path(temp)
            id, queued = str(uuid.uuid4()), str(uuid.uuid4())
            job = dict(id=id, title="Old", text="Test", kind="tts", status="done",
                       duration=10, created_at=datetime.now(timezone.utc).isoformat())
            backend.save(job)
            backend.save({**job, "id":queued, "status":"queued"})
            (root / id).mkdir()
            (root / id / "audio.wav").write_bytes(b"wav")
            (root / id / "audio.mp3").write_bytes(b"mp3")
            unrelated = root / "other.wav"
            unrelated.write_bytes(b"keep")
            self.assertEqual(client.delete("/api/jobs/" + queued).status_code, 409)
            self.assertEqual(client.delete("/api/jobs/" + id).status_code, 200)
            self.assertFalse((root / id).exists())
            self.assertTrue(unrelated.exists())
            self.assertEqual([j["id"] for j in client.get("/api/jobs").json()], [queued])
            self.assertEqual(client.get("/api/jobs/" + id).status_code, 404)
            self.assertEqual(client.get("/api/jobs/" + id + "/audio/wav").status_code, 404)
            self.assertEqual(client.delete("/api/jobs/" + id).status_code, 404)
            record = backend.get_job(id, include_deleted=True)
            self.assertNotIn("text", record)
            self.assertEqual(record["character_count"], 4)
            summary = backend.usage.local_summary([], [record], 30)
            self.assertEqual(summary["heygen"]["completed"], 1)
            self.assertEqual(summary["heygen"]["characters"], 4)
            self.assertEqual(client.post("/api/jobs", json={"id":id,"text":"Test","voice_id":"voice","confirm_usage":True}).status_code,409)

    def test_sts_flow(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(backend, "DATA", Path(temp)), patch.object(backend, "client", FakeHeyGen()) as provider, patch("studio.heygen.download_audio", side_effect=fake_download):
            with TestClient(backend.app,base_url="http://127.0.0.1:8767") as client:
                raw=io.BytesIO()
                with wave.open(raw,"wb") as w:
                    w.setnchannels(2); w.setsampwidth(2); w.setframerate(48000); w.writeframes(b"\0"*48000*4)
                headers={"X-Studio-Client":"local"}
                data={"id":str(uuid.uuid4()),"title":"Teste STS","voice_id":"mock-voice","remove_background_noise":"true","confirm_usage":"true"}
                files={"audio":("take.wav",raw.getvalue(),"audio/wav")}
                self.assertEqual(client.post("/api/sts",data=data,files=files).status_code,403)
                self.assertEqual(client.post("/api/sts",data={**data,"confirm_usage":"false"},files=files,headers=headers).status_code,400)
                with patch.object(provider,"voices",return_value=[{**VOICE,"mode":"professional"}]):
                    self.assertEqual(client.post("/api/sts",data=data,files=files,headers=headers).status_code,400)
                self.assertEqual(client.post("/api/sts",data=data,files={"audio":("bad.mp3",b"not audio","audio/mpeg")},headers=headers).status_code,400)
                self.assertEqual(provider.requests,0)
                response=client.post("/api/sts",data=data,files=files,headers=headers)
                self.assertEqual(response.status_code,202,response.text)
                for _ in range(100):
                    job=client.get("/api/jobs/"+data["id"]).json()
                    if job["status"] in ("done","error"):break
                    time.sleep(.1)
                self.assertEqual(job["status"],"done",job)
                self.assertEqual(job["kind"],"sts")
                self.assertEqual(job["source_duration"],1)
                self.assertFalse((Path(temp)/job["id"]/"input.wav").exists())
                self.assertNotIn("base64",str(job))
                for fmt in ("mp3","wav"):
                    self.assertEqual(client.get(f"/api/jobs/{job['id']}/audio/{fmt}").status_code,200)
                self.assertEqual(client.post("/api/sts",data=data,files=files,headers=headers).status_code,202)
                self.assertEqual(provider.requests,1)
    def test_sts_duration(self):
        with tempfile.TemporaryDirectory() as temp:
            src=Path(temp)/"long.wav"; output=Path(temp)/"out.wav"
            with wave.open(str(src),"wb") as w:
                w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000);w.writeframes(b"\0\0"*8000*301)
            with self.assertRaisesRegex(HeyGenError,"5 minutos"):
                prepare_sts_audio(src,output)
    def test_sts_idempotency_header(self):
        with patch("studio.heygen.httpx.Client") as fake:
            context=fake.return_value.__enter__.return_value
            context.request.return_value=httpx.Response(200,json={"data":{}})
            HeyGen("key").request("POST","/sts",headers={"Idempotency-Key":"test"},json={})
            self.assertEqual(context.request.call_args.kwargs["headers"],{"x-api-key":"key","Idempotency-Key":"test"})
    def test_errors(self):
        self.assertIn("Cota gratuita",error_message(httpx.Response(402,json={"error":{"code":"insufficient_credit"}})))
        self.assertIn("Limite",error_message(httpx.Response(429)))
    def test_voice_pagination(self):
        fake=HeyGen("test")
        with patch.object(fake,"request",side_effect=[({"data":[VOICE],"has_more":True,"next_token":"abc"},""),({"data":[{**VOICE,"status":"ACTIVE"}],"has_more":False},"")]) as req:
            self.assertEqual(len(fake.voices()),1)
            self.assertEqual(req.call_args.kwargs["params"]["token"],"abc")
    def test_no_key(self):
        with self.assertRaises(HeyGenError): HeyGen("").voices()
if __name__=="__main__":unittest.main()
