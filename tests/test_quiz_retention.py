import copy
import json
import math
import tempfile
import unittest
import wave
from array import array
from pathlib import Path
from studio import quiz, quiz_motion

def high_timeline():
    ev=[]
    def event(kind,a,b,**kw):ev.append(dict(type=kind,start=a,end=b,**kw))
    def visual(a,b,state,**kw):event("image",a,b,file=None,render_mode="html",visual_state=state,**kw)
    visual(0,5,"question",question="Q01")
    event("music",0,5,question="Q01",title="Faixa fictícia",artist="Artista fictício",track_id="M01",section="refrão")
    for n in (3,2,1):
        a=5-n
        visual(a,a+1,"countdown",question="Q01",timer=n)
        event("sfx",a,a+.08,file="sfx/tick.wav",question="Q01")
    visual(5,8,"answer",question="Q01",correct_index=1)
    event("sfx",5,5.43,file="sfx/acerto.wav",question="Q01")
    event("narration",5.25,8,segment="Q01_RESPOSTA",text="Resposta certa.")
    visual(8,11,"outro")
    event("narration",8,11,segment="OUTRO",text="Siga e compartilhe!")
    return dict(title="Quiz",resolution=[1080,1920],visual_render_mode="html",retention_profile="high",duration=11,
        questions=[dict(id="Q01",question="Qual faixa?",options=["A","B","C"],correct_index=1,
                        question_start=0,music_start=0,timer_start=2,reveal_start=5,end=8)],events=ev)

def source(path,n,duration):
    data=array("h")
    for i in range(round(quiz.RATE*duration)):
        sample=round(n*math.sin(i*.04));data.extend((sample,sample))
    with wave.open(str(path),"wb") as w:
        w.setparams((2,2,quiz.RATE,0,"NONE","not compressed"));w.writeframes(data.tobytes())

class QuizRetentionTests(unittest.TestCase):
    def test_no_extra_timer_or_voice_and_edited_duration(self):
        t=high_timeline()
        phases=quiz.parse(t)
        self.assertEqual([p["kind"] for p in phases],["music","answer","voice"])
        self.assertEqual(phases[0]["timer_over_music"],3)
        p=dict(title=t["title"],quiz_questions=t["questions"],quiz_phases=phases,
               quiz_assets=[dict(id="m",duration=10),dict(id="v",duration=10)],quiz_edits={
                   "Q01_MUSICA":dict(asset="m",start=1,length=4),
                   "Q01_RESPOSTA":dict(asset="v",start=0,length=2.75),
                   "OUTRO":dict(asset="v",start=3,length=3)})
        rows,total=quiz.schedule(p,True)
        self.assertEqual(rows[0]["end"],4)
        self.assertEqual(rows[1]["start"],4)
        self.assertEqual(total,10)
        with tempfile.TemporaryDirectory() as tmp:
            model=quiz_motion.manifest(Path(tmp),p,rows,total,{},str)
            self.assertTrue(model["retention"])
            self.assertEqual(model["rows"][0]["timer_over_music"],3)
        p["quiz_edits"]["Q01_MUSICA"]["length"]=2.9
        with self.assertRaises(ValueError):quiz.schedule(p,True)

    def test_audio_remains_continuous_and_ticks_are_mixed(self):
        t=high_timeline()
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            path=d/"quiz.json";path.write_text(json.dumps(t),encoding="utf-8")
            title,phases,questions=quiz.read_timeline(path,d)
            source(d/"m.wav",2300,6)
            source(d/"v.wav",1800,7)
            p=dict(title=title,quiz_phases=phases,quiz_questions=questions,quiz_assets=[dict(id="m",duration=6),dict(id="v",duration=7)],
                   quiz_edits={"Q01_MUSICA":dict(asset="m",start=0,length=5),"Q01_RESPOSTA":dict(asset="v",start=0,length=2.75),"OUTRO":dict(asset="v",start=3,length=3)})
            rows,total=quiz.schedule(p,True)
            quiz.write_mix(d,dict(p,quiz_ticks=False),rows,d/"without.wav")
            quiz.write_mix(d,dict(p,quiz_ticks=True),rows,d/"with.wav")
            with wave.open(str(d/"without.wav"),"rb") as a,wave.open(str(d/"with.wav"),"rb") as b:
                self.assertEqual(a.getnframes(),round(total*quiz.RATE))
                self.assertEqual(b.getnframes(),a.getnframes())
                self.assertEqual(a.readframes(2*quiz.RATE),b.readframes(2*quiz.RATE))
                # Tick at time 2, then the identical music continues.
                self.assertNotEqual(a.readframes(round(.08*quiz.RATE)),b.readframes(round(.08*quiz.RATE)))
                self.assertEqual(a.readframes(round(.92*quiz.RATE)),b.readframes(round(.92*quiz.RATE)))
        bad=copy.deepcopy(t);bad["questions"][0]["timer_start"]=2.5
        with self.assertRaisesRegex(ValueError,"timer"):quiz.parse(bad)
