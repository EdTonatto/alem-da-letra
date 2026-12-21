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
