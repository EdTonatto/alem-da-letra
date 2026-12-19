import json
import tempfile
import threading
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from studio import video_routes
from studio import app as studio_app

class WindowsStorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.patcher = patch.object(video_routes, "PROJECTS", self.root / "videos")
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.id = str(uuid.uuid4())
        self.directory = self.root / "videos" / self.id
        self.directory.mkdir(parents=True)
        self.project = {"id": self.id, "title":"Teste", "artist":"Artista", "status":"ready",
                        "message":"Pronto", "created_at":"2026-12-19T00:00:00Z"}
        video_routes.save(self.project)

    def test_read_retries_windows_permission_error(self):
        original = Path.read_text
        attempts = []
        def read(path, *args, **kwargs):
            if path.name == "project.json":
                attempts.append(path)
                if len(attempts) == 1:
                    raise PermissionError(13, "Permission denied")
            return original(path, *args, **kwargs)
        with patch.object(Path, "read_text", read), patch("studio.video_routes.time.sleep"):
            self.assertEqual(video_routes.load(self.id),self.project)
        self.assertEqual(len(attempts),2)

    def test_replace_retries_windows_sharing_violation(self):
        original = Path.replace
        attempts = []
        def replace(path, target):
            attempts.append(target)
            if len(attempts) == 1:
                raise PermissionError(13,"Permission denied")
            return original(path,target)
        updated = {**self.project,"message":"Processando"}
        with patch.object(Path,"replace",replace), patch("studio.video_routes.time.sleep"):
            video_routes.save(updated)
        self.assertEqual(video_routes.load(self.id),updated)
        self.assertEqual(len(attempts),2)
        self.assertFalse(list(self.directory.glob("*.tmp")))

    def test_failed_replace_preserves_previous_json(self):
        with patch.object(Path,"replace",side_effect=PermissionError(13,"Permission denied")), patch("studio.video_routes.time.sleep"):
            with self.assertRaises(PermissionError):
                video_routes.save({**self.project,"message":"Alterado"})
        self.assertEqual(video_routes.load(self.id),self.project)

    def test_read_prevents_concurrent_replace(self):
        entered=threading.Event()
        release=threading.Event()
        replaced=threading.Event()
        started=threading.Event()
        original_read,original_replace=Path.read_text,Path.replace
        def read(path,*args,**kwargs):
            if path.name=="project.json":
                entered.set()
                if not release.wait(3):
                    raise RuntimeError("timeout")
            return original_read(path,*args,**kwargs)
        def replace(path,target):
            replaced.set()
            return original_replace(path,target)
        def write():
            started.set()
            video_routes.save({**self.project,"message":"Atualizado"})
        with patch.object(Path,"read_text",read),patch.object(Path,"replace",replace):
            with ThreadPoolExecutor(max_workers=2) as pool:
                read_future=pool.submit(video_routes.load,self.id)
                self.assertTrue(entered.wait(2))
                write_future=pool.submit(write)
                self.assertTrue(started.wait(2))
                try:
                    self.assertFalse(replaced.wait(.1))
                finally:
                    release.set()
                self.assertEqual(read_future.result(3),self.project)
                write_future.result(3)
        self.assertEqual(video_routes.load(self.id)["message"],"Atualizado")

    def test_persistent_windows_denial_returns_503(self):
        with patch.object(studio_app,"DATA",self.root), patch.object(video_routes,"DATA",self.root):
            with TestClient(studio_app.app,base_url="http://127.0.0.1:8767",headers={"X-Studio-Client":"local"}) as client:
                original=Path.read_text
                def read(path,*args,**kwargs):
                    if path.name=="project.json":
                        raise PermissionError(13,"Permission denied")
                    return original(path,*args,**kwargs)
                with patch.object(Path,"read_text",read),patch("studio.video_routes.time.sleep"):
                    response=client.get("/api/video/projects/"+self.id)
                    self.assertEqual(response.status_code,503,response.text)
                    self.assertIn("temporariamente bloqueado",response.json()["detail"])
                    self.assertEqual(client.get("/api/video/projects").status_code,503)
                self.assertEqual(client.get("/api/video/projects/"+self.id).status_code,200)
