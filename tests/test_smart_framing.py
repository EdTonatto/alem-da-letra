import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from studio import video, video_routes
from test_scene_images import pixels

TIMELINE={"segments":[dict(type="music",start=0,end=2,output_start=0,output_end=2,music_start=0,captions=[])],"notes":""}
KEY="music:0.000000:2.000000"
LEFT={"x_start":0,"y_start":.5,"x_end":1,"y_end":.5}

def project(clip=True):
    return dict(model="fake",script="Mostrar cantor da esquerda e depois direita",timeline=TIMELINE,duration=2,
                durations={"music":3,"narration":2},use_music_clips=clip,
                music_tracks=[{"id":"A","clip":"source.mp4"}] if clip else [{"id":"A"}],
                background=None if clip else "source.mp4",framing_mode="manual",scene_framing={KEY:LEFT})

class SmartFramingTests(unittest.TestCase):
    def test_paid_request_uses_bounded_images_and_known_scene_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);(d/"source.mp4").touch()
            result={"scenes":[dict(scene_id="S1",**LEFT),dict(scene_id="unknown",**LEFT)]}
            body={"status":"completed","output":[{"content":[{"type":"output_text","text":json.dumps(result)}]}],"usage":{"input_tokens":900}}
            with patch.object(video,"sample_run",return_value=b"jpg"),patch.object(video.httpx,"post",return_value=httpx.Response(200,json=body)) as post:
                framing,usage=video.suggest_framing(d,project(),"test")
            self.assertEqual(framing,{KEY:LEFT});self.assertEqual(usage,{"input_tokens":900})
            request=post.call_args.kwargs["json"]
            content=request["input"][0]["content"]
            self.assertEqual(sum(c["type"]=="input_image" for c in content),2)
            self.assertIn("Mostrar cantor",content[0]["text"])
            self.assertFalse(request["store"])

    def test_saved_framing_validates_bounds_and_drops_obsolete_keys(self):
        p=project()
        req=video_routes.RenderRequest(timeline=TIMELINE,framing_mode="manual",scene_framing={KEY:LEFT,"obsolete":LEFT})
        video_routes.save_framing_settings(p,req,req.timeline)
        self.assertEqual(p["scene_framing"],{KEY:LEFT})
        req.scene_framing[KEY]={**LEFT,"x_start":1.5}
        with self.assertRaises(ValueError):video_routes.save_framing_settings(p,req,req.timeline)

    @unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg required")
    def test_real_pan_on_synced_clip_and_general_background(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            video.ffmpeg(["-f","lavfi","-i","color=red:s=640x360:r=30:d=3",
                          "-vf","drawbox=x=320:y=0:w=320:h=360:color=blue:t=fill",
                          "-c:v","libx264","-threads","2","source.mp4"],d)
            timeline=video.Timeline.model_validate(TIMELINE)
            for clip in (True,False):
                with self.subTest(clip=clip),tempfile.TemporaryDirectory(dir=d) as scratch:
                    p=project(clip)
                    video.render_scene_backgrounds(d,Path(scratch),p,timeline,2,lambda _:None)
                    a=pixels(Path(scratch),"sceneclip-0000.mp4",.1,"20:20:530:950")
                    b=pixels(Path(scratch),"sceneclip-0000.mp4",1.8,"20:20:530:950")
                    self.assertGreater(a[0],200);self.assertGreater(b[2],200)
                    runs=video.video_scene_runs(d,p)
                    preview=video.sample_run(d,runs[0],.15,LEFT)
                    self.assertTrue(preview.startswith(b"\xff\xd8"))
