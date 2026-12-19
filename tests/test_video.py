import io
import json
import math
import os
import shutil
import struct
import tempfile
import time
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from studio import video, video_routes
from studio import app as studio_app

def wav_bytes(seconds=3, frequency=400):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000)
        f.writeframes(b"".join(struct.pack("<h", int(1500*math.sin(2*math.pi*frequency*i/16000))) for i in range(int(seconds*16000))))
    return buffer.getvalue()

TIMELINE = {"segments": [
    {"type":"music", "start":0, "end":.7, "music_start":0, "captions":[{"start":0,"end":.6,"text":"Trecho musical"}]},
    {"type":"narration","start":.5,"end":1.4,"music_start":.7,"captions":[{"start":0,"end":.9,"text":"Uma fala de teste"}]}
], "notes":"Exemplo"}

class VideoTests(unittest.TestCase):
    def test_validation(self):
        _, total = video.validate_timeline(TIMELINE, {"music":3,"narration":3})
        self.assertEqual(total, 1.6)
        bad = json.loads(json.dumps(TIMELINE)); bad["segments"][0]["end"]=4
        with self.assertRaises(ValueError): video.validate_timeline(bad, {"music":3,"narration":3})
        bad = json.loads(json.dumps(TIMELINE)); bad["segments"][0]["captions"][0]["end"]=2
        with self.assertRaises(ValueError): video.validate_timeline(bad, {"music":3,"narration":3})

    def test_caption_markers_removed_from_srt(self):
        value=json.loads(json.dumps(TIMELINE))
        value["segments"][0]["captions"][0]["text"]="[MÚSICA] Trecho musical"
        timeline,total=video.validate_timeline(value,{"music":3,"narration":3})
        self.assertEqual(timeline.segments[0].captions[0].text,"Trecho musical")
        with tempfile.TemporaryDirectory() as td:
            video.captions(Path(td),timeline,{"title":"Teste","artist":"Artista"},total)
            self.assertNotIn("[MÚSICA]",(Path(td)/"legendas.srt").read_text())
        value["segments"][1]["captions"][0]["text"]="[MÚSICA] Fala"
        with self.assertRaises(ValueError):
            video.validate_timeline(value,{"music":3,"narration":3})

    def test_openai_structured_output(self):
        import httpx
        body={"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":json.dumps(TIMELINE)}]}],"usage":{"input_tokens":200}}
        with patch("studio.video.httpx.post", return_value=httpx.Response(200,json=body)) as post:
            t,u=video.plan({"model":"gpt-6.1-terra","script":"Roteiro","durations":{"music":3,"narration":3}},{"music":[],"narration":[]},"fake")
            self.assertEqual(t,TIMELINE);self.assertEqual(u["input_tokens"],200)
            payload=post.call_args.kwargs["json"]
            self.assertFalse(payload["store"])
            self.assertEqual(payload["text"]["format"]["type"],"json_schema")
            required=payload["text"]["format"]["schema"]["$defs"]["PlannedSegment"]["required"]
            self.assertIn("output_start",required)
            self.assertIn("output_end",required)

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg system binary required")
    def test_manual_route_render(self):
        with tempfile.TemporaryDirectory() as td:
            data=Path(td)
            with patch.object(studio_app,"DATA",data), patch.object(video_routes,"DATA",data), patch.object(video_routes,"PROJECTS",data/"videos"):
                with TestClient(studio_app.app, base_url="http://127.0.0.1:8767", headers={"X-Studio-Client":"local"}) as client:
                    create=client.post("/api/video/projects",data={"title":"Teste","artist":"Artista","automatic":"false"},
                        files={"music":("song.wav",wav_bytes(), "audio/wav"),
                               "narration":("voice.wav",wav_bytes(frequency=700),"audio/wav")})
                    self.assertEqual(create.status_code,202,create.text)
                    id=create.json()["id"]; path="/api/video/projects/"+id
                    def wait():
                        limit=time.monotonic()+60
                        while time.monotonic()<limit:
                            p=client.get(path).json()
                            if p["status"] not in {"queued","analyzing","rendering"}:return p
                            time.sleep(.1)
                        self.fail("Timeout")
                    p=wait();self.assertEqual(p["status"],"ready",p)
                    self.assertAlmostEqual(p["durations"]["music"],3)
                    self.assertEqual(p["music_fade_seconds"],video.DEFAULT_MUSIC_FADE)
                    self.assertEqual(p["music_bed_mode"],"continuous")
                    saved=client.post(path+"/timeline",json={"timeline":TIMELINE,"music_volume":.025,"music_fade_seconds":.8,"music_bed_mode":"manual"})
                    self.assertEqual(saved.status_code,200,saved.text)
                    self.assertEqual(saved.json()["music_fade_seconds"],.8)
                    self.assertEqual(saved.json()["music_bed_mode"],"manual")
                    self.assertEqual(client.get(path).json()["music_bed_mode"],"manual")
                    self.assertEqual(client.post(path+"/timeline",json={"timeline":TIMELINE,"music_bed_mode":"invalid"}).status_code,422)
                    self.assertEqual(client.post(path+"/timeline",json={"timeline":TIMELINE,"music_fade_seconds":3}).status_code,422)
                    actual=client.get(path).json()["timeline"]
                    expected,_=video.validate_timeline(TIMELINE,{"music":3,"narration":3})
                    self.assertEqual(actual,expected.model_dump())
                    r=client.post(path+"/render",json={"timeline":TIMELINE,"music_volume":.025,"music_bed_mode":"continuous"})
                    self.assertEqual(r.status_code,202,r.text)
                    p=wait();self.assertEqual(p["status"],"done",p)
                    self.assertEqual(p["music_fade_seconds"],.8)
                    self.assertEqual(p["music_bed_mode"],"continuous")
                    self.assertGreater((data/"videos"/id/"video.mp4").stat().st_size,1000)
                    self.assertIn("Uma fala de teste",(data/"videos"/id/"legendas.srt").read_text())
                    self.assertEqual(client.get(path+"/files/video.mp4").status_code,200)
                    self.assertIn(client.get(path+"/files/../../.env").status_code,(404,422))
