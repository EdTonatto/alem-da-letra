import tempfile
import unittest
import shutil
from pathlib import Path
from studio import video
from test_scene_images import pixels

TIMELINE = {"segments":[
    dict(type="music",start=0,end=1,output_start=0,output_end=1,music_start=0,music_track="A",captions=[]),
    dict(type="music",start=1,end=2,output_start=1,output_end=2,music_start=1,music_track="A",captions=[]),
    dict(type="music",start=0,end=1,output_start=2,output_end=3,music_start=0,music_track="B",captions=[])],"notes":""}
IMAGE="scene-"+"a"*32+".jpg"
KEY="music:1.000000:2.000000"

class BackgroundPriorityTests(unittest.TestCase):
    def project(self):
        return {"use_music_clips":True,"background":"background.jpg",
                "durations":{"music":4,"music_b":4,"narration":2},
                "music_tracks":[{"id":"A","clip":"music.clip.mp4"},{"id":"B"}],
                "scene_images":{KEY:IMAGE},"scene_fade_seconds":0,"scene_zoom_percent":0}

    def test_source_precedence_and_legacy_defaults(self):
        timeline,total=video.validate_timeline(TIMELINE,self.project()["durations"])
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            for name in ("music.clip.mp4","background.jpg",IMAGE):(d/name).touch()
            p=self.project()
            def sources():return [r["source"] for r in video.scene_sources(d,p,timeline,total)]
            # Legacy clip priority is ignored when a general still exists.
            self.assertEqual(sources(),["background.jpg",IMAGE,"background.jpg"])
            p["background_priority"]="clip"
            self.assertEqual(sources(),["background.jpg",IMAGE,"background.jpg"])
            p["background_priority"]="background"
            self.assertEqual(sources(),["background.jpg",IMAGE,"background.jpg"])
            p["use_music_clips"]=False
            self.assertEqual(sources(),["background.jpg",IMAGE,"background.jpg"])
            p["background"]=None;p["use_music_clips"]=True;p["background_priority"]="background"
            self.assertEqual(sources(),["music.clip.mp4",IMAGE,None])

    @unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg required")
    def test_render_uses_selected_image_instead_of_clip(self):
        p=self.project()
        timeline,total=video.validate_timeline(TIMELINE,p["durations"])
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            video.ffmpeg(["-f","lavfi","-i","color=blue:s=270x480:r=30:d=4","-c:v","libx264","-threads","1","music.clip.mp4"],d)
            for filename,color in [("background.jpg","red"),(IMAGE,"lime")]:
                video.ffmpeg(["-f","lavfi","-i",f"color={color}:s=270x480","-frames:v","1","-threads","1",filename],d)
            for priority, expected in [("background",0),("clip",0)]:
                p["background_priority"]=priority
                with tempfile.TemporaryDirectory(dir=d) as scratch:
                    video.render_scene_backgrounds(d,Path(scratch),p,timeline,total,lambda _:None)
                    self.assertGreater(pixels(Path(scratch),"sceneclip-0000.mp4",.5)[expected],200)
                    self.assertGreater(pixels(Path(scratch),"sceneclip-0001.mp4",.5)[1],200)
                    self.assertGreater(pixels(Path(scratch),"sceneclip-0002.mp4",.5)[0],200)
