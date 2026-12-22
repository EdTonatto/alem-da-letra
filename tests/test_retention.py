import os
import unittest
from pathlib import Path
from studio import retention, cinematic

SCRIPT = """ALÉM DA LETRA — SIGNIFICADO
PERFIL: ALTA RETENÇÃO
GANCHO VISUAL: Você percebeu a mudança?
M01 — SOMENTE MÚSICA A
FUNÇÃO: GANCHO MUSICAL
N01 — NARRAÇÃO A
FALA: A melodia muda de sentido quando percebemos a história.
DESTAQUE VISUAL: muda de sentido
M02 — SOMENTE MÚSICA A
"""
PROJECT = {"script_format":"detailed", "script":SCRIPT}
SCENES = [
    {"type":"music","start":0,"end":3},
    {"type":"narration","start":3,"end":8},
    {"type":"music","start":8,"end":11},
]
CUES = [
    {"type":"music","start":0,"end":2,"text":"muda de sentido"},
    {"type":"narration","start":3,"end":4,"text":"A melodia muda"},
    {"type":"narration","start":4,"end":6,"text":"de sentido quando percebemos a história."},
]

class RetentionTests(unittest.TestCase):
    def test_profile_auto_settings_and_old_projects(self):
        self.assertEqual(retention.direction(PROJECT),{"hook":"Você percebeu a mudança?","highlights":["muda de sentido"]})
        self.assertTrue(cinematic.settings(PROJECT).retention)
        self.assertFalse(cinematic.settings({}).retention)
        self.assertIsNone(retention.direction(dict(PROJECT,video_type="sample")))
        self.assertIsNone(retention.direction(dict(PROJECT,script_format="timestamped")))

    def test_uses_real_cues_not_script_estimates(self):
        cfg = cinematic.settings(PROJECT)
        result = retention.overlays(PROJECT,cfg,SCENES,CUES,11)
        self.assertEqual(result[0],{"kind":"hook","start":0,"end":3,"text":"Você percebeu a mudança?"})
        self.assertEqual(result[1],{"kind":"highlight","start":3,"end":5.2,"text":"muda de sentido"})
        shifted = [dict(c,start=c["start"]+1,end=c["end"]+1) if c["type"]=="narration" else c for c in CUES]
        result = retention.overlays(PROJECT,cfg,SCENES,shifted,11)
        self.assertEqual(result[1]["start"],4)
        self.assertEqual(len(retention.overlays(PROJECT,cfg,SCENES,CUES[:1],11)),1)
        self.assertEqual(retention.overlays(PROJECT,cinematic.CinematicSettings(),SCENES,CUES,11),[])
        ambiguous = CUES + [{"type":"narration","start":6,"end":7,"text":"muda de sentido"}]
        self.assertEqual(len(retention.overlays(PROJECT,cfg,SCENES,ambiguous,11)),1)

    def test_manual_hook_and_content_validation(self):
        cfg = cinematic.CinematicSettings(retention=True,hook_text="Outra abertura?")
        self.assertEqual(retention.overlays(PROJECT,cfg,SCENES,CUES,11)[0]["text"],"Outra abertura?")
        self.assertEqual(retention.overlays(dict(PROJECT,video_type="sample"),cfg,SCENES,CUES,11),[])
        with self.assertRaisesRegex(ValueError,"GANCHO VISUAL"):
            retention.direction(dict(PROJECT,script=SCRIPT.replace("Você percebeu a mudança?","x"*91)))
        with self.assertRaisesRegex(ValueError,"DESTAQUE VISUAL"):
            retention.direction(dict(PROJECT,script=SCRIPT.replace("DESTAQUE VISUAL: muda de sentido","DESTAQUE VISUAL: frase inventada")))


    @unittest.skipUnless(os.getenv("STUDIO_TEST_MOBILE_BROWSER") == "1", "Chromium required")
    def test_html_first_frame_and_lyric(self):
        from playwright.sync_api import sync_playwright
        from studio import quiz_motion
        from studio.kinetic import CaptionSettings
        model = {"title":"Canção","artist":"Artista","fps":30,"duration":11,"frames":330,
                 "settings":cinematic.settings(PROJECT).model_dump(),"caption":CaptionSettings().model_dump(),
                 "scenes":SCENES,"cues":[{"type":"music","start":0,"end":3,"text":"Original","translation":"Tradução","words":[],"mode":"classic"}],
                 "levels":[.2]*330,"sample":None,
                 "overlays":retention.overlays(PROJECT,cinematic.settings(PROJECT),SCENES,CUES,11)}
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, **quiz_motion.browser_options())
            try:
                page = browser.new_page(viewport={"width":1080,"height":1920})
                page.goto((Path(__file__).resolve().parents[1]/"static"/"cinematic-render.html").as_uri())
                page.evaluate("async m => {window.c=await StudioCinema.mount(document.getElementById('stage'),m)}",model)
                editor = page.locator(".cinema-editorial")
                self.assertTrue(editor.is_visible())
                self.assertEqual(editor.evaluate("e=>getComputedStyle(e).opacity"),"1")
                self.assertEqual(page.locator(".cinema-editorial-text").inner_text(),"Você percebeu a mudança?")
                self.assertEqual(page.locator(".cinema-translation").inner_text(),"Tradução")
                self.assertLess(editor.bounding_box()["y"]+editor.bounding_box()["height"],page.locator(".cinema-caption").bounding_box()["y"])
                page.evaluate("window.c.seek(120)")
                self.assertEqual(page.locator(".cinema-editorial-text").inner_text(),"muda de sentido")
                page.evaluate("window.c.seek(240)")
                self.assertFalse(editor.is_visible())
            finally:
                browser.close()
