import base64
import hashlib
import io
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from studio import ai_routes as ai, video_routes as vr, cloud_sync as cloud

def sample_image(color="purple"):
    out=io.BytesIO()
    Image.new("RGB",(90,160),color).save(out,format="PNG")
    return out.getvalue()

class DraftPublicationTests(unittest.TestCase):
    def test_inherit_all_types_and_preserve_manual_changes(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(ai,"DATA",Path(temp)),patch.object(vr,"PROJECTS",Path(temp)/"videos"),patch.object(vr.kanban_routes,"resolved_tag",return_value=None):
            for kind in ("meaning","sample","quiz","ranking"):
                did,pid=uuid.uuid4(),uuid.uuid4()
                ai.save(dict(id=str(did),kind=kind,created_at="2026-01-01",title="Teste",project_id=str(pid),description="Descrição pronta\n\n#teste #art"))
                p=ai.attach_cover(did,sample_image())
                d=vr.folder(pid);d.mkdir(parents=True);(d/"video.mp4").write_bytes(b"fixture")
                vr.save(dict(id=str(pid),title="Teste",artist="Fictício",status="done",video_type=kind,created_at="2026-01-01"))
                ready=vr.mark_publication(pid)
                self.assertEqual(ready["description"],p["description"]);self.assertEqual(ready["hashtags"],"")
                self.assertEqual((d/ready["cover"]).read_bytes(),ai.cover_path(p).read_bytes())
                vr.save_publication(pid,description="Texto revisado",hashtags="",cover=None,remove_cover=True,tag_id=None)
                vr.unmark_publication(pid)
                ready=vr.mark_publication(pid)
                self.assertEqual(ready["description"],"Texto revisado");self.assertIsNone(ready["cover"])

    def test_cloud_cover_verification_and_idempotence(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(ai,"DATA",Path(temp)),patch.object(cloud,"DATA",Path(temp)):
            did,asset=uuid.uuid4(),uuid.uuid4()
            ai.save(dict(id=str(did),title="Teste",kind="meaning",created_at="2026",project_id=None))
            raw=sample_image();sha=hashlib.sha256(raw).hexdigest()
            task=dict(id=str(asset),kind="cover_asset",payload=dict(id=str(did),upload_id=str(asset),size=len(raw),sha256=sha))
            response={"parts":[base64.b64encode(raw[:50]).decode(),base64.b64encode(raw[50:]).decode()]}
            with patch.object(cloud,"call",return_value=response) as call:
                cloud.receive_cover(task)
                cloud.receive_cover(task)
                call.assert_called_once()
            self.assertTrue(ai.cover_path(ai.load(did)).exists())
            bad={**task,"payload":{**task["payload"],"upload_id":str(uuid.uuid4()),"sha256":"0"*64}}
            with patch.object(cloud,"call",return_value=response),self.assertRaises(ValueError):cloud.receive_cover(bad)
