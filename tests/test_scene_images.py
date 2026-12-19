"""Scene image persistence, real FFmpeg motion and visual timing tests."""
import math
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from studio import app as studio_app, video, video_routes
from test_video import wav_bytes
from test_music_fades import segment


def pixels(directory, filename, t, crop="20:20:10:10"):
    return tuple(video.ffmpeg(["-ss", str(t), "-i", filename, "-frames:v", "1",
        "-vf", f"crop={crop},scale=1:1", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"], directory))


class SceneWindowTests(unittest.TestCase):
    def test_actual_windows_and_audio_tail(self):
        timeline, total = video.validate_timeline({"segments":[segment("narration",0,1,0,2),
            segment("music",2,3,2,3)],"notes":""},{"music":5,"narration":2})
        self.assertEqual([(s["type"],s["start"],s["end"]) for s in video.visual_scenes(timeline)],
                         [("narration",0,1),("music",1,2),("music",2,3)])
        self.assertEqual(total,3)
        with tempfile.TemporaryDirectory() as tmp:
            runs=video.scene_sources(Path(tmp),{},timeline,total)
            self.assertEqual(runs,[{"source":None,"start":0,"end":90}])


@unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg required")
class SceneImageTests(unittest.TestCase):
    def test_upload_and_render_and_remove(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            # A white vertical stripe is positioned just inside the left edge;
            # zooming in around center moves it to the left.
            video.ffmpeg(["-f","lavfi","-i","color=red:s=540x960",
                          "-vf","drawbox=x=45:y=0:w=5:h=ih:color=white:t=fill",
                          "-frames:v","1","-threads","1","red.png"],d)
            video.ffmpeg(["-f","lavfi","-i","color=blue:s=540x960",
                          "-frames:v","1","-threads","1","blue.png"],d)
            with patch.object(studio_app,"DATA",d),patch.object(video_routes,"DATA",d),patch.object(video_routes,"PROJECTS",d/"videos"):
                with TestClient(studio_app.app,base_url="http://127.0.0.1:8767",headers={"X-Studio-Client":"local"}) as client:
                    created=client.post("/api/video/projects",data={"title":"Teste","artist":"Teste","automatic":"false"},
                        files={"music":("song.wav",wav_bytes(4),"audio/wav"),"narration":("voice.wav",wav_bytes(4,700),"audio/wav")})
                    self.assertEqual(created.status_code,202,created.text)
                    id=created.json()["id"]; url="/api/video/projects/"+id; folder=d/"videos"/id
                    def wait():
                        limit=time.monotonic()+120
                        while time.monotonic()<limit:
                            p=client.get(url).json()
                            if p["status"] not in {"queued","analyzing","rendering"}:return p
                            time.sleep(.1)
                        self.fail("Tempo limite")
                    self.assertEqual(wait()["status"],"ready")
                    timeline={"segments":[segment("music",0,2,0,2),segment("narration",0,2,2,4)],"notes":""}
                    opened=client.post(url+"/timeline",json={"timeline":timeline,"scene_fade_seconds":.6,"scene_zoom_percent":3})
                    self.assertEqual(opened.status_code,200,opened.text)
                    scenes=client.get(url).json()["visual_scenes"]
                    self.assertEqual(len(scenes),2)
                    def upload(key,file):
                        return client.post(url+"/scene-images",data={"scene_key":key},files={"image":(file,(d/file).read_bytes(),"image/png")})
                    self.assertEqual(upload("bad","red.png").status_code,409)
                    self.assertEqual(client.post(url+"/scene-images",data={"scene_key":scenes[0]["key"]},
                        files={"image":("bad.png",b"not an image","image/png")}).status_code,400)
                    for scene,file in zip(scenes,["red.png","blue.png"]):
                        uploaded=upload(scene["key"],file)
                        self.assertEqual(uploaded.status_code,200,uploaded.text)
                        name=uploaded.json()["scene_images"][scene["key"]]
                        self.assertEqual(client.get(url+"/files/"+name).status_code,200)
                    start=client.post(url+"/render",json={"timeline":timeline,"scene_fade_seconds":.6,"scene_zoom_percent":3})
                    self.assertEqual(start.status_code,202,start.text)
                    result=wait()
                    self.assertEqual(result["status"],"done",result.get("message"))
                    self.assertEqual(result["duration"],4)
                    filename="video.mp4"
                    # At the boundary outgoing red is still visible; midway through
                    # dissolve both colors are visible; afterward blue dominates.
                    r,g,b=pixels(folder,filename,1.5)
                    self.assertGreater(r,200);self.assertLess(b,50)
                    r,g,b=pixels(folder,filename,2.25)
                    self.assertGreater(r,50);self.assertGreater(b,50)
                    r,g,b=pixels(folder,filename,3.0)
                    self.assertGreater(b,200);self.assertLess(r,50)
                    # The original stripe at x≈90–100 moves to x≈79–89 with 2.4% zoom.
                    early=pixels(folder,filename,.033,"4:20:94:20")
                    late=pixels(folder,filename,1.9,"4:20:94:20")
                    self.assertGreater(early[1],160,early)
                    self.assertLess(late[1],100,late)
                    # Count decoded frames from a downsampled raw RGB stream.
                    frames=video.ffmpeg(["-i",filename,"-vf","scale=2:2","-pix_fmt","rgb24","-f","rawvideo","pipe:1"],folder)
                    self.assertEqual(len(frames)//12,120)
                    name=result["scene_images"][scenes[1]["key"]]
                    removed=client.delete(url+"/scene-images/"+scenes[1]["key"])
                    self.assertEqual(removed.status_code,200,removed.text)
                    self.assertNotIn(scenes[1]["key"],removed.json()["scene_images"])
                    self.assertEqual(client.get(url+"/files/"+name).status_code,404)
                    self.assertFalse((folder/name).exists())

    def test_mixed_video_fallback_and_noninteger_boundaries(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);scratch=d/"visual";scratch.mkdir()
            video.ffmpeg(["-f","lavfi","-i","testsrc2=s=270x480:r=24","-t","0.7",
                          "-pix_fmt","yuv420p","-c:v","libx264","-threads","2","background.mp4"],d)
            name="scene-"+"b"*32+".jpg"
            video.ffmpeg(["-f","lavfi","-i","color=blue:s=270x480","-frames:v","1","-threads","1",name],d)
            timeline,total=video.validate_timeline({"segments":[segment("music",0,.55,0,.55),
                segment("narration",0,.75,.55,1.3),segment("music",1.3,2.08,1.3,2.08)],"notes":""},
                {"music":3,"narration":3})
            scene=video.visual_scenes(timeline)[1]
            project={"background":"background.mp4","scene_images":{scene["key"]:name}}
            source=video.render_scene_backgrounds(d,scratch,project,timeline,total,lambda _:None)
            # Even with radically different source properties (JPEG versus 24fps
            # video), the concat graph must preserve all frames in sequence.
            frames=video.ffmpeg([*source,"-vf","setpts=N/(30*TB),scale=2:2","-r","30",
                "-fps_mode","cfr","-pix_fmt","rgb24","-f","rawvideo","pipe:1"],d)
            self.assertEqual(len(frames)//12,math.ceil(total*30))
