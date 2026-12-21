import json
import os
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from studio import app as backend, mobile, video_routes as vr, kanban_routes

ORIGIN = "https://studio.home.ts.net"
ADMIN = {"X-Studio-Session": "desktop-secret", "X-Studio-Client": "local"}
PROXY = {"Host": "studio.home.ts.net", "Tailscale-User-Login": "owner@example.test"}
WRITE = {"Origin": ORIGIN, "X-Studio-Client": "local"}


class MobileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        for context in [
            patch.dict(os.environ, {"STUDIO_PORT":"19001","STUDIO_TOKEN":"desktop-secret","STUDIO_MOBILE_PORT":"8768"}),
            patch.object(mobile,"DATA",root), patch.object(backend,"DATA",root),
            patch.object(kanban_routes,"DATA",root), patch.object(vr,"PROJECTS",root/"videos")
        ]:
            context.start()
            self.addCleanup(context.stop)
        mobile.setup()
        backend.setup()
        self.desktop=TestClient(backend.app,base_url="http://127.0.0.1:19001",headers=ADMIN)
        self.phone=TestClient(backend.app,base_url=ORIGIN+":8768",headers=PROXY)
        self.addCleanup(self.phone.close)
        self.addCleanup(self.desktop.close)

    def activate(self):
        self.assertEqual(self.desktop.put("/api/mobile/admin",json={"origin": ORIGIN}).status_code,200)
        return self.desktop.post("/api/mobile/admin/pair").json()

    def pair(self, data):
        return self.phone.post("/api/mobile/pair",headers=WRITE,json={"code":data["code"],"label":"iPhone"})

    def test_default_disabled_and_desktop_unchanged(self):
        self.assertEqual(self.phone.get("/").status_code,403)
        self.assertEqual(self.desktop.get("/").status_code,200)
        self.assertEqual(self.desktop.get("/api/desktop/health").json(),{"desktop":True})
        self.assertFalse(self.desktop.get("/api/mobile/admin").json()["origin"])
        self.assertEqual(self.desktop.put("/api/mobile/admin",json={"origin":"http://192.168.1.2"}).status_code,400)

    def test_private_pairing_and_revoke(self):
        data=self.activate()
        self.assertIn("#code=",data["url"])
        self.assertIsNotNone(data["qr"])
        self.assertEqual(self.phone.get("/",follow_redirects=False).status_code,303)
        self.assertEqual(self.phone.get("/mobile/pair").status_code,200)
        for path in ["/api/jobs","/api/video/projects","/api/quiz/projects","/api/kanban","/static/app.js"]:
            self.assertEqual(self.phone.get(path).status_code,401,path)
        self.assertEqual(self.phone.get("/api/mobile/admin",headers=ADMIN).status_code,403)
        self.assertEqual(self.phone.get("/mobile/pair",headers={"Tailscale-User-Login":""}).status_code,403)
        self.assertEqual(self.phone.post("/api/mobile/pair",headers={**WRITE,"Origin":"https://evil.test"},json={"code":data["code"],"label":"bad"}).status_code,403)
        response=self.pair(data)
        self.assertEqual(response.status_code,200,response.text)
        cookie=response.headers["set-cookie"]
        for attr in ["HttpOnly","Secure","SameSite=strict","Path=/"]:
            self.assertIn(attr,cookie)
        self.assertEqual(self.phone.get("/").status_code,200)
        self.assertEqual(self.phone.get("/api/mobile/session").json(),{"mobile":True,"label":"iPhone"})
        self.assertEqual(self.phone.get("/api/mobile/session",headers={"Tailscale-User-Login":"other@example.test"}).status_code,401)
        self.assertEqual(self.phone.get("/api/desktop/health",headers=ADMIN).status_code,403)
        self.assertEqual(self.pair(data).status_code,401)
        devices=self.desktop.get("/api/mobile/admin").json()["devices"]
        self.assertEqual(len(devices),1)
        self.assertNotIn("hash",devices[0])
        self.assertEqual(self.desktop.delete("/api/mobile/admin/devices/"+devices[0]["id"]).status_code,200)
        self.assertEqual(self.phone.get("/api/jobs").status_code,401)

    def test_shared_board_media_and_csrf(self):
        self.assertEqual(self.pair(self.activate()).status_code,200)
        board=self.phone.get("/api/kanban").json()
        board["columns"][0]["cards"].append({"id":str(uuid.uuid4()),"title":"Projeto no celular","notes":"","tag_id":None})
        self.assertEqual(self.phone.put("/api/kanban",json=board).status_code,403)
        self.assertEqual(self.phone.put("/api/kanban",headers=WRITE,json=board).status_code,200)
        shared=self.desktop.get("/api/kanban").json()
        self.assertEqual(shared["columns"][0]["cards"][0]["title"],"Projeto no celular")
        self.assertEqual(self.desktop.put("/api/kanban",json=board).status_code,409)
        jid=str(uuid.uuid4());directory=backend.DATA/jid;directory.mkdir()
        (directory/"audio.mp3").write_bytes(b"0123456789")
        backend.save({"id":jid,"title":"Audio","status":"done"})
        path=f"/api/jobs/{jid}/audio/mp3"
        self.assertEqual(self.phone.get(path).content,b"0123456789")
        self.assertEqual(self.phone.get(path,headers={"Range":"bytes=2-4"}).content,b"234")
        self.assertEqual(self.phone.get(path,headers={"Range":"bytes=2-4"}).status_code,206)
        self.assertEqual(self.phone.post("/api/mobile/logout",headers=WRITE).status_code,200)
        self.assertEqual(self.phone.get(path).status_code,401)

    def test_expiration_origin_change_manifest_and_conflict(self):
        data=self.activate()
        with patch.object(mobile.time,"time",return_value=data["expires"]+1):
            self.assertEqual(self.pair(data).status_code,401)
        self.assertEqual(self.pair(self.activate()).status_code,200)
        manifest=self.phone.get("/manifest.webmanifest").json()
        self.assertEqual(manifest["start_url"],"/")
        self.assertEqual(manifest["display"],"standalone")
        self.assertIn("no-store",self.phone.get("/sw.js").headers["cache-control"])
        self.assertEqual(self.phone.get("/api/mobile/session",headers={"Host":"wrong.ts.net"}).status_code,403)
        self.assertEqual(self.desktop.put("/api/mobile/admin",json={"origin":""}).status_code,200)
        self.assertEqual(self.phone.get("/api/jobs").status_code,403)
        pid=str(uuid.uuid4());vr.folder(pid).mkdir(parents=True)
        project={"id":pid,"status":"ready","created_at":"2026-12-20"}
        vr.save(project);old=project["revision"];vr.save(project)
        with self.assertRaises(Exception) as caught: vr.check_revision(vr.load(pid),old)
        self.assertEqual(caught.exception.status_code,409)


if __name__ == "__main__":
    unittest.main()
