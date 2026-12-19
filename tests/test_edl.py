import json
import math
import shutil
import struct
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch
import time
from fastapi.testclient import TestClient
from studio import video_routes
from studio import app as studio_app

from studio import video
from test_video import wav_bytes

def segment(kind, a, b, start, end, music_start=0, captions=None, volume=None):
    return dict(type=kind, start=a, end=b, output_start=start, output_end=end,
                music_start=music_start, music_volume=volume, captions=captions or [])

class FixedEDLTests(unittest.TestCase):
    durations = {"music":10, "narration":4}

    def test_parse_user_cumulative_guide_does_not_infer_music_from_gaps(self):
        guide = "0 | 3 | Primeira frase\n3 | 19 | Fala\n25 | 47 | Fala\n54 | 74 | Fala\n81 | 105 | Fala"
        slots = video.parse_script_slots(guide)
        self.assertEqual([(s["type"],s["start"],s["end"]) for s in slots],[("narration",0,105)])
        tagged=video.parse_script_slots("0 | 1 | Olá\n1 | 2 | [MÚSICA] Trecho\n2 | 3 | [NARRAÇÃO] Retorno")
        self.assertEqual([s["type"] for s in tagged],["narration","music","narration"])
        self.assertEqual(video.parse_script_slots("| 00:00–00:19 | Narração |\n| 00:19–00:25 | Música |")[-1]["end"],25)

    def test_overlapping_script_fails_before_api(self):
        with self.assertRaisesRegex(ValueError,"sobrepõem"):
            video.parse_script_slots("0 | 3 | Fala\n2 | 5 | [MÚSICA] Letra")

    def test_fixed_output_duration_independent_of_source(self):
        slots=video.parse_script_slots("0 | 2 | Fala\n2 | 3 | [MÚSICA] Letra\n3 | 5 | Fala")
        value={"segments":[segment("narration",0,1.2,0,2),segment("music",6,7,2,3,6),segment("narration",1.2,3.1,3,5)],"notes":""}
        edl,duration=video.validate_timeline(value,self.durations,slots=slots,require_explicit=True)
        self.assertEqual(duration,5)
        self.assertEqual(edl.segments[1].start,6)
        self.assertEqual(edl.segments[1].output_start,2)
        self.assertEqual(edl.segments[2].output_start,3)
        self.assertIn("música completa",edl.notes)
        self.assertNotIn("atempo",str(video.audio_arguments(edl.segments[0],.025)))

    def test_blocks_voice_in_reserved_music_slot(self):
        slots=video.parse_script_slots("0 | 1 | Fala\n1 | 2 | [MÚSICA] Letra")
        wrong={"segments":[segment("narration",0,1,0,1),segment("narration",1,2,1,2)],"notes":""}
        with self.assertRaisesRegex(ValueError,"não pode haver narração"):
            video.validate_timeline(wrong,self.durations,slots=slots)

    def test_reject_moving_output_boundary(self):
        slots=video.parse_script_slots("0 | 1 | Fala\n1 | 2 | [MÚSICA] Letra")
        wrong={"segments":[segment("narration",0,.8,0,1.2),segment("music",0,.8,1.2,2)],"notes":""}
        with self.assertRaisesRegex(ValueError,"respeitar o intervalo"):
            video.validate_timeline(wrong,self.durations,slots=slots)
        
    def test_voice_speed_is_explicit_and_capped(self):
        value={"segments":[segment("narration",0,1.2,0,1)],"notes":""}
        with self.assertRaisesRegex(ValueError,"fala dura"):
            video.validate_timeline(value,self.durations)
        edl,_=video.validate_timeline(value,self.durations,allow_voice_speed=True)
        self.assertAlmostEqual(video.voice_rate(edl.segments[0]),1.2)
        self.assertIn("atempo=1.200000000",str(video.audio_arguments(edl.segments[0],.025)))
        value["segments"][0]["end"]=2
        with self.assertRaises(ValueError):
            video.validate_timeline(value,self.durations,allow_voice_speed=True)

    def test_music_volume_and_no_planned_caption_outside_voice(self):
        value={"segments":[segment("narration",0,.7,0,1,volume=.04,captions=[{"start":.8,"end":.9,"text":"Fala"}])],"notes":""}
        with self.assertRaisesRegex(ValueError,"legenda fora"):
            video.validate_timeline(value,self.durations)
        value["segments"][0]["captions"]=[]
        edl,_=video.validate_timeline(value,self.durations)
        self.assertIn("0.040000",str(video.audio_arguments(edl.segments[0],.025)))

    @unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg required")
    def test_real_audio_placement(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            (d/"music.upload").write_bytes(wav_bytes(4,400))
            (d/"narration.upload").write_bytes(wav_bytes(3,700))
            durations={name:video.normalize(name+".upload",name+".wav",d) for name in ("music","narration")}
            value={"segments":[segment("narration",0,.6,0,1),segment("music",1.1,1.9,1,1.8,1.1),segment("narration",.6,1.6,1.8,2.8)],"notes":""}
            edl,_=video.validate_timeline(value,durations)
            mixed=video.mix_audio(d,{"music_volume":0},edl,lambda _:None)
            with wave.open(str(mixed),"rb") as f:
                self.assertEqual(f.getnframes(),round(2.8*48000))
                samples=struct.unpack("<"+"h"*(f.getnframes()*2),f.readframes(f.getnframes()))[::2]
            def strength(start,end,freq):
                part=samples[round(start*48000):round(end*48000)]
                re=sum(x*math.cos(2*math.pi*freq*i/48000) for i,x in enumerate(part))
                im=sum(x*math.sin(2*math.pi*freq*i/48000) for i,x in enumerate(part))
                return math.hypot(re,im)/len(part)
            # Voice is audible only in its specific output windows; tail/background remains music.
            for begin,end in ((.1,.45),(1.95,2.55)):
                self.assertGreater(strength(begin,end,700),strength(begin,end,400)*8)
            for begin,end in ((.75,.95),(1.15,1.65)):
                self.assertGreater(strength(begin,end,400),strength(begin,end,700)*8)


    @unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg required")
    def test_automatic_project_preserves_and_enforces_script_slots(self):
        guide="0 | 1 | Fala\n1 | 2 | [MÚSICA] Letra\n2 | 3 | Fala"
        value={"segments":[segment("narration",0,.7,0,1),segment("music",1,2,1,2,1),segment("narration",.7,1.5,2,3)],"notes":""}
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            conf={"configured":True,"whisper":True}
            with patch.object(studio_app,"DATA",d),patch.object(video_routes,"DATA",d),patch.object(video_routes,"PROJECTS",d/"videos"),patch.object(video_routes,"status",return_value=conf),patch.object(video,"analyze",return_value={"narration":[],"music":[]}),patch.object(video,"plan",return_value=(value,{"input_tokens":100})) as planner:
                with TestClient(studio_app.app,base_url="http://127.0.0.1:8767",headers={"X-Studio-Client":"local"}) as client:
                    r=client.post("/api/video/projects",data={"title":"Teste","artist":"Artista","automatic":"true","confirm_usage":"true","timing_mode":"adaptive","script":guide},files={"music":("song.wav",wav_bytes(4,400),"audio/wav"),"narration":("voice.wav",wav_bytes(3,700),"audio/wav")})
                    self.assertEqual(r.status_code,202,r.text)
                    path="/api/video/projects/"+r.json()["id"]
                    for _ in range(150):
                        p=client.get(path).json()
                        if p["status"] not in {"queued","analyzing","rendering"}:break
                        time.sleep(.05)
                    self.assertEqual(p["status"],"ready",p)
                    self.assertEqual(p["duration"],3)
                    self.assertEqual(p["planned_slots"],video.parse_script_slots(guide))
                    self.assertEqual(p["timing_mode"],"fixed")
                    self.assertFalse(p["pending_assembly"])
                    self.assertEqual(planner.call_count,1)
                    wrong=json.loads(json.dumps(p["timeline"]))
                    wrong["segments"][1]["type"]="narration"
                    result=client.post(path+"/render",json={"timeline":wrong,"music_volume":.025})
                    self.assertEqual(result.status_code,400,result.text)
                    self.assertIn("não pode haver narração",result.json()["detail"])
