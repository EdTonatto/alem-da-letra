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
    def test_core_edit_preserves_other_fields_and_checks_revision(self):
        cloud.import_draft(self.task)
        p=ai.load(self.id)
        task={"kind":"core_edit","payload":{"id":self.id,"revision":cloud.revision(p),"changes":{"description":"Atualizada #teste"}}}
        self.assertEqual(cloud.action(task)[0],"done")
        self.assertEqual(ai.load(self.id)["description"],"Atualizada #teste")
        self.assertEqual(ai.load(self.id)["script"],p["script"])
        with self.assertRaisesRegex(ValueError,"Conflito"):cloud.action(task)

    def test_core_migration_incremental_and_retry(self):
        from studio import cloud_core
        row={"id":self.id,"title":"Fictício"}
        with patch.object(cloud_core,"DATA",cloud.DATA),patch.object(cloud_core,"records",side_effect=lambda:iter([("drafts",row)])):
            with self.assertRaises(RuntimeError):cloud_core.sync_batch(lambda *_:{"ok":False})
            self.assertEqual(cloud_core.sync_batch(lambda *_:{"ok":True}),1)
            self.assertEqual(cloud_core.sync_batch(lambda *_:{"ok":True}),0)
            row["title"]="Alteração"
            self.assertEqual(cloud_core.sync_batch(lambda *_:{"ok":True}),1)
        self.assertEqual(cloud_core.clean({"api_key":"secret","path":"x","title":"ok"}),{"title":"ok"})

    def test_wizard_bind_requires_revision_and_local_source(self):
        cloud.import_draft(self.task)
        p=ai.load(self.id);media_id=str(uuid.uuid4())
        t={"kind":"wizard_bind","payload":{"id":self.id,"revision":cloud.revision(p),"media":{"A":media_id},"narration_job":None,"step":"voice"}}
        with patch.object(cloud.media_routes,"ready_file",return_value=({},None)) as ready:
            self.assertEqual(cloud.action(t)[0],"done")
            self.assertEqual(ai.load(self.id)["selection"],{"A":media_id})
            self.assertEqual(ai.load(self.id)["wizard_step"],"voice")
            ready.assert_called()
            with self.assertRaisesRegex(ValueError,"Conflito"):cloud.action(t)

    def test_asset_import_is_approval_gated(self):
        t={"id":str(uuid.uuid4()),"kind":"asset_import","title":"Arquivo","status":"pending","payload":{"asset_id":str(uuid.uuid4())}}
        with patch.object(cloud,"call",side_effect=lambda path,body=None:{"tasks":[t]} if path.startswith("/sync/pull") else {"ok":True}),patch.object(cloud,"snapshot",return_value={}),patch.object(cloud.cloud_assets,"receive") as receive:
            cloud.synchronize()
            self.assertEqual(cloud.read_state()[t["id"]]["status"],"awaiting_approval")
            receive.assert_not_called()
            with patch.object(cloud,"desktop"):
                receive.return_value={"media_id":str(uuid.uuid4())}
                self.assertEqual(cloud.decide(uuid.UUID(t["id"]),cloud.Decision(approve=True),None)["status"],"done")
                receive.assert_called_once()

    def test_shared_worker_lock(self):
        from studio.worker_lock import exclusive
        with tempfile.TemporaryDirectory() as d:
            with exclusive(d):
                with self.assertRaises(SystemExit):
                    with exclusive(d):pass
            with exclusive(d):pass

    def test_local_relay_lists_and_streams_registered_file_only(self):
        from studio import local_relay
        import json
        class Socket:
            def __init__(self):self.messages=[]
            def send(self,value):self.messages.append(value)
        path=cloud.DATA/"ficticio.mp4";raw=b"abcdef"*100000;path.write_bytes(raw)
        row={"kind":"video","id":self.id,"title":"Fictício","mime":"video/mp4","path":path}
        ws=Socket();session=local_relay.Session(ws);rid=str(uuid.uuid4())
        with patch.object(local_relay,"DATA",cloud.DATA),patch.object(local_relay.cloud_assets,"files",side_effect=lambda:iter([row])):
            session.handle(json.dumps({"op":"list","id":rid,"offset":0}))
            files=json.loads(ws.messages[-1])["items"]
            self.assertEqual(files[0]["id"],self.id);self.assertNotIn("path",files[0])
            session.handle(json.dumps({"id":rid,"op":"open","kind":"video","file_id":self.id,"range":"bytes=100-300000"}))
            self.assertEqual(json.loads(ws.messages[-1])["start"],100)
            session.handle(json.dumps({"id":rid,"op":"read","limit":262144}))
            first=ws.messages[-1];self.assertEqual(first[:36],rid.encode())
            session.handle(json.dumps({"id":rid,"op":"read","limit":37757}))
            self.assertEqual(first[36:]+ws.messages[-1][36:],raw[100:300001])
            self.assertNotIn(rid,session.transfers)
            session.handle(json.dumps({"id":rid,"op":"open","kind":"video","file_id":str(uuid.uuid4()),"range":None}))
            self.assertEqual(json.loads(ws.messages[-1])["status"],404)
            self.assertFalse(local_relay.opted_in())
            local_relay.set_enabled(True);self.assertTrue(local_relay.opted_in())
            local_relay.set_enabled(False);self.assertFalse(local_relay.opted_in())
            with tempfile.TemporaryDirectory() as external:
                outside=Path(external)/"secret.mp4";outside.write_bytes(b"outside")
                with self.assertRaises(ValueError):local_relay.path_for({"path":outside})
        session.close_all()
        self.assertEqual(local_relay.file_range(100,"bytes=-10"),(90,99))
        self.assertEqual(local_relay.file_range(100,"bytes=50-"),(50,99))
        with self.assertRaises(ValueError):local_relay.file_range(100,"bytes=100-")

    def test_remote_import_and_approval_outbox(self):
        t={"id":str(uuid.uuid4()),"kind":"narration","title":"Narração","status":"pending","payload":{"id":self.id}}
        calls=[]
        def fake(path,body=None):
            calls.append((path,body))
            return {"tasks":[self.task,t]} if path.startswith("/sync/pull") else {"ok":True}
        with patch.object(cloud,"call",side_effect=fake),patch.object(cloud,"snapshot",return_value={"drafts":[]}):
            cloud.synchronize()
            self.assertEqual(cloud.read_state()[self.id]["status"],"done")
            self.assertEqual(cloud.read_state()[t["id"]]["status"],"awaiting_approval")
            cloud.synchronize()
        self.assertEqual(len(ai.drafts()),1)
        self.assertTrue(any(path=="/sync/result" for path,_ in calls))
    def test_personal_auto_execution_idempotent(self):
        t={"id":str(uuid.uuid4()),"kind":"narration","title":"Narração","status":"pending","payload":{"id":self.id}}
        with patch.object(cloud,"personal",return_value={"enabled":True,"voice_id":"fake","model":"heygen-voice-1"}),patch.object(cloud,"snapshot",return_value={}),patch.object(cloud,"call",side_effect=lambda path,body=None:{"tasks":[t]} if path.startswith("/sync/pull") else {"ok":True}),patch.object(cloud,"action",return_value=("done",{"draft_id":self.id})) as action:
            cloud.synchronize();cloud.synchronize()
            action.assert_called_once_with(t,"fake","heygen-voice-1")
            self.assertEqual(cloud.read_state()[t["id"]]["status"],"done")

    def test_media_bind_after_real_completion_preserves_stage(self):
        self.task["payload"]["plan"]["tracks"][0]["youtube_url"]="https://www.youtube.com/watch?v=abcdefghijk"
        cloud.import_draft(self.task)
        mid=str(uuid.uuid4())
        t={"id":mid,"kind":"media_download","payload":{"id":self.id,"track_id":"A","url":"https://www.youtube.com/watch?v=abcdefghijk","format":"mp4","quality":"720","authorized":True}}
        with patch.object(cloud.media_routes,"jobs",return_value=[]),patch.object(cloud.media_routes,"create_download",return_value={"id":mid}) as create:
            status,result=cloud.action(t)
            self.assertEqual(status,"running");create.assert_called_once()
        cloud.set_status(t,status,result)
        with patch.object(cloud.media_routes,"get",return_value={"status":"running","progress":42,"message":"Baixando"}):
            cloud.monitor()
            self.assertEqual(cloud.read_state()[mid]["result"]["progress"],42)
        with patch.object(cloud.media_routes,"get",return_value={"status":"done","message":"Arquivo pronto"}):
            cloud.monitor()
        self.assertEqual(ai.load(self.id)["selection"],{"A":mid})
        self.assertEqual(ai.load(self.id)["wizard_step"],"media")
        self.assertEqual(cloud.read_state()[mid]["status"],"done")

    def test_manual_media_link_and_corrected_download(self):
        cloud.import_draft(self.task)
        initial=ai.load(self.id);old_revision=cloud.revision(initial)
        self.assertIsNone(initial["tracks"][0]["youtube_url"])
        url="https://www.youtube.com/watch?v=abcdefghijk"
        t={"id":str(uuid.uuid4()),"kind":"media_download_corrected","payload":{"id":self.id,"track_id":"A","expected_url":None,"url":url,"format":"mp4","quality":"720","authorized":True}}
        with patch.object(cloud.media_routes,"jobs",return_value=[]),patch.object(cloud.media_routes,"create_download",return_value={"id":t["id"]}) as create:
            status,result=cloud.action(t);self.assertEqual(status,"running");create.assert_called_once()
        saved=ai.load(self.id);self.assertEqual(saved["tracks"][0]["youtube_url"],url)
        self.assertEqual(saved["tracks"][0]["reference_source"],"manual")
        self.assertNotEqual(cloud.revision(saved),old_revision)
        cloud.set_status(t,status,result)
        with patch.object(cloud.media_routes,"get",return_value={"status":"done","message":"Synthetic"}):cloud.monitor()
        self.assertEqual(ai.load(self.id)["selection"],{"A":t["id"]})
        with self.assertRaisesRegex(ValueError,"Já existe mídia"):
            cloud.action({"kind":"media_link","payload":{"id":self.id,"track_id":"A","expected_url":url,"url":"https://youtu.be/ABCDEFGHIJK"}})

    def test_save_manual_link_validates_and_preserves_conflict(self):
        cloud.import_draft(self.task)
        a={"id":self.id,"track_id":"A","expected_url":None,"url":"https://youtu.be/abcdefghijk?si=tracking"}
        self.assertEqual(cloud.action({"kind":"media_link","payload":a})[0],"done")
        self.assertEqual(ai.load(self.id)["tracks"][0]["youtube_url"],"https://www.youtube.com/watch?v=abcdefghijk")
        with self.assertRaisesRegex(ValueError,"alterado no PC"):
            cloud.action({"kind":"media_link","payload":{**a,"url":"https://youtu.be/ABCDEFGHIJK"}})
        with self.assertRaises(Exception):
            cloud.action({"kind":"media_link","payload":{**a,"url":"https://evil.example/watch?v=abcdefghijk"}})

    def test_preview_does_not_replace_production(self):
        from studio import cloud_preview
        import json
        pid=str(uuid.uuid4());tid=str(uuid.uuid4());d=cloud.DATA/pid;d.mkdir()
        (d/"video.mp4").write_bytes(b"final")
        (d/"input.wav").write_bytes(b"synthetic")
        p={"id":pid,"revision":4,"status":"ready","video_type":"meaning","timeline":{}}
        def fake_render(scratch,project,timeline,report):
            self.assertEqual((scratch/"input.wav").read_bytes(),b"synthetic")
            (scratch/"video.mp4").write_bytes(b"preview")
        with patch.object(cloud_preview.vr,"folder",return_value=d),patch.object(cloud_preview.vr,"load",return_value=p),patch.object(cloud_preview.video,"render",side_effect=fake_render):
            cloud_preview.run(p,tid,cloud_preview.state_path(pid,tid))
            self.assertEqual((d/"video.mp4").read_bytes(),b"final")
            self.assertEqual(cloud_preview.current(p).read_bytes(),b"preview")
            self.assertIsNone(cloud_preview.current(dict(p,revision=5)))
            self.assertEqual(cloud_preview.status(pid,tid)["status"],"done")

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


    def test_rebuild_preserves_old_until_success_and_detects_conflict(self):
        cloud.import_draft(self.task)
        old,new=str(uuid.uuid4()),str(uuid.uuid4())
        draft=ai.load(self.id)
        draft.update(selection={"A":str(uuid.uuid4())},narration_job=str(uuid.uuid4()),project_id=old)
        ai.save(draft)
        t={"id":str(uuid.uuid4()),"kind":"rebuild","payload":{"id":self.id,"previous_project_id":old}}
        with patch.object(cloud.video_routes,"create",return_value={"id":new}) as create:
            status,result=cloud.action(t)
            create.assert_called_once()
        self.assertEqual(status,"running")
        self.assertEqual(ai.load(self.id)["project_id"],old)
        cloud.set_status(t,status,result)
        with patch.object(cloud.video_routes,"load",return_value={"status":"error"}):cloud.monitor()
        self.assertEqual(ai.load(self.id)["project_id"],old)
        t["id"]=str(uuid.uuid4())
        cloud.set_status(t,"running",result)
        with patch.object(cloud.video_routes,"load",return_value={"status":"ready"}):cloud.monitor()
        self.assertEqual(ai.load(self.id)["project_id"],new)
        self.assertEqual(ai.load(self.id)["previous_project_ids"],[old])
        draft=ai.load(self.id);base=cloud.revision(draft)
        draft["description"]="Alteração durante análise";ai.save(draft)
        cloud.promote_rebuild({"draft_id":self.id,"project_id":str(uuid.uuid4()),"previous_project_id":new,"base_revision":base})
        self.assertEqual(ai.load(self.id)["project_id"],new)
