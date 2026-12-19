"""Timestamped caption rows do not implicitly create music-only edits."""
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from studio import video, video_routes, app as studio_app
from test_edl import segment

EXAMPLE = """0 | 1.66 | E se o problema não for a mudança,
1.82 | 3.16 | mas a sua tentativa de impedi-la?
3.62 | 6.24 | É sobre isso que fala Let It Happen, do Tame Impala."""
MIXED = EXAMPLE + """
6.5 | 8 | [MUSICA] Letra
8.3 | 9.5 | [MÚSICA] Outra letra
10 | 11 | Música: uma frase falada.
11.3 | 12 | Outra fala.
"""

class CaptionScheduleTests(unittest.TestCase):
    def test_user_actual_example_is_single_narration_window(self):
        slots, strict = video.parse_script_schedule(EXAMPLE)
        self.assertTrue(strict)
        self.assertEqual(slots,[{"type":"narration","start":0,"end":6.24}])

    def test_only_tagged_music_and_internal_pauses(self):
        slots, strict = video.parse_script_schedule(MIXED)
        self.assertTrue(strict)
        self.assertEqual([(s["type"],s["start"],s["end"]) for s in slots],
                         [("narration",0,6.5),("music",6.5,9.5),("narration",9.5,12)])
        self.assertEqual(video.parse_script_slots("0 | 1 | Música: é arte"),[{"type":"narration","start":0,"end":1}])
        self.assertEqual(video.parse_script_slots("0 | 1 | [MUSICA]"),[{"type":"music","start":0,"end":1}])
        # Legacy numbered headers still intentionally define explicit blocks.
        slots, strict = video.parse_script_schedule("N01 | NARRAÇÃO | 00:00–00:02\nM01 | MÚSICA | 00:02–00:04")
        self.assertFalse(strict)
        self.assertEqual([s["type"] for s in slots],["narration","music"])

    def test_plan_cannot_generate_unmarked_musical_tail(self):
        slots = video.parse_script_slots(EXAMPLE)
        raw={"windows":{"slot_001":{"start":0,"end":5.5,"music_start":2,
            "music_volume":None,"captions":[],"tail":{"music_start":1,"music_volume":None,"captions":[]}}},"notes":""}
        compiled=video.compile_fixed_plan(raw,slots,keep_narration_windows=True)
        self.assertEqual(len(compiled["segments"]),1)
        value,total=video.validate_timeline(compiled,{"narration":6,"music":10},slots=slots,keep_narration_windows=True)
        self.assertEqual(total,6.24)
        self.assertIn("mesma imagem",value.notes)
        scenes=video.visual_scenes(value,keep_narration_windows=True)
        self.assertEqual([(s["type"],s["start"],s["end"]) for s in scenes],[("narration",0,6.24)])
        wrong=video.compile_fixed_plan(raw,slots)
        with self.assertRaisesRegex(ValueError,"MÚSICA"):
            video.validate_timeline(wrong,{"narration":6,"music":10},slots=slots,keep_narration_windows=True)

    def test_legacy_project_upgrade_requires_explicit_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);pid=str(uuid.uuid4());project=d/"videos"/pid;project.mkdir(parents=True)
            legacy_slots=[dict(type="narration",start=0,end=1.66),dict(type="music",start=1.66,end=1.82),
                dict(type="narration",start=1.82,end=6.24)]
            old={"segments":[segment("narration",0,1.66,0,1.66),segment("music",0,.16,1.66,1.82),
                segment("narration",1.82,6.24,1.82,6.24)],"notes":""}
            p=dict(id=pid,title="Teste",artist="Teste",automatic=True,timing_mode="fixed",
                script=EXAMPLE,planned_slots=legacy_slots,timeline=old,status="ready",message="Pronto",
                duration=6.24,durations={"music":10,"narration":8},created_at="2026-12-19",
                model=video.MODEL,music_volume=.025)
            with patch.object(studio_app,"DATA",d),patch.object(video_routes,"DATA",d),patch.object(video_routes,"PROJECTS",d/"videos"),patch.dict(os.environ,{"OPENAI_API_KEY":"fake"}):
                video_routes.save(p)
                video.write_transcript(project/"transcription.json",{"music":[],"narration":[]})
                with TestClient(studio_app.app,base_url="http://127.0.0.1:8767",headers={"X-Studio-Client":"local"}) as client:
                    url="/api/video/projects/"+pid
                    details=client.get(url).json()
                    self.assertTrue(details["caption_schedule_update_available"])
                    self.assertFalse(details["keep_narration_windows"])
                    self.assertEqual(details["timeline"],old)
                    with patch.object(video_routes.executor,"submit") as submit:
                        self.assertEqual(client.post(url+"/retry",json={"fresh_plan":True}).status_code,400)
                        submit.assert_not_called()
                        result=client.post(url+"/retry",json={"fresh_plan":True,"confirm_usage":True})
                        self.assertEqual(result.status_code,202,result.text)
                        self.assertTrue(result.json()["keep_narration_windows"])
                        self.assertEqual(result.json()["planned_slots"],video.parse_script_slots(EXAMPLE))
                        submit.assert_called_once()
