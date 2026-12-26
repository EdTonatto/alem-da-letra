import os
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from studio import app as backend, modular_desktop

class ModularDesktopTests(unittest.TestCase):
    def test_one_use_bootstrap_and_csrf(self):
        env = {"STUDIO_PORT":"19001","STUDIO_TOKEN":"test-token","STUDIO_MODULAR":"1",
               "STUDIO_TAURI_BOOTSTRAP":"ticket","STUDIO_MOBILE_PORT":""}
        with patch.dict(os.environ, env):
            client = TestClient(backend.app, base_url="http://127.0.0.1:19001")
            self.assertEqual(client.get("/api/desktop/health").status_code, 403)
            self.assertEqual(client.get("/desktop/bootstrap?ticket=wrong").status_code, 403)
            response = client.get("/desktop/bootstrap?ticket=ticket", follow_redirects=False)
            self.assertEqual(response.status_code,303)
            self.assertIn("HttpOnly",response.headers["set-cookie"])
            self.assertEqual(response.headers["referrer-policy"],"no-referrer")
            self.assertEqual(client.get("/api/desktop/health").json(),{"desktop":True})
            self.assertEqual(client.get("/desktop/bootstrap?ticket=ticket").status_code,403)
            self.assertEqual(client.post("/api/desktop/modular/settings",headers={"X-Studio-Client":"local","Origin":"https://evil.example"},json={}).status_code,403)
            self.assertEqual(client.post("/api/desktop/modular/settings",json={}).status_code,403)
            self.assertEqual(client.get("/api/desktop/health",headers={"Host":"evil.example"}).status_code,403)

    def test_electron_cannot_use_modular_bridge(self):
        with patch.dict(os.environ, {"STUDIO_PORT":"19001","STUDIO_TOKEN":"test-token","STUDIO_MODULAR":""}):
            client = TestClient(backend.app, base_url="http://127.0.0.1:19001")
            self.assertEqual(client.get("/api/desktop/modular/preferences",headers={"X-Studio-Session":"test-token"}).status_code,403)

    def test_settings_validation(self):
        self.assertEqual(modular_desktop.validate({"OPENAI_MODEL":"gpt-test","UNKNOWN":"ignored"}),{"OPENAI_MODEL":"gpt-test"})
        with self.assertRaises(ValueError): modular_desktop.validate({"OPENAI_API_KEY":"test key"})

    @unittest.skipUnless(os.name=="nt","Windows DPAPI")
    def test_dpapi_round_trip(self):
        raw=b'{"OPENAI_API_KEY":"test"}'
        encoded=modular_desktop.dpapi(raw,True)
        self.assertNotEqual(encoded,raw)
        self.assertEqual(modular_desktop.dpapi(encoded,False),raw)
