import json
import os
import wave
import struct
import math
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from studio import ranking_routes as r
from studio.ranking_format import normalize

def plan():
    return {"format":"alem-da-letra-ranking","version":1,"title":"Top 3","subtitle":"POP","tracks":[{"rank":3-i,"track_id":f"M{i+1:02d}","title":f"Faixa {i}","artist":"Artista","year":2008,"duration":5.6,"anchor":"Refrão","source_start":None,"clip_start":None} for i in range(3)]}

class RankingTests(unittest.TestCase):
    def test_contract_and_zip(self):
        p=normalize(plan());self.assertEqual(p["tracks"][0]["rank"],3);self.assertIsNone(p["tracks"][0]["source_start"])
        self.assertAlmostEqual(r.total(p), (round(1.2*24)+3*round(5.6*24)+round(2*24))/24)
        with tempfile.TemporaryDirectory() as temp:
            z=Path(temp)/"kit.zip"
            with zipfile.ZipFile(z,"w") as f:f.writestr("Ranking_Projeto.json",json.dumps(plan()))
            self.assertEqual(r.read_kit(z),p)
    def test_validation(self):
        p=plan();p["tracks"][1]["track_id"]="M01"
        with self.assertRaises(ValueError):normalize(p)
        p=plan();p["tracks"][0]["source_start"]=float("nan")
        with self.assertRaises(ValueError):normalize(p)
    def test_edit_preserves_metadata(self):
        p={"ranking":normalize(plan()),"revision":1}
        edit=r.Edit(revision=1,tracks=[r.Cut(track_id=f"M{i+1:02d}",duration=6,source_start=3.5,clip_start=7) for i in range(3)])
        r.apply(p,edit);self.assertEqual(p["ranking"]["tracks"][0]["source_start"],3.5);self.assertEqual(p["ranking"]["tracks"][0]["title"],"Faixa 0")
    def test_real_spectrum(self):
        import math
        a=[int(20000*math.sin(i*2*math.pi*440/16000)) for i in range(512)]
        bands=r.spectrum(a,0)
        self.assertEqual(len(bands),50);self.assertGreater(max(bands),.1)
        self.assertLess(max(r.spectrum([0]*512,0)),.001)

    @unittest.skipUnless(os.getenv("STUDIO_TEST_HTML")=="1","Chromium smoke test opt-in")
    def test_render_real_clip_and_audio(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(r.vr,"PROJECTS",Path(temp)):
            d=Path(temp)/"test";d.mkdir()
            p=plan();p["tracks"]=p["tracks"][:1];p["tracks"][0].update(rank=1,duration=3,source_start=0,clip_start=0)
            p.update(intro_seconds=0,outro_seconds=0)
            with wave.open(str(r.media_path(d,"M01","audio")),"wb") as w:
                w.setparams((2,2,48000,0,"NONE","not compressed"))
                w.writeframes(b"".join(struct.pack("<hh",v,v) for i in range(144000) for v in [int(5000*math.sin(i*2*math.pi*440/48000))]))
            r.video.ffmpeg(["-f","lavfi","-i","testsrc2=size=320x180:rate=24","-t","3.1","-c:v","libx264","-pix_fmt","yuv420p",str(r.media_path(d,"M01","clip"))],d)
            self.assertEqual(r.render_movie({"id":"test","ranking":normalize(p)},lambda _:None),3)
            self.assertGreater((d/"video.mp4").stat().st_size,10000)
            r.video.ffmpeg(["-i","video.mp4","-map","0:v:0","-map","0:a:0","-f","null","-"],d)

if __name__=="__main__":unittest.main()
