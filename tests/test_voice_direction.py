import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch
from studio.voice_direction import validate_direction
from studio.heygen import HeyGen, HeyGenError
from studio import ai_routes

def row(text, **overrides):
    return dict(text=text,emotion="curiosidade",speed=1.08,expressiveness=.85,pitch_shift=0,pitch_variance=1.3,pause_after_ms=100,tag=None,**overrides) if not overrides else {**row(text),**overrides}

def fake_download(url,target):
    with wave.open(str(target),"wb") as f:
        f.setparams((1,2,44100,0,"NONE","not compressed"))
        f.writeframes(b"\0\0"*4410)

class Fake(HeyGen):
    def __init__(self):
        super().__init__("mock")
        self.payloads=[]
    def request(self,method,path,**kwargs):
        self.payloads.append(kwargs["json"])
        return {"data":{"audio_url":"https://files.heygen.ai/test.wav"}},f"request-{len(self.payloads)}"

class DirectionTests(unittest.TestCase):
    def test_validates_exact_text_and_ranges(self):
        rows=[row("Olá!"),row("Tudo bem?")]
        self.assertEqual(validate_direction(rows,"Olá!\n\nTudo bem?"),rows)
        self.assertEqual(validate_direction(None,"legado"),[])
        for bad in ([row("Mudou!")], [row("Olá!",speed=8),row("Tudo bem?")], []):
            with self.assertRaises(ValueError):validate_direction(bad,"Olá! Tudo bem?")
    def test_legacy_and_directed_import(self):
        plan=dict(title="Teste",description="",script="Roteiro",narration="Olá! Tudo bem?",tracks=[dict(title="Música",artist="Artista",year=2020,youtube_url=None)])
        self.assertNotIn("voice_direction",ai_routes.normalize(plan,"meaning",set()))
        rows=[row("Olá!"),row("Tudo bem?")]
        self.assertEqual(ai_routes.normalize({**plan,"voice_direction":rows},"meaning",set())["voice_direction"],rows)
    def test_directed_synthesis(self):
        with tempfile.TemporaryDirectory() as temp,patch("studio.heygen.download_audio",side_effect=fake_download):
            provider=Fake()
            job=dict(voice_id="v",model="heygen-voice-1",language="pt",mode="instant",voice_direction=[row("Olá!"),row("Tudo bem?",tag="excited")])
            result=provider.synthesize_directed(job,Path(temp),lambda *args,**kw:None)
            self.assertEqual(len(provider.payloads),2)
            self.assertEqual(provider.payloads[0]["expressiveness_boost"],.85)
            self.assertEqual(provider.payloads[1]["text"],"[excited] Tudo bem?")
            self.assertNotIn("expressiveness_boost",provider.payloads[1])
            self.assertEqual(provider.payloads[1]["previous_request_ids"],["request-1"])
            self.assertAlmostEqual(result["duration"],.3,places=2)
            self.assertAlmostEqual(result["phrase_timings"][1]["start"],.2)
            self.assertTrue((Path(temp)/"audio.mp3").is_file())
    def test_regenerate_preserves_other_takes(self):
        with tempfile.TemporaryDirectory() as temp,patch("studio.heygen.download_audio",side_effect=fake_download):
            root=Path(temp);provider=Fake()
            job=dict(voice_id="v",model="heygen-voice-1",language="pt",mode="instant",voice_direction=[row("Olá!"),row("Tudo bem?")])
            provider.synthesize_directed(job,root/"old",lambda *args,**kw:None)
            provider.payloads.clear()
            provider.synthesize_directed({**job,"reuse_job_id":"old","regenerate_index":1},root/"new",lambda *args,**kw:None)
            self.assertEqual(len(provider.payloads),1)
            self.assertEqual((root/"old"/"phrase-001.wav").read_bytes(),(root/"new"/"phrase-001.wav").read_bytes())
    def test_professional_omits_instant_controls(self):
        with tempfile.TemporaryDirectory() as temp,patch("studio.heygen.download_audio",side_effect=fake_download):
            provider=Fake()
            job=dict(voice_id="v",model="heygen-voice-1",language="pt",mode="professional",voice_direction=[row("Olá!",tag="sad")])
            provider.synthesize_directed(job,Path(temp),lambda *args,**kw:None)
            self.assertEqual(provider.payloads[0]["text"],"Olá!")
            self.assertNotIn("expressiveness_boost",provider.payloads[0])
