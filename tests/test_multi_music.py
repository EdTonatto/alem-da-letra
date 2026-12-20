import array
import json
import tempfile
import time
import unittest
import wave
from pathlib import Path
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient
from studio import video, video_routes
from studio import app as backend
from test_video import wav_bytes

def music(track, a, b, offset):
    return dict(type="music",start=a,end=b,output_start=offset,output_end=offset+b-a,
                music_start=a,music_track=track,music_volume=None,captions=[])

def pcm(path, value, seconds=3):
    with wave.open(str(path),"wb") as f:
        f.setnchannels(2);f.setsampwidth(2);f.setframerate(video.SAMPLE_RATE)
        f.writeframes(array.array("h",[value,value]*video.SAMPLE_RATE*seconds).tobytes())

def sample(path,t):
    with wave.open(str(path),"rb") as f:
        f.setpos(round(t*video.SAMPLE_RATE))
        return array.array("h",f.readframes(1))[0]

class MultiMusicTests(unittest.TestCase):
    def test_source_durations_and_required_track(self):
        slots=video.parse_script_slots("M01 | SOMENTE MÚSICA A | 0–1\nM02 | SOMENTE MÚSICA B | 1–2")
        self.assertEqual([x["music_track"] for x in slots],["A","B"])
        durations={"music":3,"music_b":2,"narration":3}
        plan={"segments":[music("A",0,1,0),music("B",1,2,1)],"notes":""}
        video.validate_timeline(plan,durations,slots=slots)
        with self.assertRaisesRegex(ValueError,"não foi enviada"):
            video.validate_timeline(plan,{"music":3,"narration":3})
        with self.assertRaisesRegex(ValueError,"exige a música B"):
            video.validate_timeline({"segments":[music("A",0,1,0),music("A",1,2,1)],"notes":""},durations,slots=slots)
        with self.assertRaisesRegex(ValueError,"fora do áudio"):
            video.validate_timeline({"segments":[music("B",1,2.5,0)],"notes":""},durations)

    def test_explicit_narration_bed_source_and_volume(self):
        script = """[TIMELINE FINAL]
N01 | NARRAÇÃO B | 0–2 | origem=0–1.5 | volume=2,5%
M01 | SOMENTE MÚSICA C | 2–3 | origem=1–2 | volume=95%
[/TIMELINE FINAL]"""
        slots, strict = video.script_schedule(script,"detailed")
        self.assertTrue(strict)
        self.assertEqual(slots[0]["music_track"],"B")
        self.assertEqual(slots[0]["source_end"],1.5)
        self.assertEqual(slots[0]["music_volume"],.025)
        voice = dict(type="narration",start=0,end=1.5,output_start=0,output_end=2,
                     music_start=2,music_track="B",music_volume=.025,captions=[])
        song=music("C",1,2,2);song["music_volume"]=.95
        durations={"music":4,"music_b":4,"music_c":4,"narration":4}
        video.validate_requested_sources(slots,durations)
        with self.assertRaisesRegex(ValueError,"fora do arquivo music_c"):
            video.validate_requested_sources(slots,dict(durations,music_c=1.5))
        def validate(a,b):
            return video.validate_timeline({"segments":[a,b],"notes":""},durations,slots,
                                           keep_narration_windows=True)
        validate(voice,song)
        with self.assertRaisesRegex(ValueError,"exige a música B"):
            validate(dict(voice,music_track="A"),song)
        with self.assertRaisesRegex(ValueError,"corte de origem obrigatório"):
            validate(voice,dict(song,start=2,end=3,music_start=2))
        with self.assertRaisesRegex(ValueError,"volume obrigatório"):
            validate(voice,dict(song,music_volume=.5))
        with self.assertRaisesRegex(ValueError,"duração do corte musical"):
            video.parse_script_slots("M01 | MÚSICA A | 0–2 | origem=10–11")
        with self.assertRaisesRegex(ValueError,"campo desconhecido"):
            video.parse_script_slots("M01 | MÚSICA A | 0–2 | typo=1")

    def test_real_backing_track_uses_correct_source_per_cut(self):
        t,_=video.validate_timeline({"segments":[music("A",0,1,0),music("B",1,2,1),music("A",1,2,2)],"notes":""},
                                    {"music":3,"music_b":3,"narration":3})
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);pcm(d/"music.wav",1000);pcm(d/"music_b.wav",-2000)
            path=video.make_music_bed(d,t)
            self.assertEqual([sample(path,x) for x in (.5,1.5,2.5)],[1000,-2000,1000])
            self.assertIn("music_b.wav",video.audio_arguments(t.segments[1],.025))
            for mode in ("manual","continuous"):
                mixed=video.mix_audio(d,{"music_volume":.025,"music_fade_seconds":0,"music_bed_mode":mode},t,lambda _:None)
                self.assertGreater(sample(mixed,.5),500)
                self.assertLess(sample(mixed,1.5),-1000)
                self.assertGreater(sample(mixed,2.5),500)

    def test_fixed_plan_and_transcription_use_correct_b_track(self):
        slots=video.parse_script_slots("M01 | SOMENTE MÚSICA B | 0–2")
        raw={"windows":{"slot_001":{"music_track":"B","music_start":1,"music_volume":None,"captions":[]}},"notes":""}
        compiled=video.compile_fixed_plan(raw,slots)
        self.assertEqual(compiled["segments"][0]["music_track"],"B")
        t,_=video.validate_timeline(compiled,{"music":5,"music_b":5,"narration":3},slots)
        video.review_music_captions(t,{"music":[{"words":[[1.2,1.5,"WRONG"]]}],
                                       "music_b":[{"words":[[1.2,1.5,"Correct"]]}]})
        self.assertEqual(t.segments[0].captions[0].text,"Correct")
        p={"model":"fake","script":"M01 | SOMENTE MÚSICA B | 0–2","timing_mode":"fixed","planned_slots":slots,
           "durations":{"music":5,"music_b":5,"narration":3},"music_tracks":[{"id":"A","name":"first.wav"},{"id":"B","name":"second.wav"}]}
        body={"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":json.dumps(raw)}]}]}
        with patch.object(video.httpx,"post",return_value=httpx.Response(200,json=body)) as post:
            video.plan(p,{"music":[],"music_b":[],"narration":[]},"fake")
            payload=post.call_args.kwargs["json"]
            schema=payload["text"]["format"]["schema"]["$defs"]["MusicWindowPlan"]
            self.assertEqual(schema["properties"]["music_track"]["enum"],["A","B"])
            self.assertIn("music_track",schema["required"])
            self.assertEqual(json.loads(payload["input"])["music_tracks"][1]["key"],"music_b")

    def test_upload_two_music_files_and_preview(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            with patch.object(backend,"DATA",d),patch.object(video_routes,"DATA",d),patch.object(video_routes,"PROJECTS",d/"videos"):
                with TestClient(backend.app,base_url="http://127.0.0.1:8767",headers={"X-Studio-Client":"local"}) as client:
                    files=[("music",("first.wav",wav_bytes(2,300),"audio/wav")),
                           ("extra_music",("second.wav",wav_bytes(3,600),"audio/wav")),
                           ("narration",("voice.wav",wav_bytes(2,700),"audio/wav"))]
                    response=client.post("/api/video/projects",data={"title":"Comparison","artist":"Artists","automatic":"false"},files=files)
                    self.assertEqual(response.status_code,202,response.text)
                    pid=response.json()["id"];url="/api/video/projects/"+pid
                    for _ in range(150):
                        p=client.get(url).json()
                        if p["status"] not in video_routes.BUSY:break
                        time.sleep(.03)
                    self.assertEqual(p["status"],"ready",p)
                    self.assertAlmostEqual(p["durations"]["music_b"],3)
                    self.assertEqual(p["music_tracks"][1]["name"],"second.wav")
                    self.assertEqual(client.get(url+"/files/music_b.wav").status_code,200)
                    self.assertEqual(client.get(url+"/files/music_c.wav").status_code,404)
