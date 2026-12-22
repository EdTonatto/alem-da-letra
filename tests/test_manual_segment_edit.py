import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from studio import video, video_routes
from studio import app as backend

def seg(kind,a,b,out,track="A"):
    return dict(type=kind,start=a,end=b,output_start=out,output_end=out+b-a,music_start=0,music_track=track,captions=[])

class ManualSegmentEditTests(unittest.TestCase):
    def test_fixed_edit_retimes_and_remaps_images(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            pid=str(uuid.uuid4())
            old={"segments":[seg("narration",0,2,0),seg("music",3,6,2),seg("music",7,9,5,"B")],"notes":""}
            slots=[{"type":"narration","start":0,"end":2},{"type":"music","start":2,"end":5},{"type":"music","start":5,"end":7}]
            scenes=video.visual_scenes(old,True)
            images={s["key"]:"scene-"+str(i)*32+".jpg" for i,s in enumerate(scenes)}
            p={"id":pid,"title":"Teste","artist":"Artista","created_at":"2026-12-19","status":"ready","automatic":True,
               "timing_mode":"fixed","planned_slots":slots,"keep_narration_windows":True,"timeline":old,
               "script":"N01 | NARRAÇÃO | 0–2\nM01 | SOMENTE MÚSICA | 2–5\nM02 | SOMENTE MÚSICA B | 5–7",
               "music_tracks":[{"id":"A","name":"a"},{"id":"B","name":"b"}],"durations":{"music":10,"music_b":10,"narration":3},
               "scene_images":images,"duration":7,"music_volume":.025}
            with patch.object(backend,"DATA",d),patch.object(video_routes,"DATA",d),patch.object(video_routes,"PROJECTS",d/"videos"):
                folder=d/"videos"/pid;folder.mkdir(parents=True)
                video_routes.save(p)
                with TestClient(backend.app,base_url="http://127.0.0.1:8767",headers={"X-Studio-Client":"local"}) as client:
                    url="/api/video/projects/"+pid
                    new={"segments":[seg("narration",0,2,0),seg("music",7.5,9,2,"B")],"notes":""}
                    # Automatic fixed timing protection remains unless the visual edit is explicit.
                    self.assertEqual(client.post(url+"/timeline",json={"timeline":new}).status_code,400)
                    self.assertEqual(client.post(url+"/timeline",json={"timeline":new,"manual_origins":[0,1]}).status_code,400)
                    r=client.post(url+"/timeline",json={"timeline":new,"manual_origins":[0,2]})
                    self.assertEqual(r.status_code,200,r.text)
                    value=client.get(url).json()
                    self.assertEqual(value["duration"],3.5)
                    self.assertTrue(value["manual_timing_override"])
                    self.assertEqual(value["timing_mode"],"adaptive")
                    self.assertFalse(value["caption_schedule_update_available"])
                    self.assertEqual(value["planned_slots"],slots)
                    new_scenes=video.visual_scenes(value["timeline"],True)
                    self.assertEqual(value["scene_images"],{new_scenes[0]["key"]:images[scenes[0]["key"]],
                                                             new_scenes[1]["key"]:images[scenes[2]["key"]]})
                    self.assertEqual(client.post(url+"/timeline",json={"timeline":value["timeline"]}).status_code,200)


    def test_source_shift_preserves_fixed_output_and_persists_override(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            pid=str(uuid.uuid4())
            old={"segments":[seg("narration",0,2,0),seg("music",3,6,2,"B")],"notes":""}
            old["segments"][1]["music_start"]=3
            old["segments"][1]["captions"]=[{"start":0,"end":3,"text":"Original","translation_pt":"Tradução"}]
            slots=[{"type":"narration","start":0,"end":2},
                   {"type":"music","start":2,"end":5,"music_track":"B","source_start":3,"source_end":6}]
            images={s["key"]:"scene-"+str(i)*32+".jpg" for i,s in enumerate(video.visual_scenes(old,True))}
            p={"id":pid,"title":"Teste","artist":"Artista","created_at":"2026-12-19","status":"ready","automatic":True,
               "timing_mode":"fixed","planned_slots":slots,"keep_narration_windows":True,"timeline":old,
               "script":"N01 | NARRAÇÃO | 0–2\nM01 | SOMENTE MÚSICA B | 2–5",
               "music_tracks":[{"id":"A","name":"a"},{"id":"B","name":"b"}],"durations":{"music":10,"music_b":10,"narration":3},
               "scene_images":images,"duration":5,"music_volume":.025}
            import copy
            with patch.object(backend,"DATA",d),patch.object(video_routes,"DATA",d),patch.object(video_routes,"PROJECTS",d/"videos"):
                (d/"videos"/pid).mkdir(parents=True)
                video_routes.save(p)
                with TestClient(backend.app,base_url="http://127.0.0.1:8767",headers={"X-Studio-Client":"local"}) as client:
                    url="/api/video/projects/"+pid
                    new=copy.deepcopy(old)
                    new["segments"][0].update(start=.1,end=2.1)
                    new["segments"][1].update(start=3.15,end=6.15,music_start=3.15)
                    self.assertEqual(client.post(url+"/timeline",json={"timeline":new}).status_code,400)
                    bad=copy.deepcopy(new)
                    bad["segments"][1].update(start=9,end=12,music_start=9)
                    self.assertEqual(client.post(url+"/timeline",json={"timeline":bad,"source_shift":True}).status_code,400)
                    bad=copy.deepcopy(new)
                    bad["segments"][1].update(start=3.15,end=5.15,output_end=4)
                    self.assertEqual(client.post(url+"/timeline",json={"timeline":bad,"source_shift":True}).status_code,400)
                    r=client.post(url+"/timeline",json={"timeline":new,"source_shift":True})
                    self.assertEqual(r.status_code,200,r.text)
                    value=client.get(url).json()
                    self.assertEqual(value["duration"],5)
                    self.assertEqual(value["timing_mode"],"fixed")
                    self.assertEqual(value["planned_slots"],slots)
                    self.assertEqual(value["manual_source_slots"],[2])
                    self.assertEqual(value["scene_images"],images)
                    self.assertEqual(value["timeline"]["segments"][0]["start"],.1)
                    self.assertEqual(value["timeline"]["segments"][1]["start"],3.15)
                    self.assertEqual(value["timeline"]["segments"][1]["captions"][0]["translation_pt"],"Tradução")
                    # Re-saving without the flag and rendering use the accepted origin.
                    self.assertEqual(client.post(url+"/timeline",json={"timeline":value["timeline"]}).status_code,200)
                    with patch.object(video_routes.executor,"submit"):
                        r=client.post(url+"/render",json={"timeline":value["timeline"]})
                        self.assertEqual(r.status_code,202,r.text)
