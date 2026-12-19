"""Regression tests for detailed N/M scripts and empty plans."""
import json
import os
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient
from studio import video, video_routes
from studio import app as studio_app

GUIDE = """TIMELINE DO VÍDEO FINAL (ESTIMADA)
N01 | NARRAÇÃO | 00:00–00:19 | 19 s
Fala 1.
M01 | SOMENTE MÚSICA | 00:19–00:25 | 6 s
N02 | NARRAÇÃO | 00:25–00:47 | 22 s
Fala 2.
M02 | SOMENTE MÚSICA | 00:47–00:54 | 7 s
N03 | NARRAÇÃO | 00:54–01:14 | 20 s
M03 | SOMENTE MÚSICA | 01:14–01:21 | 7 s
N04 | NARRAÇÃO | 01:21–01:45 | 24 s
M04 | SOMENTE MÚSICA | 01:45–01:52 | 7 s
"""
DURATIONS = {"music":256.3, "narration":63.72}
CUTS = [(0,13.36),(13.90,29.16),(29.16,44.84),(45.40,63.24)]
def music(start):
    return {"music_start":start,"music_volume":None,"captions":[]}
def sample_plan():
    windows = {}
    narration = iter(CUTS)
    for i,s in enumerate(video.parse_script_slots(GUIDE)):
        if s["type"]=="music":
            block=music(i*10)
        else:
            a,b=next(narration)
            block=dict(music(i*10),start=a,end=b,tail=music(i*10+2),
                       captions=[{"start":0,"end":min(1,b-a),"text":"Fala teste"}])
        windows[video.window_key(i)]=block
    return {"windows":windows,"notes":"Recortes musicais provisórios: conferir letra."}

class NumberedScriptTests(unittest.TestCase):
    def test_numbered_guide_exact_windows(self):
        slots=video.parse_script_slots(GUIDE)
        self.assertEqual([(s["type"],s["start"],s["end"]) for s in slots], [
            ("narration",0,19),("music",19,25),("narration",25,47),("music",47,54),
            ("narration",54,74),("music",74,81),("narration",81,105),("music",105,112)])
        # Extra caption lists do not duplicate the master schedule.
        self.assertEqual(video.parse_script_slots(GUIDE+"\n0 | 2 | Uma frase"),slots)
        with self.assertRaisesRegex(ValueError,"não corresponde"):
            video.parse_script_slots("M01 | NARRAÇÃO | 00:00–00:19 | 19s")

    def test_legacy_caption_rows_merge(self):
        self.assertEqual(video.parse_script_slots("0 | 2 | Fala\n2 | 3 | Fala"),
                         [{"type":"narration","start":0,"end":3}])

    def test_required_slots_and_real_lengths_compile_locally(self):
        slots=video.parse_script_slots(GUIDE)
        raw=sample_plan()
        schema=video.fixed_plan_model(slots).model_json_schema()
        self.assertEqual(schema["$defs"]["ScriptWindows"]["required"],list(raw["windows"]))
        value=video.compile_fixed_plan(raw,slots)
        timeline,total=video.validate_timeline(value,DURATIONS,slots=slots,require_explicit=True)
        self.assertEqual(total,112)
        self.assertEqual(len(timeline.segments),12)
        self.assertEqual([(s.start,s.end) for s in timeline.segments if s.type=="narration"],CUTS)
        self.assertTrue(all(video.voice_rate(s)==1 for s in timeline.segments if s.type=="narration"))
        self.assertIn("sem legenda musical",timeline.notes)

    def test_empty_old_plan_reports_real_reason_and_blocked_new_plan(self):
        with self.assertRaisesRegex(ValueError,"transcrição musical"):
            video.validate_timeline({"segments":[],"notes":"Falha na transcrição musical"},DURATIONS)
        with self.assertRaisesRegex(ValueError,"arquivo errado"):
            video.compile_fixed_plan({"windows":None,"notes":"Possível arquivo errado"},video.parse_script_slots(GUIDE))
        incomplete=sample_plan()
        del incomplete["windows"]["slot_007"]
        with self.assertRaisesRegex(ValueError,"Plano por blocos inválido"):
            video.compile_fixed_plan(incomplete,video.parse_script_slots(GUIDE))

    def test_model_contract_explicitly_allows_vocals_and_missing_lyrics(self):
        slots=video.parse_script_slots(GUIDE)
        plan=sample_plan()
        body={"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":json.dumps(plan)}]}],"usage":{"input_tokens":10}}
        with patch.object(video.httpx,"post",return_value=httpx.Response(200,json=body)) as post:
            result,usage=video.plan({"model":"fake","script":GUIDE,"durations":DURATIONS,"timing_mode":"fixed","planned_slots":slots},{"music":[],"narration":[]},"fake")
            self.assertEqual(result,plan)
            payload=post.call_args.kwargs["json"]
            self.assertIn("voz do",payload["instructions"])
            self.assertIn("Mesmo sem letra confiável",payload["instructions"])
            self.assertEqual(len(json.loads(payload["input"])["planned_slots"]),8)
            self.assertEqual(len(payload["text"]["format"]["schema"]["$defs"]["ScriptWindows"]["required"]),8)
            self.assertEqual(usage["input_tokens"],10)

    def test_old_empty_edl_upgrades_schedule_and_reuses_transcriptions(self):
        pid=str(uuid.uuid4())
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            old=dict(id=pid,title="Teste",artist="Artista",automatic=True,script=GUIDE,model=video.MODEL,
                     music_language="auto",timing_mode="fixed",planned_slots=[],created_at="2026-12-19",
                     status="error",message="erro anterior",failure_phase="prepare",durations=DURATIONS,
                     music_volume=.025,edl_candidate={"segments":[],"notes":"Letra não confiável."})
            with patch.object(studio_app,"DATA",d),patch.object(video_routes,"DATA",d),patch.object(video_routes,"PROJECTS",d/"videos"),patch.dict(os.environ,{"OPENAI_API_KEY":"fake"}):
                project=d/"videos"/pid
                project.mkdir(parents=True)
                video_routes.save(old)
                video.write_transcript(project/"transcription.json",{"music":[],"narration":[]})
                with TestClient(studio_app.app,base_url="http://127.0.0.1:8767",headers={"X-Studio-Client":"local"}) as client:
                    url="/api/video/projects/"+pid
                    first=client.get(url).json()
                    self.assertEqual(len(first["schedule_preview"]),8)
                    self.assertTrue(first["retry_needs_confirmation"])
                    self.assertTrue(first["has_transcription"])
                    self.assertEqual(client.post(url+"/retry",json={}).status_code,400)
                    with patch.object(video_routes,"prepared_duration",side_effect=lambda d,name:DURATIONS[name]),patch.object(video,"load_whisper_model",side_effect=AssertionError("Do not retranscribe")),patch.object(video,"plan",return_value=(sample_plan(),{"input_tokens":1})) as paid:
                        self.assertEqual(client.post(url+"/retry",json={"confirm_usage":True}).status_code,202)
                        for _ in range(150):
                            p=client.get(url).json()
                            if p["status"] not in video_routes.BUSY:break
                            time.sleep(.05)
                        self.assertEqual(p["status"],"ready",p)
                        self.assertEqual(p["duration"],112)
                        self.assertEqual(len(p["timeline"]["segments"]),12)
                        paid.assert_called_once()

                    p.update(status="error",failure_phase="prepare",edl_candidate={"windows":None,"notes":"Arquivo errado"})
                    video_routes.save(p)
                    self.assertEqual(client.post(url+"/retry",json={"fresh_plan":True,"confirm_usage":False}).status_code,400)
