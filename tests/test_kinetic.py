import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError
from studio import video
from studio.kinetic import CaptionSettings, align_cue, dynamic_events, transcript_words


class KineticTests(unittest.TestCase):
    def test_alignment_after_cut_and_acceleration(self):
        words = transcript_words([{"words":[[2,2.2,"Antes"],[10.25,10.75,"Você,"],[10.75,11.25,"já"],[11.5,12,"sabia?"]]}])
        aligned = align_cue("Voce, já sabia?", .2, 1.6, 10, 12.5, 1.25, words)
        self.assertEqual(aligned, [("Voce,",.2,.6),("já",.6,1.),("sabia?",1.2,1.6)])
        self.assertIsNone(align_cue("Você nunca sabia?", .2, 1.6, 10, 12.5, 1.25, words))

    def test_styles_and_silence(self):
        aligned = [("Um",0,.3),("teste",.5,1)]
        for mode in ("karaoke","highlight","pop","word"):
            cfg = CaptionSettings(mode=mode,highlight="#FFCC00")
            events = dynamic_events(aligned,cfg)
            self.assertEqual(events[0][:2], (0,.3))
            self.assertTrue(all(a<b for a,b,_ in events))
            self.assertTrue(all(a>=events[i-1][1] for i,(a,b,_) in enumerate(events) if i))
            if mode=="highlight": self.assertIn(r"\3c&H00CCFF&",events[0][2])
            elif mode=="pop": self.assertIn(r"\t(0,100",events[0][2])
            else: self.assertIn(r"\1c&H00CCFF&",events[0][2])
            if mode=="word":
                self.assertEqual(len(events),2)
                self.assertNotIn("teste",events[0][2])
            else:
                self.assertEqual(len(events),3)

    def test_music_unchanged_srt_and_fallback(self):
        t,total = video.validate_timeline({"segments":[
            {"type":"music","start":1,"end":2,"music_start":1,"captions":[{"start":0,"end":.9,"text":"Original","translation_pt":"Tradução"}]},
            {"type":"narration","start":10,"end":12,"music_start":0,"captions":[{"start":0,"end":1,"text":"Uma fala"},{"start":1,"end":2,"text":"revise isso"}]}
        ],"notes":""},{"music":20,"narration":20})
        words = transcript_words([{"words":[[10,10.4,"Uma"],[10.5,11,"fala"],[11,11.8,"diferente"]]}])
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            project={"title":"Title","artist":"Artist","caption_settings":{"mode":"karaoke","highlight":"#FFCC00"}}
            self.assertEqual(video.captions(d,t,project,total,words),1)
            ass=(d/"captions.ass").read_text()
            self.assertIn(r"Original\N{\fs42\b0\bord3}Tradução",ass)
            self.assertIn(r"{\1c&H00CCFF&}Uma",ass)
            self.assertIn("0:00:01.00,0:00:01.40,Caption",ass)
            self.assertIn(",,revise isso",ass)
            srt=(d/"legendas.srt").read_text()
            self.assertIn("Uma fala",srt)
            self.assertIn("Original\nTradução",srt)
            self.assertNotIn(r"\1c",srt)
            if shutil.which("ffmpeg"):
                subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=black:s=270x480:r=10:d=3",
                                "-vf","ass=captions.ass","-threads","1","-f","null","-"],
                               cwd=d,check=True,capture_output=True)

    def test_narration_only_transcription_cache(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            with patch.object(video,"load_whisper_model",return_value="local") as load, patch.object(video,"transcribe",return_value=[{"words":[[0,1,"Olá"]]}]) as transcribe:
                self.assertEqual(video.narration_word_times(d,lambda x:None),[(0,1,"ola")])
                self.assertEqual(video.narration_word_times(d,lambda x:None),[(0,1,"ola")])
                load.assert_called_once()
                transcribe.assert_called_once_with(d,"narration","pt","local")
            (d/"transcription.json").write_text(json.dumps({"narration":[{"words":[[1,2,"Voz"]]}],"music":[{"words":[[1,2,"Música"]]}]}))
            self.assertEqual(video.narration_word_times(d,lambda x:None),[(1,2,"voz")])

    def test_invalid_settings_rejected(self):
        for value in ({"mode":"unsafe"},{"highlight":"{\\pos(0,0)}"},{"size":200},{"font":"unknown"}):
            with self.assertRaises(ValidationError):
                CaptionSettings.model_validate(value)
