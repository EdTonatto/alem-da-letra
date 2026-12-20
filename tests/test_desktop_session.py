import os
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from studio import app as backend

class DesktopSessionTests(unittest.TestCase):
    def test_private_port_and_session_header(self):
        with patch.dict(os.environ, {"STUDIO_PORT":"19001","STUDIO_TOKEN":"test-token"}):
            client=TestClient(backend.app,base_url="http://127.0.0.1:19001")
            self.assertEqual(client.get("/api/desktop/health").status_code,403)
            self.assertEqual(client.get("/api/desktop/health",headers={"X-Studio-Session":"wrong"}).status_code,403)
            self.assertEqual(client.get("/api/desktop/health",headers={"X-Studio-Session":"test-token"}).json(),{"desktop":True})
            self.assertEqual(client.get("/api/desktop/health",headers={"X-Studio-Session":"test-token","Host":"localhost:8767"}).status_code,403)
            self.assertEqual(client.post("/api/unknown",headers={"X-Studio-Session":"test-token","X-Studio-Client":"local","Origin":"https://example.com"}).status_code,403)
