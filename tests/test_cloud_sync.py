import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
from studio import ai_routes as ai, app, cloud_sync as cloud
from fastapi.testclient import TestClient

class CloudSyncTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        for mod in (ai,cloud):
            p=patch.object(mod,"DATA",Path(temp.name));p.start();self.addCleanup(p.stop)
        p=patch.object(cloud,"token",return_value="x"*40);p.start();self.addCleanup(p.stop)
        self.id=str(uuid.uuid4())
        self.task={"id":self.id,"kind":"import_draft","status":"pending","title":"Fictício","payload":{"kind":"meaning","prompt":"Teste fictício","plan":{"title":"Fictício","script":"Roteiro original","narration":"Texto original","description":"Descrição","tracks":[{"title":"Faixa fictícia","artist":"Fictício","year":2000,"youtube_url":None}]}}}
    def test_import_idempotent_and_conflicts(self):
        first=cloud.import_draft(self.task)
        self.assertEqual(first,cloud.import_draft(self.task))
        p=ai.load(self.id)
        edit={"id":str(uuid.uuid4()),"kind":"edit_draft","payload":{"id":self.id,"revision":"stale","script":"novo","narration":"novo"}}
        with self.assertRaisesRegex(ValueError,"mudou"):cloud.action(edit)
        edit["payload"]["revision"]=cloud.revision(p)
        self.assertEqual(cloud.action(edit)[0],"done")
        self.assertEqual(ai.load(self.id)["script"],"novo")
    def test_remote_import_and_approval_outbox(self):
        t={"id":str(uuid.uuid4()),"kind":"narration","title":"Narração","status":"pending","payload":{"id":self.id}}
        calls=[]
        def fake(path,body=None):
            calls.append((path,body))
            return {"tasks":[self.task,t]} if path=="/sync/pull" else {"ok":True}
        with patch.object(cloud,"call",side_effect=fake),patch.object(cloud,"snapshot",return_value={"drafts":[]}):
            cloud.synchronize()
            self.assertEqual(cloud.read_state()[self.id]["status"],"done")
            self.assertEqual(cloud.read_state()[t["id"]]["status"],"awaiting_approval")
            cloud.synchronize()
        self.assertEqual(len(ai.drafts()),1)
        self.assertTrue(any(path=="/sync/result" for path,_ in calls))
    def test_paid_work_requires_approval_no_duplicate(self):
        t={"id":str(uuid.uuid4()),"kind":"narration","title":"Narração","status":"pending","payload":{"id":self.id}}
        cloud.set_status(t,"awaiting_approval",{})
        with patch.object(cloud,"desktop"),patch.object(cloud,"action",return_value=("running",{"narration_id":t["id"]})) as work:
            with self.assertRaises(Exception):cloud.decide(uuid.UUID(t["id"]),cloud.Decision(approve=True),None)
            work.assert_not_called()
            r=cloud.decide(uuid.UUID(t["id"]),cloud.Decision(approve=True,voice_id="test",model="heygen-voice-1"),None)
            self.assertEqual(r["status"],"running")
            with self.assertRaises(Exception):cloud.decide(uuid.UUID(t["id"]),cloud.Decision(approve=True,voice_id="test",model="heygen-voice-1"),None)
            work.assert_called_once()
    def test_refuse(self):
        t={"id":str(uuid.uuid4()),"kind":"render","title":"Render","status":"pending","payload":{"id":self.id}}
        cloud.set_status(t,"awaiting_approval",{})
        with patch.object(cloud,"desktop"),patch.object(cloud,"action") as action:
            self.assertEqual(cloud.decide(uuid.UUID(t["id"]),cloud.Decision(approve=False),None)["status"],"rejected")
            action.assert_not_called()

    def test_prepare_handoff_without_sources(self):
        cloud.import_draft(self.task)
        t={"id":str(uuid.uuid4()),"kind":"prepare","payload":{"id":self.id}}
        with patch.object(cloud.video_routes,"create") as create:
            status,result=cloud.action(t)
            self.assertEqual(status,"done")
            self.assertEqual(result["handoff"],"wizard")
            create.assert_not_called()

    def test_prepare_with_saved_sources(self):
        cloud.import_draft(self.task)
        draft=ai.load(self.id)
        draft["selection"]={"A":str(uuid.uuid4())}
        draft["narration_job"]=str(uuid.uuid4())
        ai.save(draft)
        t={"id":str(uuid.uuid4()),"kind":"prepare","payload":{"id":self.id}}
        pid=str(uuid.uuid4())
        with patch.object(cloud.video_routes,"create",return_value={"id":pid}) as create:
            status,result=cloud.action(t)
            self.assertEqual(status,"running")
            self.assertEqual(result["project_id"],pid)
            self.assertTrue(create.call_args.kwargs["confirm_usage"])
            self.assertEqual(ai.load(self.id)["project_id"],pid)
