"""Real Chromium smoke test, opt in with STUDIO_TEST_HTML=1 after installing Chromium."""
import os
import tempfile
import unittest
from pathlib import Path
from studio import quiz_motion, video

@unittest.skipUnless(os.getenv("STUDIO_TEST_HTML")=="1","Chromium smoke test requires installed browser")
class MotionSmoke(unittest.TestCase):
    def test_render_exact_frame_count(self):
        # Deliberately short timeline exercising all three meaningful scene transitions.
        model={"title":"Quiz teste","fps":30,"duration":1,"theme":"rock","captions":True,
               "images":{},"questions":[{"id":"Q01","question":"Qual é?","options":["A","B","C"],"correct_index":1,"start":.2,"end":.8}],
               "rows":[{"id":"INTRO","kind":"voice","start":0,"end":.2,"text":"Teste"},
                       {"id":"Q01_MUSICA","kind":"music","question":"Q01","start":.2,"end":.4,"wave":[.3]*6},
                       {"id":"Q01_T1","kind":"timer","question":"Q01","timer":1,"start":.4,"end":.6},
                       {"id":"Q01_RESPOSTA","kind":"answer","question":"Q01","start":.6,"end":.8,"text":"B"},
                       {"id":"OUTRO","kind":"voice","start":.8,"end":1,"text":"Comente"}]}
        with tempfile.TemporaryDirectory() as d:
            scratch=Path(d)
            quiz_motion.render_html(scratch,model,lambda msg:None)
            report=video.ffmpeg(["-r","30","-f","h264","-i","cards.h264","-f","null","-","-progress","pipe:1"],scratch)
            self.assertEqual(video.reported_frames(report),30)

    def test_complete_html_quiz_with_audio_and_art(self):
        import wave
        import math
        from array import array
        from PIL import Image
        from studio import quiz
        from test_quiz import kit
        _,timeline=kit()
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp)
            source=directory/"timeline.json"
            import json
            source.write_text(json.dumps(timeline),encoding="utf-8")
            title,phases,questions=quiz.read_timeline(source,directory)
            audio=array("h")
            for i in range(48000):
                sample=round(5000*math.sin(2*math.pi*440*i/48000))
                audio.extend((sample,sample))
            with wave.open(str(directory/"source.wav"),"wb") as f:
                f.setparams((2,2,48000,0,"NONE","not compressed"));f.writeframes(audio.tobytes())
            for slot in ("global","background-Q01","cover-Q01"):
                Image.new("RGB",(80,100),(81,20,53)).save(directory/quiz_motion.image_name(slot))
            edits={r["id"]:{"asset":"source","start":.1,"length":.2,"hold":.2}
                   for r in phases if r["kind"]!="timer"}
            project={"title":title,"quiz_phases":phases,"quiz_questions":questions,
                     "quiz_assets":[{"id":"source","name":"source.wav","duration":1}],
                     "quiz_edits":edits,"quiz_renderer":"motion","quiz_theme":"minimal",
                     "quiz_ticks":True,"quiz_captions":True}
            _,expected=quiz.schedule(project,True)
            actual=quiz.render(directory,project,lambda msg:None)
            self.assertEqual(actual,expected)
            self.assertGreater((directory/"video.mp4").stat().st_size,1000)
