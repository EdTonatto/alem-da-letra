"""A music video is a single audio/video source, not an unrelated looping background."""
import json
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from studio import app as backend, video, video_routes
from test_video import wav_bytes
from test_scene_images import pixels
from test_multi_music import music


class ClipClockTests(unittest.TestCase):
    def test_shared_clock_and_wrap(self):
        # First voice leads into the music cut at 0.5s; wrap the missing
        # pre-roll from the end of the 4-second music file.
        segments = [
            dict(type="narration", start=0, end=1.5, output_start=0, output_end=1.5,
                 music_start=0, captions=[], music_track="A"),
            music("A", .5, 1.5, 1.5),
            music("B", 2, 3, 2.5),
        ]
        timeline,total=video.validate_timeline({"segments":segments,"notes":""},
                                               {"music":4,"music_b":4,"narration":2})
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            for name in ["music.clip.mp4","music_b.clip.mov"]:
                (d/name).touch()
            p={"use_music_clips":True,"durations":{"music":4,"music_b":4},
               "music_tracks":[{"id":"A","clip":"music.clip.mp4"},{"id":"B","clip":"music_b.clip.mov"}]}
            runs=video.scene_sources(d,p,timeline,total)
            self.assertEqual([(r["source"],r["start"],r["end"],r["clip_start"]) for r in runs],
                             [("music.clip.mp4",0,30,3.0),("music.clip.mp4",30,75,0.0),
                              ("music_b.clip.mov",75,105,2.0)])
            p["music_bed_mode"]="manual"
            runs=video.scene_sources(d,p,timeline,total)
            self.assertEqual([r["clip_start"] for r in runs],[0,.5,2])
            # An explicit image overrides the clip on exactly its own window.
            name="scene-"+"a"*32+".jpg"
            (d/name).touch()
            p["scene_images"]={video.visual_scenes(timeline)[1]["key"]:name}
            runs=video.scene_sources(d,p,timeline,total)
            self.assertEqual(runs[1]["source"],name)
            self.assertNotIn("clip_start",runs[1])
            p["use_music_clips"]=False
            self.assertNotIn("clip_start",video.scene_sources(d,p,timeline,total)[0])

    def test_planning_receives_clip_availability_and_instructions(self):
        p={"model":"fake","script":"teste","timing_mode":"adaptive","durations":{"music":4,"narration":2},
           "use_music_clips":True,"music_tracks":[{"id":"A","name":"music.mp4","clip":"music.clip.mp4"}]}
        body={"status":"completed","output":[{"content":[{"type":"output_text","text":'{"segments":[],"notes":""}'}]}]}
        with patch.object(video.httpx,"post",return_value=httpx.Response(200,json=body)) as post:
            video.plan(p,{},"fake")
            data=post.call_args.kwargs["json"]
            self.assertIn("VIDEOCLIPES COMO FUNDO",data["instructions"])
            self.assertTrue(json.loads(data["input"])["music_tracks"][0]["has_video"])


@unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg required")
class ClipRenderTests(unittest.TestCase):
    def test_upload_render_source_cuts_and_toggle(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            # Three seconds of red, green, blue at consecutive source seconds,
            # with an actual musical audio stream included.
            video.ffmpeg(["-f","lavfi","-i","color=red:s=270x320:r=30:d=1",
                          "-f","lavfi","-i","color=lime:s=270x320:r=30:d=1",
                          "-f","lavfi","-i","color=blue:s=270x320:r=30:d=1",
                          "-f","lavfi","-i","sine=frequency=330:sample_rate=48000:duration=3",
                          "-filter_complex","[0:v][1:v][2:v]concat=n=3:v=1:a=0,pad=270:480:0:80:black[v]",
                          "-map","[v]","-map","3:a","-c:v","libx264","-threads","2","-c:a","aac","song.mp4"],d)
            with patch.object(backend,"DATA",d),patch.object(video_routes,"DATA",d),patch.object(video_routes,"PROJECTS",d/"videos"):
                with TestClient(backend.app,base_url="http://127.0.0.1:8767",headers={"X-Studio-Client":"local"}) as client:
                    r=client.post("/api/video/projects",data={"title":"Clip","artist":"Teste","automatic":"false"},
                       files={"music":("song.mp4",(d/"song.mp4").read_bytes(),"video/mp4"),
                              "narration":("voice.wav",wav_bytes(2,700),"audio/wav")})
                    self.assertEqual(r.status_code,202,r.text)
                    id=r.json()["id"];url="/api/video/projects/"+id;folder=d/"videos"/id
                    def wait():
                        for _ in range(1200):
                            p=client.get(url).json()
                            if p["status"] not in video_routes.BUSY:return p
                            time.sleep(.05)
                        self.fail("Tempo limite")
                    p=wait()
                    self.assertEqual(p["status"],"ready",p.get("message"))
                    self.assertTrue(p["use_music_clips"])
                    self.assertTrue((folder/"music.clip.mp4").is_file())
                    self.assertTrue((folder/"music.wav").is_file())
                    # Output starts at source blue, followed by source red.
                    timeline={"segments":[music("A",2,2.6,0),music("A",0,.6,.6)],"notes":""}
                    r=client.post(url+"/render",json={"timeline":timeline})
                    self.assertEqual(r.status_code,202,r.text)
                    p=wait();self.assertEqual(p["status"],"done",p.get("message"))
                    r,g,b=pixels(folder,"video.mp4",.3);self.assertGreater(b,200);self.assertLess(r,60)
                    r,g,b=pixels(folder,"video.mp4",.9);self.assertGreater(r,200);self.assertLess(b,60)
                    # The source is already 9:16 but carries baked black bars.
                    # Confirm that the finished MP4 fills both extreme corners.
                    for crop in ("20:20:10:10","20:20:1050:1890"):
                        r,g,b=pixels(folder,"video.mp4",.3,crop);self.assertGreater(b,200)
                        r,g,b=pixels(folder,"video.mp4",.9,crop);self.assertGreater(r,200)
                    decoded=video.ffmpeg(["-i","video.mp4","-vf","scale=2:2","-pix_fmt","rgb24","-f","rawvideo","pipe:1"],folder)
                    self.assertEqual(len(decoded)//12,36)
                    r=client.post(url+"/timeline",json={"timeline":timeline,"use_music_clips":False})
                    self.assertEqual(r.status_code,200,r.text)
                    self.assertFalse(r.json()["use_music_clips"])
                    self.assertTrue((folder/"music.clip.mp4").is_file())

    def test_four_mixed_tracks_and_global_image_end_to_end(self):
        import array
        import math
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            for filename,color,freq in [("a.mp4","blue",330),("b.mp4","lime",550)]:
                video.ffmpeg(["-f","lavfi","-i",f"color={color}:s=270x480:r=30:d=2",
                              "-f","lavfi","-i",f"sine=frequency={freq}:duration=2",
                              "-c:v","libx264","-threads","1","-c:a","aac",filename],d)
            video.ffmpeg(["-f","lavfi","-i","color=red:s=270x480","-frames:v","1","-threads","1","bg.jpg"],d)
            files=[("music",("a.mp4",(d/"a.mp4").read_bytes(),"video/mp4")),
                   ("extra_music",("b.mp4",(d/"b.mp4").read_bytes(),"video/mp4")),
                   ("extra_music",("c.wav",wav_bytes(2,770),"audio/wav")),
                   ("extra_music",("d.wav",wav_bytes(2,990),"audio/wav")),
                   ("narration",("voice.wav",wav_bytes(2,1230),"audio/wav"))]
            with patch.object(backend,"DATA",d),patch.object(video_routes,"DATA",d),patch.object(video_routes,"PROJECTS",d/"videos"):
                with TestClient(backend.app,base_url="http://127.0.0.1:8767",headers={"X-Studio-Client":"local"}) as client:
                    for with_image in (False,True):
                        uploads=files+[("background",("bg.jpg",(d/"bg.jpg").read_bytes(),"image/jpeg"))] if with_image else files
                        r=client.post("/api/video/projects",data={"title":"Four","artist":"Test","automatic":"false","background_priority":"clip"},files=uploads)
                        self.assertEqual(r.status_code,202,r.text)
                        pid=r.json()["id"];url="/api/video/projects/"+pid;folder=d/"videos"/pid
                        def wait():
                            for _ in range(1200):
                                p=client.get(url).json()
                                if p["status"] not in video_routes.BUSY:return p
                                time.sleep(.05)
                            self.fail("Tempo limite")
                        p=wait();self.assertEqual(p["status"],"ready",p.get("message"))
                        self.assertEqual([t["id"] for t in p["music_tracks"]],list("ABCD"))
                        self.assertEqual([bool(t.get("clip")) for t in p["music_tracks"]],[True,True,False,False])
                        for track in "ABCD":
                            self.assertEqual(client.get(url+"/files/"+video.music_key(track)+".wav").status_code,200)
                        timeline={"segments":[music(track,.5,1.1,i*.6) for i,track in enumerate("ABCD")],"notes":""}
                        r=client.post(url+"/render",json={"timeline":timeline,"background_priority":"clip","scene_fade_seconds":0,"scene_zoom_percent":0,"music_fade_seconds":0})
                        self.assertEqual(r.status_code,202,r.text)
                        p=wait();self.assertEqual(p["status"],"done",p.get("message"))
                        self.assertEqual(p["background_priority"],"background" if with_image else "clip")
                        # Inspect the actual exported picture and audio, not just the EDL.
                        for i,channel in enumerate([0,0,0,0] if with_image else [2,1,None,None]):
                            rgb=pixels(folder,"video.mp4",i*.6+.3)
                            if channel is not None:self.assertGreater(rgb[channel],200,rgb)
                            else:self.assertLess(max(rgb),60,rgb)
                        raw=video.ffmpeg(["-i","video.mp4","-vn","-ac","1","-ar","8000","-f","s16le","pipe:1"],folder)
                        samples=array.array("h",raw)
                        frequencies=[330,550,770,990]
                        for i,expected in enumerate(frequencies):
                            chunk=samples[round((i*.6+.15)*8000):round((i*.6+.45)*8000)]
                            def energy(freq):
                                return sum(chunk[j]*math.cos(2*math.pi*freq*j/8000) for j in range(len(chunk)))**2+sum(chunk[j]*math.sin(2*math.pi*freq*j/8000) for j in range(len(chunk)))**2
                            self.assertEqual(max(frequencies,key=energy),expected)

    def test_concat_keeps_global_clock_when_decoder_changes_color_metadata(self):
        """Regression: local N resets at a format change; old export dropped 30 frames."""
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            # Deliberately change decoder color metadata; the final stage must
            # be robust even if normalized scenes have differing metadata.
            for name,duration,rate,space in [("first.mp4",1,"tv","bt709"),("second.mp4",2,"pc","smpte170m")]:
                video.ffmpeg(["-f","lavfi","-i",f"testsrc2=s=270x480:r=30:d={duration}",
                              "-c:v","libx264","-bf","0","-threads","1","-color_range",rate,
                              "-colorspace",space,"-color_primaries",space,"-color_trc",space,
                              "-video_track_timescale","30000",name],d)
            for name in ("music","music_b","narration"):
                (d/(name+".upload")).write_bytes(wav_bytes(4))
                video.normalize(name+".upload",name+".wav",d)
            p={"title":"test","artist":"test","use_music_clips":True,
               "durations":{"music":4,"music_b":4,"narration":4},"music_volume":.025,
               "music_tracks":[{"id":"A","clip":"first.mp4"},{"id":"B","clip":"second.mp4"}]}
            timeline={"segments":[music("A",0,1,0),music("B",0,2,1)],"notes":""}
            def montage(directory,scratch,*args):
                for name in ("first.mp4","second.mp4"):
                    shutil.copyfile(directory/name,scratch/name)
                (scratch/"list.txt").write_text("file 'first.mp4'\nduration 1\nfile 'second.mp4'\nduration 2\n")
                return ["-f","concat","-safe","1","-i",scratch/"list.txt"]
            with patch.object(video,"render_scene_backgrounds",side_effect=montage):
                video.render(d,p,timeline,lambda _:None)
            decoded=video.ffmpeg(["-i","video.mp4","-an","-vf","scale=32:32","-pix_fmt","rgb24","-f","rawvideo","pipe:1"],d)
            self.assertEqual(len(decoded)//(32*32*3),90)
            # Motion must continue inside the last second, not freeze at a seam.
            n=32*32*3
            self.assertNotEqual(decoded[60*n:61*n],decoded[85*n:86*n])

    def test_short_picture_stream_is_not_padded_with_seconds_of_frozen_frames(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);scratch=d/"visual";scratch.mkdir()
            # Video ends at 1s while music continues for 3 seconds.
            video.ffmpeg(["-f","lavfi","-i","testsrc2=s=270x480:r=30:d=1",
                          "-f","lavfi","-i","sine=frequency=330:duration=3",
                          "-c:v","libx264","-threads","1","-c:a","aac","music.clip.mp4"],d)
            p={"use_music_clips":True,"durations":{"music":3,"narration":1},
               "music_tracks":[{"id":"A","clip":"music.clip.mp4"}]}
            t,total=video.validate_timeline({"segments":[music("A",.5,2.5,0)],"notes":""},p["durations"])
            with self.assertRaisesRegex(ValueError,"não possui imagem suficiente"):
                video.render_scene_backgrounds(d,scratch,p,t,total,lambda _:None)

    def test_alternating_different_frame_rates_uses_exact_source_cuts(self):
        import array
        import math
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            for name,rate,colors,tone in [("music.clip.mp4",24,("red","blue"),330),
                                           ("music_b.clip.mp4",25,("lime","yellow"),550)]:
                video.ffmpeg(["-f","lavfi","-i",f"color={colors[0]}:s=270x480:r={rate}:d=1",
                              "-f","lavfi","-i",f"color={colors[1]}:s=270x480:r={rate}:d=1",
                              "-f","lavfi","-i",f"sine=frequency={tone}:duration=2",
                              "-filter_complex","[0:v][1:v]concat=n=2:v=1:a=0[v]",
                              "-map","[v]","-map","2:a","-c:v","libx264","-threads","1","-c:a","aac",name],d)
            durations={"music":video.normalize("music.clip.mp4","music.wav",d,clip=True),
                       "music_b":video.normalize("music_b.clip.mp4","music_b.wav",d,clip=True),
                       "narration":2}
            p={"title":"test","artist":"test","use_music_clips":True,"durations":durations,
               "music_volume":.025,"music_fade_seconds":0,"scene_fade_seconds":0,
               "music_tracks":[{"id":"A","clip":"music.clip.mp4"},{"id":"B","clip":"music_b.clip.mp4"}]}
            # Three non-frame-aligned output boundaries, with source times
            # deliberately different from the cumulative output times.
            timeline={"segments":[music("A",1.1,1.83,0),music("B",.12,.83,.73),music("A",.10,.89,1.44)],"notes":""}
            total=video.render(d,p,timeline,lambda _:None)
            self.assertAlmostEqual(total,2.23)
            for t,channel in [(.3,2),(1.05,1),(1.8,0)]:
                rgb=pixels(d,"video.mp4",t)
                self.assertGreater(rgb[channel],200,rgb)
                self.assertLess(max(v for i,v in enumerate(rgb) if i!=channel),60,rgb)
            decoded=video.ffmpeg(["-i","video.mp4","-an","-vf","scale=2:2","-pix_fmt","rgb24","-f","rawvideo","pipe:1"],d)
            self.assertEqual(len(decoded)//12,math.ceil(total*30))
            raw=video.ffmpeg(["-i","video.mp4","-vn","-ac","1","-ar","8000","-f","s16le","pipe:1"],d)
            samples=array.array("h",raw)
            for t,frequency in [(.3,330),(1.05,550),(1.8,330)]:
                chunk=samples[round((t-.1)*8000):round((t+.1)*8000)]
                def strength(freq):
                    return abs(sum(value*complex(math.cos(2*math.pi*freq*i/8000),math.sin(2*math.pi*freq*i/8000)) for i,value in enumerate(chunk)))
                self.assertEqual(max((330,550),key=strength),frequency)
