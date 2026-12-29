"""Full production navigation with fictitious local media and saved narration."""
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path

import httpx

ROOT=Path(__file__).resolve().parents[1]

@unittest.skipUnless(os.environ.get("STUDIO_TEST_GUIDED_BROWSER")=="1","Requires Chromium")
class GuidedBrowserTests(unittest.TestCase):
    def test_cloud_draft_to_assembly_with_saved_sources(self):
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as td, socket.socket() as sock:
            sock.bind(("127.0.0.1",0));port=sock.getsockname()[1];sock.close()
            token="wizard-browser-test";base=f"http://127.0.0.1:{port}"
            env={**os.environ,"STUDIO_HOME":td,"STUDIO_PORT":str(port),"STUDIO_TOKEN":token,
                 "STUDIO_SYNC_TOKEN":"","HEYGEN_API_KEY":"","OPENAI_API_KEY":""}
            data=Path(td)/"data";drafts=data/"ai-workflows";drafts.mkdir(parents=True)
            draft=str(uuid.uuid4());voice=str(uuid.uuid4());mid=str(uuid.uuid4())
            url="https://www.youtube.com/watch?v=abcdefghijk"
            plan=dict(id=draft,kind="meaning",title="Projeto fictício",prompt="Teste fictício",script="Roteiro técnico original",
                      narration="Texto de narração original.",description="Descrição",created_at="2026-01-01T00:00:00Z",
                      project_id=None,cloud_task=draft,tracks=[dict(id="A",title="Música fictícia",artist="Artista fictício",youtube_url=url)])
            (drafts/(draft+".json")).write_text(json.dumps(plan),encoding="utf-8")
            media=data/"media"/mid;media.mkdir(parents=True)
            (media/"job.json").write_text(json.dumps(dict(id=mid,title="Mídia local",format="mp3",url=url,status="done",
                  progress=100,created_at="2026-01-01T00:00:00Z",message="Pronto")),encoding="utf-8")
            (media/"media.mp3").write_bytes(b"fixture")
            code="""from studio import app
app.setup()
app.save(dict(id=%r,title="Narração fictícia",text="Texto de narração original.",status="done",kind="tts",voice_name="Teste",model="heygen-voice-1",created_at="2026-01-01T00:00:00Z"))
"""%voice
            # Embedded Windows Python uses python312._pth, so cwd and PYTHONPATH
            # are not enough to find the repository in a child process. Bootstrap
            # its import path explicitly, just like the installed Tauri launcher.
            bootstrap="import sys; sys.path.insert(0, sys.argv[1]); "
            subprocess.run([sys.executable,"-c",bootstrap+code,str(ROOT)],cwd=ROOT,env=env,check=True)
            launch=bootstrap+"import runpy; sys.argv=[sys.argv[2], '--desktop']; runpy.run_path(sys.argv[0], run_name='__main__')"
            process=subprocess.Popen([sys.executable,"-c",launch,str(ROOT),str(ROOT/"run.py")],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            try:
                headers={"X-Studio-Session":token,"X-Studio-Client":"local"}
                with httpx.Client(trust_env=False,timeout=2) as client:
                    for _ in range(100):
                        try:
                            if client.get(base+"/api/desktop/health",headers=headers).status_code==200:break
                        except httpx.HTTPError:pass
                        time.sleep(.1)
                    else:self.fail("Backend did not start")
                    with sync_playwright() as pw:
                        opts={"executable_path":shutil.which("chromium")} if os.environ.get("STUDIO_USE_SYSTEM_CHROMIUM")=="1" else {}
                        browser=pw.chromium.launch(**opts)
                        page=browser.new_page(viewport={"width":1440,"height":900},extra_http_headers=headers)
                        errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                        page.goto(base)
                        page.locator("#aiWizard").wait_for(state="visible")
                        page.wait_for_function("id=>[...document.querySelector('#aiDrafts').options].some(x=>x.value===id)",arg=draft)
                        page.select_option("#aiDrafts",draft)
                        page.locator("#aiReview").wait_for(state="visible")
                        self.assertTrue(page.locator("#aiNextMedia").is_disabled())
                        page.check("#aiPlanApproved");page.click("#aiNextMedia")
                        page.locator("#aiMediaStage").wait_for(state="visible")
                        page.wait_for_function("document.querySelector('#aiMediaCount').textContent.includes('1 / 1')")
                        self.assertTrue(page.locator("#aiNextVoice").is_disabled())
                        page.check("#aiApprove");page.click("#aiNextVoice")
                        page.locator("#aiVoiceStage").wait_for(state="visible")
                        page.wait_for_function("id=>document.querySelector('#aiNarrationJob').value===id",arg=voice)
                        self.assertEqual(page.input_value("#scriptInput"),plan["narration"])
                        page.click("#aiOpen");page.locator("#aiVideoStage").wait_for(state="visible")
                        self.assertEqual(page.input_value("#libraryMusic"),mid)
                        self.assertEqual(page.input_value("#narrationChoice"),voice)
                        self.assertEqual(page.input_value("#videoScript"),plan["script"])
                        self.assertFalse(page.is_checked("#videoConfirm"))
                        self.assertEqual(page.locator("#inputWizardProgress").inner_text(),"Etapa 4 de 4")
                        self.assertEqual(errors,[])
                        browser.close()
                    saved=json.loads((drafts/(draft+".json")).read_text())
                    self.assertEqual(saved["wizard_step"],"assembly")
                    self.assertEqual(saved["selection"],{"A":mid})
                    self.assertEqual(saved["narration_job"],voice)
            finally:
                process.terminate();process.wait(timeout=15)
