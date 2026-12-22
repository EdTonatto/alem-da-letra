import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from studio import sample, video, video_routes, cinematic, app as backend
from test_video import wav_bytes

META={"a":{"title":"Faixa A","artist":"Artista A","year":2020},"b":{"title":"Faixa B","artist":"Artista B","year":1980},"relationship":"sample","connection":"Motivo instrumental"}
SCRIPT="N01 — NARRAÇÃO A — 0–0.4 s\nFala: Escute.\nM01 — SOMENTE MÚSICA A — 0.4–0.8 s\nM02 — SOMENTE MÚSICA B — 0.8–1.2 s\nM03 — SOMENTE MÚSICA A — 1.2–1.6 s"
def segment(kind,track,start,end,output):
    return dict(type=kind,start=start,end=end,music_track=track,music_start=start,output_start=output,output_end=output+end-start,captions=[])

class SampleTests(unittest.TestCase):
    def test_metadata_and_reviewed_scene_sequence(self):
        self.assertEqual(sample.SampleMetadata.model_validate(META).b.year,1980)
        t,total=video.validate_timeline({"segments":[segment("narration","A",0,.4,0),segment("music","A",.3,.7,.4),segment("music","B",.8,1.2,.8),segment("music","A",.1,.5,1.2)],"notes":""},{"music":2,"music_b":2,"narration":2})
        scenes=sample.scene_manifest(video.visual_scenes(t))
        self.assertEqual([s["sample_beat"] for s in scenes],["intro","hit","reveal","compare"])
        self.assertEqual([s["sample_revealed"] for s in scenes],[False,False,True,True])
        # A review that removes B must not reveal an absent segment.
        t.segments.pop(2)
        self.assertFalse(any(s["sample_revealed"] for s in sample.scene_manifest(video.visual_scenes(t))))
    def test_creation_maps_A_B_and_requires_GPT(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            with patch.object(video_routes,"PROJECTS",root/"videos"),patch.object(backend,"DATA",root),patch.object(video_routes,"status",return_value={"configured":True,"whisper":True}),patch.object(video_routes.executor,"submit") as queue:
                with TestClient(backend.app,base_url="http://127.0.0.1:8767",headers={"X-Studio-Client":"local"}) as client:
                    data={"title":"Faixa A","artist":"Artista A","video_type":"sample","sample_metadata":json.dumps(META),"script":SCRIPT,"script_format":"detailed","confirm_usage":"true","automatic":"true"}
                    files=[("music",("A.wav",wav_bytes(2),"audio/wav")),("extra_music",("B.wav",wav_bytes(2),"audio/wav")),("narration",("voice.wav",wav_bytes(2),"audio/wav"))]
                    r=client.post("/api/video/projects",data={**data,"automatic":"false"},files=files);self.assertEqual(r.status_code,400)
                    r=client.post("/api/video/projects",data=data,files=files);self.assertEqual(r.status_code,202,r.text)
                    p=r.json();self.assertEqual(p["video_type"],"sample");self.assertEqual(p["video_renderer"],"cinematic")
                    self.assertEqual([t["id"] for t in p["music_tracks"]],["A","B"])
                    self.assertEqual(p["cinematic_settings"]["blur"],8)
                    queue.assert_called_once()
    @unittest.skipUnless(os.getenv("STUDIO_TEST_HTML")=="1","Chromium required")
    def test_real_sample_render(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            for name,freq in [("music",330),("music_b",550),("narration",700)]:
                video.ffmpeg(["-f","lavfi","-i",f"sine=frequency={freq}:duration=2:sample_rate=48000","-ac","2","-c:a","pcm_s16le",name+".wav"],d)
            p={"title":"Faixa A","artist":"Artista A","video_type":"sample","sample_metadata":META,"video_renderer":"cinematic","cinematic_settings":{"dim":55,"blur":5},"music_volume":.025,"durations":{"music":2,"music_b":2,"narration":2},"music_tracks":[{"id":"A"},{"id":"B"}]}
            t={"segments":[segment("narration","A",0,.4,0),segment("music","A",.3,.7,.4),segment("music","B",.8,1.2,.8),segment("music","A",.1,.5,1.2)],"notes":""}
            self.assertAlmostEqual(video.render(d,p,t,lambda _:None),1.6)
            self.assertTrue((d/"video.mp4").is_file())


HIGH_SCRIPT="""PERFIL: ALTA RETENÇÃO
GANCHO VISUAL: Você reconhece este som?
M01 — SOMENTE MÚSICA A — 0–4 s (planejado)
N01 — NARRAÇÃO A — 4–8 s (planejado)
M02 — SOMENTE MÚSICA B — 8–12 s (planejado)
M03 — SOMENTE MÚSICA A — 12–16 s (planejado)
"""
class SampleRetentionTests(unittest.TestCase):
    def test_profile_validates_reveal_from_actual_segments(self):
        project={"video_type":"sample","script_format":"detailed","script":HIGH_SCRIPT}
        self.assertEqual(sample.retention_direction(project)["hook"],"Você reconhece este som?")
        self.assertTrue(cinematic.settings(project).retention)
        self.assertIsNone(sample.retention_direction(dict(project,script=SCRIPT)))
        durations={"music":30,"music_b":30,"narration":20}
        valid=[segment("music","A",1,5,0),segment("narration","A",0,4,4),segment("music","B",2,6,8),segment("music","A",1,5,12)]
        timeline,_=video.validate_timeline({"segments":valid,"notes":""},durations)
        sample.validate_retention_timeline(project,timeline)
        self.assertEqual(timeline.notes,"")
        scenes=sample.scene_manifest(video.visual_scenes(timeline),{0,2,3})
        self.assertEqual([x["sample_revealed"] for x in scenes],[False,False,True,True])
        timeline.segments[1].music_track="B"
        with self.assertRaisesRegex(ValueError,"antecipar"):sample.validate_retention_timeline(project,timeline)
        sample.validate_retention_timeline(project,timeline,False)

    def test_narration_music_tail_does_not_trigger_b_reveal(self):
        scenes=[{"type":"music","music_track":"A","segment_index":0},{"type":"music","music_track":"B","segment_index":1},{"type":"music","music_track":"B","segment_index":2}]
        result=sample.scene_manifest(scenes,{0,2})
        self.assertEqual([s["sample_revealed"] for s in result],[False,False,True])
        self.assertFalse(result[1]["sample_exclusive"])

    @unittest.skipUnless(os.getenv("STUDIO_TEST_HTML")=="1","Chromium required")
    def test_high_retention_browser_reveal_and_backward_seek(self):
        from playwright.sync_api import sync_playwright
        from studio import quiz_motion
        model={"title":"Faixa A","artist":"Artista A","fps":30,"duration":16,"frames":480,
               "settings":cinematic.CinematicSettings().model_dump(),
               "caption":cinematic.CaptionSettings().model_dump(),
               "sample":META,"sample_hook":"Você reconhece este som?","cues":[],"levels":[.5]*480,
               "scenes":sample.scene_manifest([
                   {"type":"music","music_track":"A","segment_index":0,"start":0,"end":4},
                   {"type":"narration","music_track":"A","segment_index":1,"start":4,"end":8},
                   {"type":"music","music_track":"B","segment_index":2,"start":8,"end":12},
                   {"type":"music","music_track":"A","segment_index":3,"start":12,"end":16}],{0,2,3})}
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True,args=["--allow-file-access-from-files"],**quiz_motion.browser_options())
            try:
                page=browser.new_page(viewport={"width":1080,"height":1920},device_scale_factor=1)
                page.goto((cinematic.ROOT/"cinematic-render.html").as_uri())
                page.evaluate("async m => { window.cinema=await StudioCinema.mount(document.getElementById('stage'),m); }",model)
                self.assertEqual(page.locator(".sample-kicker").inner_text(),model["sample_hook"])
                self.assertEqual(page.locator(".sample-b .sample-song").inner_text(),"Qual é a origem?")
                self.assertEqual(page.locator(".sample-a.sample-playing").count(),1)
                page.evaluate("cinema.seek(240)")
                self.assertEqual(page.locator(".sample-b .sample-song").inner_text(),META["b"]["title"])
                self.assertEqual(page.locator(".sample-b.sample-playing").count(),1)
                page.evaluate("cinema.seek(360)")
                self.assertEqual(page.locator(".sample-a.sample-playing").count(),1)
                page.evaluate("cinema.seek(0)")
                self.assertEqual(page.locator(".sample-b .sample-song").inner_text(),"Qual é a origem?")
            finally:
                browser.close()
