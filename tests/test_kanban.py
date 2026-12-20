import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from studio import app as backend, kanban_routes

HEADERS = {"X-Studio-Client": "local"}


class KanbanTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        mock = patch.object(kanban_routes, "DATA", self.data)
        mock.start()
        self.addCleanup(mock.stop)
        self.client = TestClient(backend.app, base_url="http://127.0.0.1:8767")

    def get(self):
        response = self.client.get("/api/kanban")
        self.assertEqual(response.status_code, 200)
        return response.json()

    def save(self, board):
        return self.client.put("/api/kanban", json=board, headers=HEADERS)

    def test_persistent_board_crud_and_move(self):
        board = self.get()
        self.assertEqual(board["revision"], 0)
        self.assertEqual(len(board["columns"]), 5)
        self.assertEqual(self.get(), board)
        column = {"id": str(uuid4()), "name": "  Samples  ", "cards": []}
        idea = {"id": str(uuid4()), "title": "  Gotye  ", "notes": "Pesquisar Luiz Bonfá."}
        column["cards"].append(idea)
        board["columns"].append(column)
        self.assertEqual(self.client.put("/api/kanban", json=board).status_code, 403)
        response = self.save(board)
        self.assertEqual(response.status_code, 200, response.text)
        board = response.json()
        self.assertEqual(board["revision"], 1)
        self.assertEqual(board["columns"][-1]["name"], "Samples")
        self.assertEqual(board["columns"][-1]["cards"][0]["title"], "Gotye")
        self.assertEqual(self.get(), board)
        self.assertTrue((self.data / "kanban.sqlite3").exists())
        idea = board["columns"][-1]["cards"].pop()
        board["columns"][1]["cards"].append(idea)
        board["columns"].pop()
        board["columns"][1]["name"] = "Pesquisa musical"
        board["columns"].reverse()
        result = self.save(board).json()
        self.assertEqual(result["columns"][-2]["cards"][0]["id"], idea["id"])
        self.client = TestClient(backend.app, base_url="http://127.0.0.1:8767")
        self.assertEqual(self.get(), result)
        result["columns"] = []
        self.assertEqual(self.save(result).status_code, 200)
        self.assertEqual(self.get()["columns"], [])

    def test_stale_write_rejected(self):
        first, stale = self.get(), self.get()
        first["columns"][0]["name"] = "Alteração atual"
        saved = self.save(first).json()
        stale["columns"][0]["name"] = "Alteração antiga"
        self.assertEqual(self.save(stale).status_code, 409)
        self.assertEqual(self.get(), saved)

    def test_validation_no_data_loss(self):
        original = self.get()
        board = self.get()
        board["columns"][0]["name"] = " "
        self.assertEqual(self.save(board).status_code, 422)
        board = self.get()
        board["columns"][1]["id"] = board["columns"][0]["id"]
        self.assertEqual(self.save(board).status_code, 422)
        board = self.get()
        board["columns"][0]["cards"] = [{"id": str(uuid4()), "title": "idea", "notes": "x"*4001}]
        self.assertEqual(self.save(board).status_code, 422)
        self.assertEqual(self.get(), original)

    def test_shared_tag_lifecycle(self):
        tags="/api/kanban/tags"
        tag=self.client.post(tags,json={"name":"  Samples  "},headers=HEADERS).json()
        self.assertEqual(tag["name"],"Samples")
        self.assertEqual(self.client.post(tags,json={"name":"samples"},headers=HEADERS).status_code,409)
        board=self.get()
        board["columns"][0]["cards"].append({"id":str(uuid4()),"title":"Gotye","tag_id":tag["id"]})
        board=self.save(board).json()
        self.assertEqual(board["columns"][0]["cards"][0]["tag_id"],tag["id"])
        url=tags+"/"+tag["id"]
        self.assertEqual(self.client.put(url,json={"name":"De onde veio esse som?"},headers=HEADERS).status_code,200)
        self.assertEqual(self.client.get(tags).json()[0]["name"],"De onde veio esse som?")
        self.assertEqual(self.get()["columns"][0]["cards"][0]["tag_id"],tag["id"])
        self.assertEqual(self.client.delete(url,headers=HEADERS).status_code,200)
        self.assertEqual(self.client.get(tags).json(),[])
        current=self.get()
        self.assertIsNone(current["columns"][0]["cards"][0]["tag_id"])
        self.assertEqual(current["columns"][0]["cards"][0]["title"],"Gotye")
        self.assertEqual(self.save(board).status_code,409)
