import json
import struct
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from studio.app import app

ROOT = Path(__file__).resolve().parents[1]


class BrandingTests(unittest.TestCase):
    def test_icon_assets_and_windows_configuration(self):
        f = ROOT / "static/favicon.ico"
        ico = f.read_bytes()
        self.assertEqual(ico, (ROOT / "desktop/build/icon.ico").read_bytes())
        reserved, kind, count = struct.unpack_from("<HHH", ico)
        self.assertEqual((reserved, kind), (0, 1))
        sizes = set()
        for i in range(count):
            width, height, _, _, _, bits, length, offset = struct.unpack_from("<BBBBHHII", ico, 6 + 16*i)
            sizes.add((width or 256, height or 256))
            self.assertEqual(bits, 32)
            self.assertLessEqual(offset + length, len(ico))
        self.assertEqual(sizes, {(n,n) for n in (16,24,32,48,64,128,256)})
        png = (ROOT / "static/app-icon.png").read_bytes()
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack_from(">II",png,16),(256,256))
        config = json.loads((ROOT/"desktop/package.json").read_text())["build"]
        self.assertTrue(config["win"]["signAndEditExecutable"])
        self.assertEqual(config["win"]["icon"], "build/icon.ico")
        for name in ("installerIcon", "uninstallerIcon", "installerHeaderIcon"):
            self.assertEqual(config["nsis"][name], "build/icon.ico")
        self.assertTrue(config["nsis"]["createDesktopShortcut"])
        self.assertTrue(config["nsis"]["createStartMenuShortcut"])

    def test_web_favicon_and_sidebar(self):
        client = TestClient(app, base_url="http://127.0.0.1:8767")
        page = client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn('href="/favicon.ico"', page.text)
        self.assertIn('src="/static/app-icon.png"', page.text)
        icon = client.get("/favicon.ico")
        self.assertEqual(icon.status_code, 200)
        self.assertEqual(icon.content, (ROOT/"static/favicon.ico").read_bytes())
        self.assertEqual(client.get("/static/app-icon.png").status_code, 200)
