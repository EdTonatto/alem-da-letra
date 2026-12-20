import json
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient
from studio import app, social, social_routes, video_routes


class ProviderTests(unittest.TestCase):
    def run_adapter(self,platform,handler,env):
        with tempfile.TemporaryDirectory() as td,patch.dict("os.environ",env,clear=True),patch.object(social.time,"sleep"):
            path=Path(td)/"test.mp4";path.write_bytes(b"fake-video")
            with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                return getattr(social,platform)(client,{"title":"Video","caption":"Description #tag","privacy":"public","made_for_kids":False},path,lambda *a,**kw:None)

    def test_youtube_upload(self):
        calls=[]
        def handler(req):
            calls.append(req)
            if req.method=="POST":
                self.assertEqual(json.loads(req.content)["status"]["privacyStatus"],"public")
                return httpx.Response(200,headers={"Location":"https://www.googleapis.com/upload/youtube/v3/videos?upload_id=test"})
            self.assertEqual(req.content,b"fake-video")
            self.assertEqual(req.headers["Content-Range"],"bytes 0-9/10")
            return httpx.Response(201,json={"id":"abcdefghijk"})
        result=self.run_adapter("youtube",handler,{"YOUTUBE_ACCESS_TOKEN":"secret"})
        self.assertEqual(result["status"],"submitted")
        self.assertEqual(len(calls),2)

    def test_instagram_local_reel(self):
        calls=[]
        def handler(req):
            calls.append(req)
            if req.url.path.endswith("/media"):
                self.assertIn(b"upload_type=resumable",req.content)
                return httpx.Response(200,json={"id":"123","uri":"https://rupload.facebook.com/ig-api-upload/v26.0/123"})
            if req.url.host=="rupload.facebook.com":
                self.assertEqual(req.content,b"fake-video")
                return httpx.Response(200,json={"success":True})
            if req.method=="GET":
                return httpx.Response(200,json={"status_code":"FINISHED"})
            self.assertTrue(req.url.path.endswith("/media_publish"))
            return httpx.Response(200,json={"id":"321"})
        result=self.run_adapter("instagram",handler,{"INSTAGRAM_ACCESS_TOKEN":"secret","INSTAGRAM_USER_ID":"999"})
        self.assertEqual(result["status"],"published")
        self.assertEqual(len(calls),4)

    def test_tiktok_draft_not_public_post(self):
        calls=[]
        def handler(req):
            calls.append(req)
            if req.url.path.endswith("/init/"):
                self.assertIn("/inbox/",req.url.path)
                self.assertEqual(json.loads(req.content)["source_info"]["total_chunk_count"],1)
                return httpx.Response(200,json={"data":{"publish_id":"draft-id","upload_url":"https://open-upload.tiktokapis.com/upload?token=secret"},"error":{"code":"ok"}})
            if req.method=="PUT":
                self.assertEqual(req.content,b"fake-video")
                return httpx.Response(201)
            return httpx.Response(200,json={"data":{"status":"SEND_TO_USER_INBOX"},"error":{"code":"ok"}})
        result=self.run_adapter("tiktok",handler,{"TIKTOK_ACCESS_TOKEN":"secret"})
        self.assertEqual(result["status"],"draft")
        self.assertEqual(result["remote_id"],"draft-id")
        self.assertEqual(len(calls),3)

    def test_malicious_transfer_url_rejected(self):
        with self.assertRaises(social.UncertainUpload):
            social.safe_url("https://evil.example/upload",{"www.googleapis.com"},"/upload/")


class RouteTests(unittest.TestCase):
    def test_queue_confirmation_duplicate_history_and_recovery(self):
        with tempfile.TemporaryDirectory() as td,patch.object(video_routes,"PROJECTS",Path(td)),patch.dict("os.environ",{
            "YOUTUBE_ACCESS_TOKEN":"secret","INSTAGRAM_USER_ID":"123","INSTAGRAM_ACCESS_TOKEN":"secret","TIKTOK_ACCESS_TOKEN":"secret"}):
            with TestClient(app.app,base_url="http://127.0.0.1:8767",headers={"X-Studio-Client":"local"}) as client:
                ident=str(uuid.uuid4());d=Path(td)/ident;d.mkdir()
                video_routes.save(dict(id=ident,title="Title",artist="Artist",status="done",created_at="now",publication={"ready_at":"approved","description":"desc","hashtags":"#tag"}))
                (d/"video.mp4").write_bytes(b"snapshot")
                url="/api/social/projects/"+ident
                body={"platforms":["youtube","instagram","tiktok"],"confirm":True,"privacy":"public","made_for_kids":False,"ready_at":"approved"}
                self.assertEqual(client.post(url,json=dict(body,confirm=False)).status_code,422)
                self.assertEqual(client.post(url,json=dict(body,ready_at="wrong")).status_code,409)
                def upload(job,path,progress):
                    self.assertEqual(path.read_bytes(),b"snapshot")
                    self.assertEqual(job["caption"],"desc\n\n#tag")
                    return {"status":"draft" if job["platform"]=="tiktok" else "published","remote_id":"id","message":"OK"}
                with patch.object(social,"upload",side_effect=upload):
                    r=client.post(url,json=body)
                    self.assertEqual(r.status_code,202,r.text)
                    for _ in range(100):
                        rows=client.get(url).json()
                        if all(j["status"] not in social_routes.ACTIVE for j in rows):break
                        time.sleep(.02)
                self.assertEqual(len(rows),3)
                self.assertEqual({j["status"] for j in rows},{"draft","published"})
                self.assertNotIn("secret",json.dumps(rows))
                self.assertEqual(client.post(url,json=body).status_code,409)
                with patch.object(social,"check_tiktok",return_value={"status":"published","message":"confirmed"}):
                    draft=next(j for j in rows if j["platform"]=="tiktok")
                    self.assertEqual(client.post(url+"/jobs/"+draft["id"]+"/check").json()["status"],"published")
                job=social_routes.jobs(ident)[0];job["status"]="uploading";social_routes.save(job)
                social_routes.recover()
                self.assertEqual(social_routes.jobs(ident)[0]["status"],"uncertain")
