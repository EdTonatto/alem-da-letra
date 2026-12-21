"""Optional real Chromium smoke test; exercised by Windows CI with bundled browser."""
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.getenv("STUDIO_TEST_MOBILE_BROWSER") == "1", "Requires Chromium")
class BrowserTests(unittest.TestCase):
    def test_desktop_and_touch_layout(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as temp, socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
            probe.close()
            if port == 8768:
                self.skipTest("Companion port chosen as desktop port")
            token = "browser-smoke-desktop-token"
            url = f"http://127.0.0.1:{port}"
            headers = {"X-Studio-Session": token}
            env = {**os.environ, "STUDIO_HOME": temp, "STUDIO_TOKEN": token, "STUDIO_PORT": str(port)}
            process = subprocess.Popen([sys.executable, str(ROOT / "run.py"), "--desktop"], env=env,
                                       cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                with httpx.Client(trust_env=False, timeout=2) as client:
                    for _ in range(100):
                        try:
                            if client.get(url + "/api/desktop/health", headers=headers).status_code == 200:
                                break
                        except httpx.HTTPError:
                            pass
                        time.sleep(.1)
                    else:
                        self.fail("Desktop backend did not start")
                    admin = {"X-Studio-Session": token, "X-Studio-Client": "local"}
                    config = client.get(url + "/api/mobile/admin", headers=admin).json()
                    self.assertTrue(config["available"])
                    self.assertEqual(client.get("http://127.0.0.1:8768/api/jobs", headers=headers).status_code, 403)
                    external_origin = "https://studio.test.ts.net"
                    self.assertEqual(client.put(url + "/api/mobile/admin", headers=admin,
                                               json={"origin": external_origin}).status_code, 200)
                    pair = client.post(url + "/api/mobile/admin/pair", headers=admin).json()
                    with sync_playwright() as pw:
                        browser = pw.chromium.launch()
                        desktop = browser.new_context(viewport={"width":1440,"height":900}, extra_http_headers=headers)
                        desktop.add_init_script("""window.studioDesktop={
                            mobilePreferences:async()=>({keepRunning:false,startLogin:false}),
                            setMobilePreferences:async p=>p
                        };""")
                        page = desktop.new_page()
                        page.goto(url)
                        page.locator('[data-page="connection"]').click()
                        page.wait_for_function("document.querySelector('#mobileStatus').textContent.includes('Ativado')")
                        self.assertTrue(page.locator("#desktopSettings").is_visible())
                        self.assertTrue(page.locator("#mobileSettings").is_visible())
                        desktop.close()

                        phone = browser.new_context(viewport={"width":390,"height":844}, is_mobile=True,
                                                    has_touch=True, device_scale_factor=2, service_workers="block")
                        # Simulate the HTTPS reverse proxy using Chromium interception.
                        # The HTTP requests still use the real second listener, and
                        # Chromium handles secure cookies and origins as a browser.
                        def proxy(route):
                            request = route.request
                            path = request.url.removeprefix(external_origin)
                            forward = {k:v for k,v in request.all_headers().items()
                                       if k.lower() not in {"host","content-length","accept-encoding","connection"}}
                            forward.update({"Host":"studio.test.ts.net","Tailscale-User-Login":"mobile-test@example.test"})
                            response = client.request(request.method, "http://127.0.0.1:8768"+path,
                                                      headers=forward, content=request.post_data_buffer, timeout=10)
                            result_headers = {k:v for k,v in response.headers.items()
                                              if k.lower() not in {"content-length","content-encoding","transfer-encoding"}}
                            route.fulfill(status=response.status_code, headers=result_headers, body=response.content)
                        phone.route(external_origin+"/**", proxy)
                        page = phone.new_page()
                        errors=[]
                        page.on("pageerror", lambda error: errors.append(str(error)))
                        page.goto(pair["url"])
                        page.locator("#pairLabel").fill("iPhone smoke")
                        page.locator("#pairSubmit").click()
                        page.wait_for_url(external_origin+"/")
                        page.wait_for_function("document.querySelector('#mobileOnline').textContent.includes('online')")
                        for name in ["ideas","create","video","readyVideos","media","usage","connection","activity"]:
                            button=page.locator(f'[data-page="{name}"]')
                            if not button.is_visible():
                                page.locator("#mobileMore").click()
                            button.click()
                            page.locator("#"+name).wait_for(state="visible")
                            dimensions=page.evaluate("({viewport:document.documentElement.clientWidth,content:document.documentElement.scrollWidth})")
                            self.assertLessEqual(dimensions["content"],dimensions["viewport"]+2, name)
                        self.assertFalse(page.locator("#desktopSettings").is_visible())
                        self.assertTrue(page.locator("#remoteSettings").is_visible() is False) # activity selected
                        page.locator('[data-page="video"]').click()
                        page.locator("#quizType").click()
                        page.locator("#quizEmpty").wait_for(state="visible")
                        self.assertFalse(errors, errors)
                        browser.close()
            finally:
                process.terminate()
                try:process.wait(8)
                except subprocess.TimeoutExpired:process.kill();process.wait()


if __name__ == "__main__":
    unittest.main()
