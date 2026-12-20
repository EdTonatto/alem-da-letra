"""The cinematic layer must not change the existing picture/music clock."""
import os
import io
import subprocess
import tempfile
import unittest
import uuid
from unittest.mock import patch
from fastapi.testclient import TestClient
from pathlib import Path
from studio import cinematic, video, video_routes, app as backend
from test_scene_images import pixels

def fixture(d):
    video.ffmpeg(["-f","lavfi","-i","color=red:s=180x320:r=30:d=1",
                  "-f","lavfi","-i","color=blue:s=180x320:r=30:d=1",
                  "-filter_complex","[0:v][1:v]concat=n=2:v=1:a=0[v]","-map","[v]",
                  "-an","-c:v","libx264","-threads","2","music.clip.mp4"],d)
    for name,freq in [("music",350),("narration",700)]:
        video.ffmpeg(["-f","lavfi","-i",f"sine=frequency={freq}:duration=2:sample_rate=48000","-ac","2","-c:a","pcm_s16le",name+".wav"],d)
    p={"title":"Música de teste","artist":"Artista","durations":{"music":2,"narration":2},
       "music_volume":.025,"music_loud_volume":.65,"use_music_clips":True,
       "music_tracks":[{"id":"A","clip":"music.clip.mp4"}],"scene_fade_seconds":0,
       "video_renderer":"cinematic","cinematic_settings":{"dim":0,"visualizer":0},
       "caption_settings":{"mode":"classic","music_mode":"classic"}}
    timeline,total=video.validate_timeline({"segments":[
        {"type":"narration","start":0,"end":.6,"output_start":0,"output_end":.6,"music_start":.4,
         "captions":[{"start":0,"end":.6,"text":"Uma fala curta"}]},
        {"type":"music","start":1,"end":1.6,"output_start":.6,"output_end":1.2,"music_start":1,
         "captions":[{"start":0,"end":.6,"text":"Original","translation_pt":"Tradução"}]}],"notes":""},p["durations"])
    return p,timeline,total

class CinematicTests(unittest.TestCase):
    def test_preview_uses_synced_audio_and_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);p,t,total=fixture(d)
            scratch=d/"preview";scratch.mkdir()
            m=cinematic.preview(d,scratch,p,t,total,lambda _:None)
            self.assertEqual(m["frames"],36);self.assertEqual(len(m["levels"]),36)
            self.assertEqual(m["cues"][1]["start"],.6)
            self.assertEqual(m["cues"][1]["translation"],"Tradução")
            rgb=video.ffmpeg(["-i",cinematic.PREVIEW_FILE,"-vf","crop=2:2:180:320,scale=1:1","-pix_fmt","rgb24","-f","rawvideo","pipe:1"],d)
            self.assertEqual(len(rgb),36*3)
            self.assertGreater(rgb[3*8],200)
            self.assertGreater(rgb[3*25+2],200)
            self.assertLess(rgb[3*25],50)
            self.assertTrue(any(m["levels"]))
    def test_preview_endpoint_keeps_draft_unsaved_and_options_persist_only_on_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);pid=str(uuid.uuid4());d=root/"videos"/pid;d.mkdir(parents=True)
            p,t,total=fixture(d)
            p.update(id=pid,status="ready",created_at="2026-12-20",duration=total,timeline=t.model_dump(),video_renderer="classic")
            with patch.object(backend,"DATA",root),patch.object(video_routes,"DATA",root),patch.object(video_routes,"PROJECTS",root/"videos"):
                video_routes.save(p)
                with TestClient(backend.app,base_url="http://127.0.0.1:8767",headers={"X-Studio-Client":"local"}) as client:
                    url="/api/video/projects/"+pid
                    payload={"timeline":t.model_dump(),"video_renderer":"cinematic","cinematic_settings":{"dim":55},"music_volume":.05,"music_loud_volume":.6}
                    r=client.post(url+"/cinematic-preview",json=payload)
                    self.assertEqual(r.status_code,200,r.text)
                    self.assertEqual(r.json()["settings"]["dim"],55)
                    self.assertEqual(client.get(url).json()["video_renderer"],"classic")
                    self.assertEqual(client.get(url+"/files/"+cinematic.PREVIEW_FILE).status_code,200)
                    self.assertEqual(client.post(url+"/timeline",json=payload).status_code,200)
                    saved=client.get(url).json()
                    self.assertEqual(saved["video_renderer"],"cinematic")
                    self.assertEqual(saved["music_loud_volume"],.6)
                    self.assertEqual(saved["cinematic_settings"]["dim"],55)
    def test_ffmpeg_alpha_compositor_preserves_all_frames_and_audio(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);p,t,total=fixture(d);scratch=d/"montage";scratch.mkdir()
            video.mix_audio(d,p,t,lambda _:None)
            m=cinematic.manifest(d,p,t,total)
            source=cinematic.picture_source(d,scratch,p,t,total,lambda _:None)
            img=Image.new("RGBA",(1080,1920),(0,0,0,0))
            img.paste((255,255,255,255),(100,100,300,300))
            buf=io.BytesIO();img.save(buf,format="PNG")
            result=subprocess.run(cinematic.encoder_command(d,source,m),input=buf.getvalue()*m["frames"],cwd=d,capture_output=True,timeout=120)
            self.assertEqual(result.returncode,0,result.stderr.decode(errors="replace"))
            video.verify_video_export(d,total,m["frames"],result.stdout)
            r,g,b=pixels(d,"render.tmp.mp4",.3,"20:20:10:1800");self.assertGreater(r,200)
            r,g,b=pixels(d,"render.tmp.mp4",.9,"20:20:10:1800");self.assertGreater(b,200)
            r,g,b=pixels(d,"render.tmp.mp4",.9,"20:20:140:140");self.assertGreater(r,200);self.assertGreater(g,200)
    @unittest.skipUnless(os.getenv("STUDIO_TEST_HTML")=="1","Chromium required")
    def test_real_chromium_render_preserves_synced_music_clip(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);p,t,total=fixture(d);events=[]
            self.assertAlmostEqual(video.render(d,p,t.model_dump(),events.append),1.2)
            self.assertTrue((d/"video.mp4").is_file())
            self.assertTrue(any("36/36" in e for e in events))
            # Far from the typography: original video colors survive alpha overlay.
            r,g,b=pixels(d,"video.mp4",.3,"20:20:10:1800");self.assertGreater(r,200)
            r,g,b=pixels(d,"video.mp4",.9,"20:20:10:1800");self.assertGreater(b,200)
            # Title region differs from the unadorned clip.
            frame=video.ffmpeg(["-ss","0.5","-i","video.mp4","-vf","crop=900:450:90:600,scale=90:45","-frames:v","1","-pix_fmt","rgb24","-f","rawvideo","pipe:1"],d)
            self.assertTrue(any(frame[i+1]>100 and frame[i+2]>100 for i in range(0,len(frame),3)))

if __name__=="__main__":unittest.main()
