import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from studio import video


def music(a,b,output_start,captions=None):
    return dict(type="music",start=a,end=b,music_start=a,output_start=output_start,
                output_end=output_start+b-a,music_volume=None,captions=captions or [])


class BilingualTests(unittest.TestCase):
    def test_bilingual_ass_and_srt_share_a_single_cue(self):
        value={"segments":[music(10,13,0,[{"start":.2,"end":2.5,"text":"A new day begins","translation_pt":"Um novo dia começa"}])],"notes":""}
        t,total=video.validate_timeline(value,{"music":20,"narration":10},require_explicit=True)
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            video.captions(d,t,{"title":"Example","artist":"Artist"},total)
            ass=(d/"captions.ass").read_text()
            events=[line for line in ass.splitlines() if "Dialogue:" in line and ",Lyric," in line]
            self.assertEqual(len(events),1)
            self.assertIn(r"A new day begins\N{\fs42\b0\bord3}Um novo dia começa",events[0])
            self.assertIn("00:00:00,200 --> 00:00:02,500\nA new day begins\nUm novo dia começa",
                          (d/"legendas.srt").read_text())
        value["segments"][0]["type"]="narration"
        value["segments"][0]["start"]=0
        value["segments"][0]["end"]=3
        with self.assertRaisesRegex(ValueError,"tradução permitida"):
            video.validate_timeline(value,{"music":20,"narration":10})

    def test_empty_music_uses_only_timed_words_within_cut_warns_if_missing(self):
        value={"segments":[music(10,13,0),music(20,23,3),music(30,33,6,[{"start":0,"end":2,"text":"Already planned","translation_pt":"Já planejado"}])],"notes":""}
        t,_=video.validate_timeline(value,{"music":50,"narration":10})
        video.review_music_captions(t,{"music":[{"words":[[9.5,10.2,"Before"],[10.2,10.6,"A"],[10.6,11,"new"],[11,12,"day"],[12.9,13.3,"After"],[21,21,"Invalid"]]}]}, "en")
        self.assertEqual(t.segments[0].captions[0].text,"A new day")
        self.assertAlmostEqual(t.segments[0].captions[0].start,.2)
        self.assertAlmostEqual(t.segments[0].captions[0].end,2)
        self.assertIsNone(t.segments[0].captions[0].translation_pt)
        self.assertEqual(t.segments[1].captions,[])
        self.assertEqual(t.segments[2].captions[0].translation_pt,"Já planejado")
        self.assertIn("letra provisória",t.notes)
        self.assertIn("sem legenda",t.notes)
        self.assertIn("sem tradução",t.notes)

    def test_both_structured_output_schemas_request_translation(self):
        for slots in ([],[{"type":"music","start":0,"end":3}]):
            p={"model":"fake","script":"Roteiro","timing_mode":"fixed","planned_slots":slots,
               "script_format":"detailed","durations":{"music":10,"narration":3}}
            body={"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":json.dumps({"segments":[],"notes":""})}]}],"usage":{}}
            with patch.object(video.httpx,"post",return_value=httpx.Response(200,json=body)) as request:
                video.plan(p,{"music":[],"narration":[]},"fake")
                payload=request.call_args.kwargs["json"]
                cue=payload["text"]["format"]["schema"]["$defs"]["Cue"]
                self.assertIn("translation_pt",cue["required"])
                self.assertNotIn("default",cue["properties"]["translation_pt"])
                self.assertIn("LETRAS BILÍNGUES",payload["instructions"])
                self.assertIn("cap",json.dumps(payload["text"]["format"]["schema"]))
