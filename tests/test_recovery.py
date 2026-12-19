import json
import os
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from studio import video, video_routes
from studio import app as studio_app
from studio.diagnostics import describe, redact
from test_video import wav_bytes

class RecoveryTests(unittest.TestCase):
    def test_diagnostic_redacts_keys_and_reports_error_type(self):
        secret="sk-proj-example-secret123456"
        with patch.dict(os.environ,{"OPENAI_API_KEY":secret}):
            try:
                raise TypeError("request Bearer " + secret + " https://example.test/api?token=abc")
            except TypeError as ex:
                info=describe(ex,"GPT")
        self.assertEqual(info["type"],"TypeError")
        self.assertEqual(info["stage"],"GPT")
        self.assertNotIn(secret,info["log"])
        self.assertNotIn("token=abc",info["log"])
        self.assertIn("[REDACTED]",info["log"])
        self.assertIn("Pilha",info["log"])

    def test_cached_transcription_skips_whisper(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            value={"music":[],"narration":[{"start":0,"end":1,"text":"Teste","words":[]}]}
            video.write_transcript(d/"transcription.json",value)
            with patch.object(video,"load_whisper_model",side_effect=AssertionError("Do not load model")):
                self.assertEqual(video.analyze(d,{"music_language":"auto"},lambda _:None),value)

    def test_whisper_loads_local_cache_before_download(self):
        import sys
        import types
        from unittest.mock import Mock
        module=types.ModuleType("faster_whisper")
        model=Mock(side_effect=[FileNotFoundError("cache missing"),"model"])
        module.WhisperModel=model
        with patch.dict(sys.modules,{"faster_whisper":module}):
            self.assertEqual(video.load_whisper_model(),"model")
        self.assertEqual(model.call_args_list[0].kwargs["local_files_only"],True)
        self.assertEqual(model.call_args_list[1].kwargs["local_files_only"],False)

    def test_openai_http_error_reports_provider_error_without_key(self):
        import httpx
        response=httpx.Response(400,json={"error":{"message":"Invalid schema, token sk-proj-test-secret123456","code":"bad_request"}})
        project={"script":"Teste","model":"gpt-6.1-terra","durations":{"music":5,"narration":2}}
        with patch.object(video.httpx,"post",return_value=response):
            with self.assertRaisesRegex(ValueError,"Invalid schema") as exc:
                video.plan(project,{"music":[],"narration":[]},"fake")
        self.assertNotIn("sk-proj-test-secret123456",str(exc.exception))

    def test_failed_preparation_displays_stage_and_resumes_without_upload(self):
        from shutil import which
        if not which("ffmpeg"):
            self.skipTest("FFmpeg required")
        with tempfile.TemporaryDirectory() as td:
            data=Path(td)
            with patch.object(studio_app,"DATA",data),patch.object(video_routes,"DATA",data),patch.object(video_routes,"PROJECTS",data/"videos"),patch.object(video_routes,"status",return_value={"configured":True,"whisper":True}),patch.dict(os.environ,{"OPENAI_API_KEY":"fake"}):
                with TestClient(studio_app.app,base_url="http://127.0.0.1:8767",headers={"X-Studio-Client":"local"}) as client:
                    with patch.object(video,"analyze",side_effect=TypeError("modelo indisponível")),patch.object(video,"plan") as paid:
                        r=client.post("/api/video/projects",data={"title":"Teste","artist":"Artista","script":"Roteiro","automatic":"true","confirm_usage":"true"},files={"music":("song.wav",wav_bytes(3,400),"audio/wav"),"narration":("voice.wav",wav_bytes(2,700),"audio/wav")})
                        self.assertEqual(r.status_code,202,r.text)
                        pid=r.json()["id"];path="/api/video/projects/"+pid
                        def wait():
                            for _ in range(150):
                                p=client.get(path).json()
                                if p["status"] not in {"queued","analyzing","rendering"}: return p
                                time.sleep(.05)
                            self.fail("timeout")
                        p=wait();self.assertEqual(p["status"],"error",p)
                        self.assertIn("TypeError",p["message"])
                        self.assertIn("modelo indisponível",p["message"])
                        self.assertIn("transcrição",p["diagnostic"]["stage"])
                        self.assertTrue(p["pending_assembly"])
                        self.assertNotIn("timeline",p)
                        paid.assert_not_called()
                        log=client.get(path+"/files/diagnostico.txt")
                        self.assertEqual(log.status_code,200)
                        self.assertIn("modelo indisponível",log.text)
                    project_dir=data/"videos"/pid
                    self.assertFalse((project_dir/"music.upload").exists())
                    self.assertTrue((project_dir/"music.wav").exists())
                    # No API until the user explicitly consents to retry.
                    self.assertEqual(client.post(path+"/retry",json={"confirm_usage":False}).status_code,400)
                    plan={"segments":[{"type":"narration","start":0,"end":1,"output_start":0,"output_end":1,"music_start":0,"music_volume":None,"captions":[]}],"notes":""}
                    with patch.object(video,"normalize",side_effect=AssertionError("must reuse WAV")),patch.object(video,"analyze",return_value={"music":[],"narration":[]}),patch.object(video,"plan",return_value=(plan,{"input_tokens":7})) as paid:
                        result=client.post(path+"/retry",json={"confirm_usage":True})
                        self.assertEqual(result.status_code,202,result.text)
                        p=wait();self.assertEqual(p["status"],"ready",p)
                        self.assertNotIn("diagnostic",p)
                        paid.assert_called_once()
                    # A saved plan can be revalidated with no paid API and no Whisper.
                    p.update(status="error",failure_phase="prepare",edl_candidate=plan)
                    video_routes.save(p)
                    with patch.object(video,"analyze",side_effect=AssertionError("must not transcribe")),patch.object(video,"plan",side_effect=AssertionError("must not call API")):
                        result=client.post(path+"/retry",json={"confirm_usage":False})
                        self.assertEqual(result.status_code,202,result.text)
                        self.assertEqual(wait()["status"],"ready")


    def test_legacy_failed_project_uses_105_second_script_preview_and_blocks_placeholder(self):
        guide = "0 | 19 | Fala 1\n19 | 25 | [MUSICA] Trecho\n25 | 47 | Fala 2\n47 | 54 | [MUSICA] Trecho\n54 | 74 | Fala 3\n74 | 81 | [MUSICA] Trecho\n81 | 105 | Fala 4"
        old = {"segments":[{"type":"narration","start":0,"end":63.72,"music_start":0,"captions":[]}],"notes":"Antigo"}
        with tempfile.TemporaryDirectory() as td:
            data=Path(td)
            pid=str(uuid.uuid4())
            p=dict(id=pid,title="Let It Happen",artist="Tame Impala",automatic=True,script=guide,
                   model="modelo-antigo",music_language="auto",timing_mode="adaptive",planned_slots=[],
                   status="error",message="Erro durante a preparação.",created_at="2026-12-19",
                   durations={"music":256.3,"narration":63.72},timeline=old,edl_candidate=old,
                   duration=63.72,music_volume=.025)
            with patch.object(studio_app,"DATA",data),patch.object(video_routes,"DATA",data),patch.object(video_routes,"PROJECTS",data/"videos"),patch.object(video_routes,"status",return_value={"configured":True,"whisper":True}),patch.dict(os.environ,{"OPENAI_API_KEY":"fake"}):
                (data/"videos"/pid).mkdir(parents=True)
                video_routes.save(p)
                with TestClient(studio_app.app,base_url="http://127.0.0.1:8767",headers={"X-Studio-Client":"local"}) as client:
                    path="/api/video/projects/"+pid
                    response=client.get(path)
                    self.assertEqual(response.status_code,200)
                    contents=response.json()
                    self.assertTrue(contents["pending_assembly"])
                    self.assertTrue(contents["retry_needs_confirmation"])
                    self.assertEqual([(s["type"],s["start"],s["end"]) for s in contents["schedule_preview"]],
                                     [("narration",0,19),("music",19,25),("narration",25,47),("music",47,54),("narration",54,74),("music",74,81),("narration",81,105)])
                    self.assertEqual(client.post(path+"/render",json={"timeline":old}).status_code,409)
                    self.assertEqual(client.post(path+"/timeline",json={"timeline":old}).status_code,400)
                    self.assertEqual(client.post(path+"/retry",json={"confirm_usage":False}).status_code,400)
                    self.assertEqual(client.post(path+"/retry",json={"confirm_usage":True,"script":""}).status_code,400)
                    self.assertEqual(client.post(path+"/retry",json={"confirm_usage":True,"script":"0 | 5 | Fala\n3 | 6 | Fala"}).status_code,400)
                    with patch.object(video_routes.executor,"submit") as submit:
                        r=client.post(path+"/retry",json={"confirm_usage":True})
                        self.assertEqual(r.status_code,202,r.text)
                        updated=r.json()
                        self.assertEqual(updated["timing_mode"],"fixed")
                        self.assertEqual(updated["planned_slots"][-1]["end"],105)
                        self.assertNotIn("edl_candidate",updated)
                        self.assertEqual(updated["model"],video.MODEL)
                        submit.assert_called_once()
