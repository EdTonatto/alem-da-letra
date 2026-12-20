import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from studio import app as studio_app, video, video_routes


class PublicationTests(unittest.TestCase):
    def test_ready_library_and_persistent_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.object(video_routes, "PROJECTS", root), TestClient(
                studio_app.app, base_url="http://127.0.0.1:8767",
                headers={"X-Studio-Client": "local"}
            ) as client:
                id = str(uuid.uuid4())
                d = root / id
                d.mkdir()
                p = dict(id=id, title="Song", artist="Artist", status="ready",
                         created_at="2026-12-19", duration=10)
                video_routes.save(p)
                url = "/api/video/projects/" + id + "/publication"
                library = "/api/video/ready"
                self.assertEqual(client.get(library).json(), [])
                self.assertEqual(client.post(url).status_code, 409)
                video_routes.update(p, "done", "Rendered")
                self.assertEqual(client.post(url).status_code, 409)
                (d / "video.mp4").write_bytes(b"mp4")
                mark = client.post(url)
                self.assertEqual(mark.status_code, 200, mark.text)
                self.assertEqual(client.post(url).json()["ready_at"], mark.json()["ready_at"])
                self.assertEqual(len(client.get(library).json()), 1)
                video.ffmpeg(["-f", "lavfi", "-i", "color=blue:s=120x200", "-frames:v", "1", "-threads", "1", "cover.png"], d)
                saved = client.put(url, data={"description": "Descrição\nTexto", "hashtags": "#music #video"},
                    files={"cover": ("cover.png", (d / "cover.png").read_bytes(), "image/png")})
                self.assertEqual(saved.status_code, 200, saved.text)
                item = saved.json()
                self.assertEqual(item["description"], "Descrição\nTexto")
                self.assertEqual(item["hashtags"], "#music #video")
                self.assertEqual(client.get(library).json(), [item])
                base = "/api/video/projects/" + id + "/files/"
                self.assertEqual(client.get(base + "video.mp4?download=true").content, b"mp4")
                self.assertEqual(client.get(base + item["cover"]).headers["content-type"], "image/jpeg")
                self.assertEqual(client.put(url, data={"description":"wrong"}, files={"cover":("bad.png", b"bad", "image/png")}).status_code, 400)
                self.assertEqual(client.get(library).json(), [item])
                self.assertEqual(client.delete(url).status_code, 200)
                self.assertEqual(client.get(library).json(), [])
                self.assertEqual(client.post(url).json()["cover"], item["cover"])
                self.assertEqual(client.post(url).json()["description"], item["description"])
                # Changes require an explicit reapproval after render.
                p = video_routes.load(id)
                video_routes.update(p, "ready", "New edit")
                self.assertEqual(client.get(library).json(), [])
                self.assertEqual(client.put(url, data={"description":"bad"}).status_code, 409)
                video_routes.update(p, "done", "Rendered again")
                self.assertEqual(client.get(library).json(), [])
                self.assertEqual(client.post(url).json()["hashtags"], item["hashtags"])
                removed = client.put(url, data={"description":"New", "hashtags":"#new", "remove_cover":"true"})
                self.assertEqual(removed.status_code, 200, removed.text)
                self.assertIsNone(removed.json()["cover"])
                self.assertEqual(client.get(base + item["cover"]).status_code, 404)
