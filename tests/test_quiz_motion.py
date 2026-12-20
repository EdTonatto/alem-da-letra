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
