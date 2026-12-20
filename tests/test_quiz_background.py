"""Validate local video background ingestion, frame clocks, compositing and API settings."""
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from fastapi.testclient import TestClient
from studio import app, video, video_routes, kanban_routes, quiz_motion
from test_quiz import kit, png, wav


def source(directory):
    video.ffmpeg(["-f","lavfi","-i","color=red:s=320x180:r=30:d=0.3",
                  "-f","lavfi","-i","color=blue:s=320x180:r=30:d=0.3",
                  "-f","lavfi","-i","sine=d=0.6",
                  "-filter_complex","[0:v][1:v]concat=n=2:v=1:a=0[v]",
                  "-map","[v]","-map","2:a","-c:v","libx264","-c:a","aac","source.mp4"],directory)
    return directory/"source.mp4"


class BackgroundTests(unittest.TestCase):
    def test_import_and_settings(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(video_routes,"PROJECTS",Path(tmp)/"videos"),patch.object(kanban_routes,"DATA",Path(tmp)),TestClient(app.app,base_url="http://127.0.0.1:8767",headers={"X-Studio-Client":"local"}) as c:
            d=Path(tmp)
            _,timeline=kit()
            created=c.post("/api/quiz/projects",files={"kit":("timeline.json",json.dumps(timeline),"application/json")})
            self.assertEqual(created.status_code,201,created.text)
            url="/api/quiz/projects/"+created.json()["id"]
            self.assertIsNone(created.json()["quiz_background"])
            self.assertEqual(c.post(url+"/images/global",files={"image":("bg.png",png(),"image/png")}).status_code,200)
            clip=source(d)
            r=c.post(url+"/background-video",files={"clip":("clip.mp4",clip.read_bytes(),"video/mp4")})
            self.assertEqual(r.status_code,200,r.text)
            p=r.json();self.assertEqual(p["quiz_background"]["frames"],18)
            self.assertIn("global",p["quiz_images"])
            path=video_routes.folder(p["id"])/quiz_motion.BACKGROUND_FILE
            self.assertTrue(path.is_file())
            with self.assertRaises(ValueError):
                video.ffmpeg(["-i",str(path),"-map","0:a:0","-f","null","-"],d)
            before=path.read_bytes()
            r=c.post(url+"/background-video",files={"clip":("invalid.mp4",b"invalid","video/mp4")})
            self.assertEqual(r.status_code,400)
            self.assertEqual(path.read_bytes(),before)
            self.assertEqual(c.get(url+"/files/"+quiz_motion.BACKGROUND_FILE,headers={"Range":"bytes=0-99"}).status_code,206)
            result=c.put(url,json={"background":{"dim":82,"blur":12,"fit":"contain","x":20,"y":70,"offset":.21,"loop":False,"dynamic":True}})
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(result.json()["quiz_visual"]["background"]["dim"],82)
            self.assertEqual(c.put(url,json={"background":{"dim":101}}).status_code,422)
            stored=video_routes.load(p["id"])
            info=quiz_motion.background_manifest(path.parent,stored,lambda name:name)
            self.assertAlmostEqual(info["offset"],.2)
            self.assertFalse(info["loop"])
            self.assertEqual(info["fit"],"contain")
            disabled=c.put(url,json={"background":{"enabled":False}})
            self.assertEqual(disabled.status_code,200)
            self.assertIsNone(quiz_motion.background_manifest(path.parent,video_routes.load(p["id"]),lambda n:n))
            self.assertEqual(c.delete(url+"/background-video").status_code,200)
            self.assertFalse(path.exists())
            self.assertIn("global",c.get(url).json()["quiz_images"])
            self.assertEqual(c.get(url+"/files/"+quiz_motion.BACKGROUND_FILE).status_code,404)

    def test_exact_composite_loop_and_freeze(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);source(d)
            asset=quiz_motion.normalize_background(d,"source.mp4",quiz_motion.BACKGROUND_FILE)
            self.assertEqual(asset["frames"],18)
            # 50% transparent black with an opaque white strip, like the HTML overlay.
            im=Image.new("RGBA",(1080,1920),(0,0,0,128))
            im.paste((255,255,255,255),(0,0,1080,48))
            data=io.BytesIO();im.save(data,format="PNG")
            for loop in (True,False):
                with self.subTest(loop=loop):
                    bg={**quiz_motion.BACKGROUND_DEFAULTS,**asset,"offset":.4,"loop":loop,"blur":0}
                    model={"duration":1,"background":bg}
                    cmd=quiz_motion.encoder_command(model,d/quiz_motion.BACKGROUND_FILE)
                    r=subprocess.run(cmd,cwd=d,input=data.getvalue()*30,capture_output=True,timeout=120)
                    self.assertEqual(r.returncode,0,r.stderr.decode())
                    report=video.ffmpeg(["-r","30","-f","h264","-i","cards.h264","-f","null","-","-progress","pipe:1"],d)
                    self.assertEqual(video.reported_frames(report),30)
                    rgb=video.ffmpeg(["-r","30","-f","h264","-i","cards.h264","-vf","crop=2:2:540:960,scale=1:1","-pix_fmt","rgb24","-f","rawvideo","pipe:1"],d)
                    self.assertEqual(len(rgb),90)
                    # Source starts blue; it loops to red precisely after 6 frames,
                    # otherwise freezes in blue. The translucent layer dims both.
                    self.assertGreater(rgb[2],80)
                    self.assertLess(rgb[2],170)
                    self.assertGreater(rgb[6*3] if loop else rgb[6*3+2],80)
                    self.assertLess(rgb[6*3+2] if loop else rgb[6*3],30)
