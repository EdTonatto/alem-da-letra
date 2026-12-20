import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError
from studio import video
from studio.kinetic import CaptionSettings, align_cue, align_for_render, dynamic_events, transcript_words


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
            self.assertIn("0:00:01.00,0:00:01.50,Caption",ass)
            self.assertIn(r"{\1c&H00CCFF&}revise",ass)
            self.assertIn(r"{\1c&H00CCFF&}isso",ass)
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

    def test_mismatched_words_keep_known_anchors_and_animate(self):
        words = transcript_words([{"words":[[10,10.3,"Você"],[10.3,10.6,"nunca"],[10.7,11,"sabia"]]}])
        result, estimate = align_for_render("Você já sabia?",0,1,10,11,1,words)
        self.assertTrue(estimate)
        self.assertEqual([w[0] for w in result],["Você","já","sabia?"])
        self.assertAlmostEqual(result[0][1],0)
        self.assertAlmostEqual(result[1][1],.3)
        self.assertAlmostEqual(result[2][1],.7)

    def test_extra_missing_and_compound_words(self):
        cases = [
            ("Isso é muito importante", [[0,.2,"Isso"],[.2,.4,"é"],[.4,1,"importante"]]),
            ("Kevin Parker", [[0,.5,"KevinParker"]]),
            ("Eu vi isso", [[0,.2,"Eu"],[.2,.3,"ah"],[.3,.6,"vi"],[.6,1,"isso"]]),
            ("— Uma frase!", []),
            ("Tudo bem", [[0,.8,"Tudo"],[.1,.2,"bem"]])
        ]
        for phrase, raw in cases:
            with self.subTest(phrase=phrase):
                aligned, flag = align_for_render(phrase,0,1,0,1,1,transcript_words([{"words":raw}]))
                self.assertEqual(" ".join(word for word,_,_ in aligned),phrase)
                self.assertTrue(all(0<=a<b<=1+1e-8 for _,a,b in aligned))
                self.assertTrue(all(aligned[i-1][2]<=a+1e-8 for i,(_,a,b) in enumerate(aligned) if i))
                for mode in ("karaoke","highlight","pop","word"):
                    self.assertTrue(dynamic_events(aligned,CaptionSettings(mode=mode)))

    def test_sentence_only_cache_retranscribes_locally_once(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            (d/"transcription.json").write_text(json.dumps({"narration":[{"text":"Olá"}],"music":[]}))
            (d/"transcription_narration.json").write_text(json.dumps([{"text":"Olá"}]))
            with patch.object(video,"load_whisper_model",return_value="local"),patch.object(video,"transcribe",return_value=[{"words":[[0,1,"Olá"]]}]) as call:
                self.assertEqual(video.narration_word_times(d,lambda x:None),[(0,1,"ola")])
                self.assertEqual(video.narration_word_times(d,lambda x:None),[(0,1,"ola")])
                call.assert_called_once()

    @unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg required")
    def test_all_effects_have_visible_color_in_render_with_mismatch(self):
        # Two narration cues: one with changed text, one without transcript.
        t,total=video.validate_timeline({"segments":[
            {"type":"narration","start":0,"end":3,"music_start":0,"captions":[
                {"start":0,"end":1.5,"text":"Uma frase revisada"},
                {"start":1.5,"end":3,"text":"Outra frase"}]}],"notes":""},{"music":10,"narration":10})
        words=transcript_words([{"words":[[0,.4,"Uma"],[.4,.9,"frase"],[.9,1.5,"diferente"]]}])
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            for mode in ("karaoke","highlight","pop","word"):
                with self.subTest(mode=mode):
                    project={"title":"Title","artist":"Artist","caption_settings":{"mode":mode,"highlight":"#00ff00"}}
                    self.assertEqual(video.captions(d,t,project,total,words),2)
                    # Actual FFmpeg/libass pixels, not just generated markup.
                    raw=subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=black:s=270x480:r=10:d=3",
                        "-vf","ass=captions.ass,select='eq(n,3)+eq(n,12)+eq(n,23)'","-vsync","0","-threads","1",
                        "-pix_fmt","rgb24","-f","rawvideo","-"],cwd=d,check=True,capture_output=True).stdout
                    frame=270*480*3
                    self.assertEqual(len(raw),frame*3)
                    for i in range(3):
                        pixels=raw[i*frame:(i+1)*frame]
                        self.assertGreater(sum(1 for r,g,b in zip(pixels[0::3],pixels[1::3],pixels[2::3]) if g>r+50 and g>b+50),5)

    def test_invalid_settings_rejected(self):
        for value in ({"mode":"unsafe"},{"highlight":"{\\pos(0,0)}"},{"size":200},{"font":"unknown"}):
            with self.assertRaises(ValidationError):
                CaptionSettings.model_validate(value)
