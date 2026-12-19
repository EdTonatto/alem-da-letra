import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from studio import video, video_routes
from studio import app as studio_app
from test_video import wav_bytes

SCRIPT = """Duração alvo: 7 segundos.
N01 — NARRAÇÃO
Fala: Uma frase.
Direção: música baixa a 5%; imagem N01.
M01 — SOMENTE MÚSICA
Horário de origem:
40 | 42 | verso fornecido
Legendar em português.
N02 — NARRAÇÃO
Fala: Outra frase.
Direção: imagem N02.
"""
SCHEDULE = """[TIMELINE FINAL]
N01 | NARRAÇÃO | 00:00–00:02
M01 | SOMENTE MÚSICA | 00:02–00:04
N02 | NARRAÇÃO | 00:04–00:07
[/TIMELINE FINAL]"""
DURATIONS = {"music": 50, "narration": 5}
PLAN = {"segments": [
    {"type":"narration","start":0,"end":2,"music_start":38,"output_start":0,"output_end":2,"music_volume":.05,"captions":[{"start":.1,"end":1.8,"text":"Uma frase."}]},
    {"type":"music","start":40,"end":42,"music_start":40,"output_start":2,"output_end":4,"music_volume":None,"captions":[{"start":0,"end":1.8,"text":"Verso fornecido"}]},
    {"type":"narration","start":2,"end":5,"music_start":42,"output_start":4,"output_end":7,"music_volume":None,"captions":[{"start":.1,"end":2.5,"text":"Outra frase."}]}
], "notes":"Imagem N01 e N02: atribuir na revisão."}

class DetailedScriptTests(unittest.TestCase):
    def test_source_time_is_not_final_video_time(self):
        self.assertEqual(video.script_schedule(SCRIPT,"detailed"), ([],True))
        self.assertEqual(video.script_schedule(SCRIPT)[0][-1]["end"],42)
        slots, strict = video.script_schedule(SCRIPT+"\n"+SCHEDULE,"detailed")
        self.assertTrue(strict)
        self.assertEqual([(s["type"],s["start"],s["end"]) for s in slots],
                         [("narration",0,2),("music",2,4),("narration",4,7)])
        with self.assertRaisesRegex(ValueError,"Feche"):
            video.script_schedule(SCRIPT+"\n[TIMELINE FINAL]\n0 | 7 | Fala","detailed")
        with self.assertRaisesRegex(ValueError,"contíguos"):
            video.script_schedule("[TIMELINE FINAL]\nN01 | NARRAÇÃO | 00:00–00:02\nN02 | NARRAÇÃO | 00:04–00:07\n[/TIMELINE FINAL]","detailed")
        with self.assertRaisesRegex(ValueError,"intervalos"):
            video.script_schedule("[TIMELINE FINAL]\nSem horários\n[/TIMELINE FINAL]","detailed")

    def test_detailed_prompt_uses_one_call_and_complete_document(self):
        body={"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":json.dumps(PLAN)}]}],"usage":{"input_tokens":10}}
        for script in (SCRIPT,SCRIPT+"\n"+SCHEDULE):
            slots, strict = video.script_schedule(script,"detailed")
            p={"model":"fake","script":script,"script_format":"detailed","timing_mode":"fixed",
               "planned_slots":slots,"keep_narration_windows":strict,"durations":DURATIONS}
            with patch.object(video.httpx,"post",return_value=httpx.Response(200,json=body)) as request:
                result, usage=video.plan(p,{"narration":[],"music":[]},"fake")
                request.assert_called_once()
                payload=request.call_args.kwargs["json"]
                self.assertEqual(json.loads(payload["input"])["script"],script)
                self.assertEqual(json.loads(payload["input"])["script_format"],"detailed")
                self.assertIn("MODO ROTEIRO DETALHADO",payload["instructions"])
                self.assertIn("Não narre nem legende",payload["instructions"])
                self.assertIn("horários de ORIGEM",payload["instructions"])
                self.assertEqual(bool(json.loads(payload["input"])["planned_slots"]), bool(slots))
                self.assertEqual(result,PLAN)
                self.assertEqual(usage["input_tokens"],10)

    def test_create_detailed_project_then_validate_edl_and_export_captions(self):
        with tempfile.TemporaryDirectory() as td:
            data=Path(td)
            with patch.object(studio_app,"DATA",data),patch.object(video_routes,"DATA",data),patch.object(video_routes,"PROJECTS",data/"videos"),patch.object(video_routes,"status",return_value={"configured":True,"whisper":True}),patch.object(video_routes,"prepared_duration",side_effect=lambda d,name:DURATIONS[name]),patch.object(video,"analyze",return_value={"music":[],"narration":[]}),patch.object(video,"plan",return_value=(PLAN,{"input_tokens":100})) as plan,patch.dict(os.environ,{"OPENAI_API_KEY":"fake"}):
                with TestClient(studio_app.app,base_url="http://127.0.0.1:8767",headers={"X-Studio-Client":"local"}) as client:
                    r=client.post("/api/video/projects",data={"title":"Teste","artist":"Artista","script":SCRIPT,"script_format":"detailed","automatic":"true","confirm_usage":"true"},files={"music":("song.wav",wav_bytes(),"audio/wav"),"narration":("voice.wav",wav_bytes(),"audio/wav")})
                    self.assertEqual(r.status_code,202,r.text)
                    id=r.json()["id"]
                    for _ in range(100):
                        p=client.get("/api/video/projects/"+id).json()
                        if p["status"] not in video_routes.BUSY:break
                        time.sleep(.03)
                    self.assertEqual(p["status"],"ready",p)
                    self.assertEqual(p["script_format"],"detailed")
                    self.assertEqual(p["planned_slots"],[])
                    self.assertTrue(p["keep_narration_windows"])
                    self.assertEqual(p["duration"],7)
                    self.assertEqual(p["timeline"]["segments"][1]["start"],40)
                    plan.assert_called_once()
                    timeline,_=video.validate_timeline(p["timeline"],DURATIONS)
                    directory=data/"videos"/id
                    video.captions(directory,timeline,p,7)
                    srt=(directory/"legendas.srt").read_text()
                    self.assertIn("00:00:02,000 --> 00:00:03,800",srt)
                    self.assertIn("Verso fornecido",srt)
                    self.assertNotIn("Direção:",srt)
