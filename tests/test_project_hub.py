import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
from fastapi import HTTPException
from studio import ai_routes as ai, project_hub as hub, video_routes as vr

class ProjectHubTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        for target,value in ((ai,"DATA"),(vr,"PROJECTS")):
            p=patch.object(target,value,self.root if target is ai else self.root/"videos")
            p.start();self.addCleanup(p.stop)
        self.did=uuid.uuid4();self.pid=uuid.uuid4()
        self.p={"id":str(self.pid),"title":"Song","status":"ready","created_at":"2026-01-01","video_type":"meaning"}
        vr.folder(self.pid).mkdir(parents=True)
        vr.save(self.p)
        ai.save({"id":str(self.did),"title":"Song","cloud_task":str(self.did),"kind":"meaning","created_at":"2026-01-01","project_id":str(self.pid)})
    def test_inventory_and_delete(self):
        rows=hub.inventory()
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["source"],"MCP")
        self.assertTrue(hub.delete("draft",self.did)["deleted"])
        self.assertEqual(hub.inventory(),[])
        self.assertTrue(hub.deleted_draft(self.did))
        self.assertTrue((hub.trash()/"assemblies"/str(self.pid)/"project.json").exists())
    def test_busy_project_cannot_delete(self):
        self.p["status"]="rendering";vr.save(self.p)
        with self.assertRaises(HTTPException) as e:hub.delete("draft",self.did)
        self.assertEqual(e.exception.status_code,409)
        self.assertEqual(len(hub.inventory()),1)
    def test_linked_cannot_delete_independently(self):
        with self.assertRaises(HTTPException) as e:hub.delete("assembly",self.pid)
        self.assertEqual(e.exception.status_code,409)
