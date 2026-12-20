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
            events=[]
            quiz_motion.render_html(scratch,model,lambda msg,**kw:events.append(kw))
            frames=[e for e in events if e["stage"]=="frames"]
            self.assertEqual([e["completed"] for e in frames],[0,30])
            self.assertEqual(frames[-1]["total"],30)
            self.assertEqual(events[-1]["stage"],"encode")
            report=video.ffmpeg(["-r","30","-f","h264","-i","cards.h264","-f","null","-","-progress","pipe:1"],scratch)
            self.assertEqual(video.reported_frames(report),30)

    def test_real_browser_video_composite(self):
        from test_quiz_background import source
        model={"title":"Fundo animado","fps":30,"duration":.8,"theme":"rock","captions":True,
               "images":{},"questions":[],"rows":[{"id":"INTRO","kind":"voice","start":0,"end":.8,"text":"Teste"}]}
        with tempfile.TemporaryDirectory() as d:
            scratch=Path(d);source(scratch)
            asset=quiz_motion.normalize_background(scratch,"source.mp4",quiz_motion.BACKGROUND_FILE)
            clip=scratch/quiz_motion.BACKGROUND_FILE
            model["background"]={**quiz_motion.BACKGROUND_DEFAULTS,**asset,"dim":50,"blur":0,"src":clip.as_uri()}
            quiz_motion.render_html(scratch,model,lambda msg,**kw:None,clip)
            # Bottom center is outside titles, captions, and the themed glow.
            rgb=video.ffmpeg(["-r","30","-f","h264","-i","cards.h264","-vf","crop=2:2:540:1800,scale=1:1","-pix_fmt","rgb24","-f","rawvideo","pipe:1"],scratch)
            self.assertEqual(len(rgb),24*3)
            self.assertGreater(rgb[0],75)
            self.assertLess(rgb[2],40)
            self.assertGreater(rgb[12*3+2],75)
            self.assertLess(rgb[12*3],40)
            self.assertGreater(rgb[20*3],75) # looped to red

    def test_visual_fonts_and_caption_position(self):
        from playwright.sync_api import sync_playwright
        model={"title":"Você conhece My Chemical Romance?","fps":30,"duration":4,"theme":"rock","captions":True,"karaoke":True,"images":{},
               "questions":[{"id":"Q01","question":"Nível fácil: que música é essa?","options":["Helena","Welcome to the Black Parade","Teenagers","I'm Not Okay (I Promise)"],"correct_index":1,"start":1,"end":3}],
               "rows":[{"id":"INTRO","kind":"voice","start":0,"end":1,"text":"Vamos jogar","caption_words":[{"text":"Vamos","start":0,"end":.4},{"text":"jogar","start":.5,"end":.9}]},
                       {"id":"Q01_PERGUNTA","kind":"voice","question":"Q01","start":1,"end":2,"text":"Que música é essa?","caption_words":[{"text":"Que","start":0,"end":.2},{"text":"música","start":.2,"end":.6},{"text":"é","start":.6,"end":.8},{"text":"essa?","start":.8,"end":1}]},
                       {"id":"Q01_RESPOSTA","kind":"answer","question":"Q01","start":2,"end":3,"text":"Black Parade","caption_words":[{"text":"Black","start":.25,"end":.5},{"text":"Parade","start":.5,"end":.9}]},
                       {"id":"OUTRO","kind":"voice","start":3,"end":4,"text":"Comente sua pontuação","caption_words":[{"text":"Comente","start":0,"end":.3},{"text":"sua","start":.3,"end":.5},{"text":"pontuação","start":.5,"end":.9}]}]}
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True,args=["--allow-file-access-from-files"],**quiz_motion.browser_options())
            try:
                page=browser.new_page(viewport={"width":1080,"height":1920},device_scale_factor=1)
                page.goto((quiz_motion.ROOT/"quiz-motion-render.html").as_uri())
                page.evaluate("async model => { window.motion = await QuizMotion.mount(document.getElementById('stage'), model); }",model)
                self.assertTrue(page.evaluate("document.fonts.check('800 60px QuizOutfit') && document.fonts.check('800 60px QuizBarlow')"))
                page.evaluate("motion.seek(42)")
                caption=page.locator(".qm-caption").bounding_box()
                bar=page.locator(".qm-timer").bounding_box()
                self.assertLessEqual(bar["y"]+bar["height"],caption["y"])
                self.assertLess(caption["y"]+caption["height"],1820)
                self.assertEqual(page.locator(".qm-caption-word.active").inner_text(),"música")
                page.evaluate("motion.seek(31)")
                self.assertEqual(page.locator(".qm-caption-word.active").inner_text(),"Que")
                page.evaluate("motion.seek(105)")
                self.assertEqual(page.locator(".qm-intro h1").inner_text(),"Qual é seu nível?")
                self.assertIn("QuizBarlow",page.locator(".qm-intro h1").evaluate("node=>getComputedStyle(node).fontFamily"))
            finally:
                browser.close()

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
            actual=quiz.render(directory,project,lambda msg,**kw:None)
            self.assertEqual(actual,expected)
            self.assertGreater((directory/"video.mp4").stat().st_size,1000)
