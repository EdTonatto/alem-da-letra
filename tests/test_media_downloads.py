import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from studio import app as backend, media_routes, video_routes, video
from test_video import wav_bytes

URL="https://www.youtube.com/watch?v=abcdefghijk"

class MediaTests(unittest.TestCase):
    def test_urls_and_commands(self):
        for link in [URL+"&list=ignored","https://youtu.be/abcdefghijk?t=12","https://www.youtube.com/shorts/abcdefghijk"]:
            self.assertEqual(media_routes.canonical_url(link),URL)
        for link in ["http://youtube.com/watch?v=abcdefghijk","https://youtube.com.evil.test/watch?v=abcdefghijk",
                     "https://youtube.com@localhost/watch?v=abcdefghijk","https://youtube.com/playlist?list=x","https://youtu.be/abc",
                     "https://youtube.com:8080/watch?v=abcdefghijk","file:///tmp/test"]:
            with self.assertRaises(Exception):media_routes.canonical_url(link)
        for fmt in ("mp4","mp3"):
            args=media_routes.command(dict(format=fmt,url=URL,quality="720"))
            self.assertEqual(args[-2:],["--",URL])
            self.assertIn("--ignore-config",args)
            self.assertIn("--no-playlist",args)
            self.assertIn("--extract-audio" if fmt=="mp3" else "--merge-output-format",args)

    def test_download_history_file_reuse_and_delete(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            # Real, small valid files, but no actual request to YouTube.
            video.ffmpeg(["-f","lavfi","-i","sine=frequency=330:duration=1","-c:a","libmp3lame","test.mp3"],d)
            video.ffmpeg(["-f","lavfi","-i","color=red:s=160x240:d=1","-f","lavfi","-i","sine=frequency=330:duration=1",
                           "-c:v","libx264","-threads","1","-c:a","aac","-shortest","test.mp4"],d)
            def local_command(job):
                source=d/("test."+job["format"])
                return [sys.executable,"-c","import shutil,sys; print('TITLE:\"Teste\"',flush=True); print('PROGRESS:50%',flush=True); shutil.copyfile(sys.argv[1],sys.argv[2])",str(source),"media."+job["format"]]
            with patch.object(backend,"DATA",d), patch.object(video_routes,"DATA",d),patch.object(video_routes,"PROJECTS",d/"videos"),patch.object(media_routes,"MEDIA",d/"media"),patch.object(media_routes,"dependencies",return_value={"yt_dlp":True}),patch.object(media_routes,"command",side_effect=local_command):
                with TestClient(backend.app,base_url="http://127.0.0.1:8767",headers={"X-Studio-Client":"local"}) as client:
                    self.assertEqual(client.post("/api/media/jobs",json={"url":URL,"format":"mp4","authorized":False}).status_code,422)
                    self.assertEqual(client.post("/api/media/jobs",json={"url":"https://example.org/video","format":"mp4","authorized":True}).status_code,400)
                    for fmt in ("mp4","mp3"):
                        r=client.post("/api/media/jobs",json={"url":URL,"format":fmt,"authorized":True})
                        self.assertEqual(r.status_code,202,r.text)
                        id=r.json()["id"]
                        for _ in range(100):
                            p=next(p for p in client.get("/api/media/jobs").json() if p["id"]==id)
                            if p["status"] not in media_routes.ACTIVE:break
                            time.sleep(.03)
                        self.assertEqual(p["status"],"done",p)
                        self.assertEqual(p["title"],"Teste")
                        self.assertEqual(client.get(f"/api/media/jobs/{id}/file").content,(d/("test."+fmt)).read_bytes())
                        # Files from the library are copied into a self-contained project.
                        create=client.post("/api/video/projects",data={"title":"Teste","artist":"Artista","automatic":"false","music_library_id":id},
                                           files={"narration":("voice.wav",wav_bytes(1),"audio/wav")})
                        self.assertEqual(create.status_code,202,create.text)
                        pid=create.json()["id"]
                        for _ in range(100):
                            project=client.get(f"/api/video/projects/{pid}").json()
                            if project["status"] not in video_routes.BUSY:break
                            time.sleep(.03)
                        self.assertEqual(project["status"],"ready",project.get("message"))
                        self.assertEqual(project["use_music_clips"],fmt=="mp4")
                        self.assertTrue((d/"videos"/pid/"music.wav").is_file())
                        self.assertEqual(client.delete(f"/api/media/jobs/{id}").status_code,200)
                        self.assertTrue((d/"videos"/pid/"music.wav").is_file())

    def test_cancel_terminates_and_cleans_temporary_files(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            cmd=[sys.executable,"-c","import time; from pathlib import Path; Path('media.part').write_text('partial'); time.sleep(30)"]
            with patch.object(backend,"DATA",d),patch.object(video_routes,"PROJECTS",d/"videos"),patch.object(media_routes,"MEDIA",d/"media"),patch.object(media_routes,"dependencies",return_value={"yt_dlp":True}),patch.object(media_routes,"command",return_value=cmd):
                with TestClient(backend.app,base_url="http://127.0.0.1:8767",headers={"X-Studio-Client":"local"}) as client:
                    id=client.post("/api/media/jobs",json={"url":URL,"format":"mp4","authorized":True}).json()["id"]
                    self.assertEqual(client.post(f"/api/media/jobs/{id}/cancel").status_code,200)
                    for _ in range(100):
                        p=client.get("/api/media/jobs").json()[0]
                        if p["status"]=="cancelled" and id not in media_routes.cancellations:break
                        time.sleep(.05)
                    self.assertEqual(p["status"],"cancelled")
                    self.assertFalse((d/"media"/id/"work").exists())
                    self.assertEqual(client.get(f"/api/media/jobs/{id}/file").status_code,409)
