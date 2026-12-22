import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from studio import video

SCRIPT = """M01 — SOMENTE MÚSICA A
FUNÇÃO: GANCHO MUSICAL
DURAÇÃO ESTIMADA: 4 s
ÂNCORAS: primeira ocorrência do refrão.
N01 — NARRAÇÃO A
FALA: Uma introdução.
"""
PROJECT = {"script": SCRIPT, "script_format": "detailed", "model": "fake",
           "timing_mode": "adaptive", "durations": {"music": 60, "narration": 2},
           "music_tracks": [{"id": "A", "name": "clip", "clip": "music.clip.mp4"}],
           "use_music_clips": True, "background": "background.jpg"}
PLAN = {"segments": [
    {"type": "music", "start": 20, "end": 24, "music_start": 20, "music_track": "A",
     "output_start": 0, "output_end": 4, "captions": [{"start": .1, "end": 3, "text": "Fictional chorus", "translation_pt": "Refrão fictício"}]},
    {"type": "narration", "start": 0, "end": 2, "music_start": 24, "music_track": "A",
     "output_start": 4, "output_end": 6, "captions": [{"start": 0, "end": 2, "text": "Uma introdução."}]}
], "notes": ""}

class MusicalHookTests(unittest.TestCase):
    def test_opt_in_and_legacy(self):
        self.assertTrue(video.musical_hook(PROJECT))
        self.assertFalse(video.musical_hook(dict(PROJECT, video_type="sample")))
        self.assertFalse(video.musical_hook(dict(PROJECT, script="N01 — NARRAÇÃO A")))
        with self.assertRaisesRegex(ValueError, "primeiro bloco"):
            video.musical_hook(dict(PROJECT, script="N01 — NARRAÇÃO A\n" + SCRIPT))

    def test_preserves_source_and_bilingual_cues(self):
        timeline, total = video.validate_timeline(PLAN, PROJECT["durations"])
        video.validate_musical_hook(PROJECT, timeline)
        self.assertEqual(total, 6)
        self.assertEqual(timeline.segments[0].music_volume, 1)
        self.assertEqual(timeline.segments[0].start, 20)
        self.assertEqual(timeline.segments[0].captions[0].translation_pt, "Refrão fictício")
        self.assertEqual(timeline.segments[1].output_start, 4)
        self.assertIn("confira", timeline.notes)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "music.clip.mp4").touch()
            runs = video.scene_sources(path, PROJECT, timeline, total)
            self.assertEqual((runs[0]["source"], runs[0]["clip_start"], runs[0]["end"]), ("music.clip.mp4", 20, 120))
            self.assertEqual(runs[1]["source"], "background.jpg")
            self.assertEqual(video.scene_sources(path, dict(PROJECT, use_music_clips=False), timeline, total)[0]["source"], "background.jpg")

    def test_invalid_plan_rejected(self):
        timeline, _ = video.validate_timeline(PLAN, PROJECT["durations"])
        timeline.segments.reverse()
        with self.assertRaisesRegex(ValueError, "3–6"):
            video.validate_musical_hook(PROJECT, timeline)

    def test_one_gpt_call_with_hook_instruction(self):
        body = {"status": "completed", "output": [{"type": "message", "content": [
            {"type": "output_text", "text": json.dumps(PLAN)}]}], "usage": {}}
        with patch.object(video.httpx, "post", return_value=httpx.Response(200, json=body)) as request:
            result, _ = video.plan(PROJECT, {"music": [], "narration": []}, "fake")
            request.assert_called_once()
            self.assertIn("GANCHO MUSICAL M01", request.call_args.kwargs["json"]["instructions"])
            self.assertEqual(result, PLAN)

if __name__ == "__main__":
    unittest.main()
