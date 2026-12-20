import io
import json
import math
import shutil
import struct
import subprocess
import tempfile
import time
import unittest
import wave
import zipfile
import zlib
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from studio import app, quiz, video_routes, kanban_routes

def png():
    def chunk(kind,data):
        return struct.pack(">I",len(data))+kind+data+struct.pack(">I",zlib.crc32(kind+data)&0xffffffff)
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",1080,1920,8,2,0,0,0))+chunk(b"IDAT",zlib.compress((b"\0"+b"\x22\x33\x44"*1080)*1920))+chunk(b"IEND",b"")

def wav(seconds=3):
    buf=io.BytesIO()
    with wave.open(buf,"wb") as w:
        w.setparams((1,2,48000,0,"NONE","not compressed"))
        w.writeframes(b"".join(struct.pack("<h",round(1200*math.sin(i/20))) for i in range(round(48000*seconds))))
    return buf.getvalue()

def kit():
    events=[]
    def ev(kind,a,b,**kw):events.append(dict(type=kind,start=a,end=b,**kw))
    ev("image",0,1,file="imagens/00_Abertura.png")
    ev("narration",0,1,text="Vamos jogar!",segment="INTRO")
    ev("image",1,3,file="imagens/Q01_Pergunta.png",question="Q01")
    ev("narration",1,2,text="Qual é?",segment="Q01_PERGUNTA")
    ev("music",2,3,question="Q01",title="Faixa",artist="Artista",file=None,source_start=None,source_end=None,source_status="A CONFIRMAR",section="Refrão")
    for n in (3,2,1):
        a=6-n
        ev("image",a,a+1,file=f"imagens/Q01_Timer_{n}.png",question="Q01",timer=n)
        ev("sfx",a,a+.08,file="sfx/tick.wav",question="Q01")
    ev("image",6,7,file="imagens/Q01_Resposta.png",question="Q01",correct_index=1)
    ev("sfx",6,6.43,file="sfx/acerto.wav",question="Q01")
    ev("narration",6.25,7,text="B!",segment="Q01_RESPOSTA")
    ev("image",7,8,file="imagens/99_Encerramento.png")
    ev("narration",7,8,text="Siga e compartilhe!",segment="OUTRO")
    timeline=dict(title="Quiz teste",resolution=[1080,1920],duration=8,questions=[dict(id="Q01",question="Qual é?",options=["A","B","C"],correct_index=1,question_start=1,music_start=2,timer_start=3,reveal_start=6,end=7)],events=events)
    buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,"w") as z:
        z.writestr("Quiz_Timeline.json",json.dumps(timeline))
        for name in {e["file"] for e in events if e["type"]=="image"}:z.writestr(name,png())
        z.writestr("sfx/tick.wav",wav(.08));z.writestr("sfx/acerto.wav",wav(.43))
    return buffer.getvalue(), timeline

class QuizTests(unittest.TestCase):
    def test_skill_format_and_fixed_countdown(self):
        _,t=kit()
        phases=quiz.parse(t)
        self.assertEqual([p["kind"] for p in phases],["voice","voice","music","timer","timer","timer","answer","voice"])
        t["questions"][0]["reveal_start"]=5.9
        with self.assertRaises(ValueError):quiz.parse(t)

    def test_voice_alignment_skips_uncertain_phrases(self):
        phases=[{"id":"INTRO","kind":"voice","text":"Vamos jogar"},
                {"id":"Q01_PERGUNTA","kind":"voice","text":"Qual é a música"},
                {"id":"Q01_RESPOSTA","kind":"answer","text":"Resposta desconhecida"},
                {"id":"OUTRO","kind":"voice","text":"Siga e compartilhe"}]
        words=[[.1,.3,"Vamos"],[.4,.6,"jogar"],[1,1.2,"Qual"],[1.2,1.3,"é"],[1.3,1.4,"a"],[1.4,1.8,"música"],[2,2.2,"outra"],[3,3.3,"Siga"],[3.4,3.5,"e"],[3.5,4,"compartilhe"]]
        suggest=quiz.suggest_voice_cuts(phases,[{"words":words}],5)
        self.assertEqual(set(suggest),{"INTRO","Q01_PERGUNTA","OUTRO"})
        self.assertLess(suggest["INTRO"]["start"]+suggest["INTRO"]["length"],suggest["Q01_PERGUNTA"]["start"])

    def test_import_audio_render_and_publication(self):
        data,_=kit()
        with tempfile.TemporaryDirectory() as tmp, patch.object(video_routes,"PROJECTS",Path(tmp)/"videos"),patch.object(kanban_routes,"DATA",Path(tmp)),TestClient(app.app,base_url="http://127.0.0.1:8767",headers={"X-Studio-Client":"local"}) as c:
            response=c.post("/api/quiz/projects",files={"kit":("kit.zip",data,"application/zip")})
            self.assertEqual(response.status_code,201,response.text)
            p=response.json();url="/api/quiz/projects/"+p["id"]
            self.assertEqual(c.get("/api/video/projects").json(),[])
            self.assertEqual(len(c.get("/api/quiz/projects").json()),1)
            self.assertEqual(c.get(url+"/files/Q01_Pergunta.png").status_code,200)
            self.assertEqual(c.post(url+"/render",json={}).status_code,400)
            r=c.post(url+"/audio",files={"audio":("voice.wav",wav(),"audio/wav")})
            self.assertEqual(r.status_code,200,r.text)
            asset=r.json()["quiz_assets"][0]["id"]
            cuts={row["id"]:dict(asset=asset,start=.2,length=.5) for row in p["quiz_phases"] if row["kind"]!="timer"}
            cuts["Q01_MUSICA"]["length"]=1.1
            cuts["Q01_RESPOSTA"]["length"]=.7
            result=c.put(url,json={"cuts":cuts})
            self.assertEqual(result.status_code,200,result.text)
            schedule=result.json()["quiz_schedule"]
            timers=[r for r in schedule if r["kind"]=="timer"]
            self.assertEqual([r["frames"] for r in timers],[30,30,30])
            self.assertEqual(schedule[6]["start"],timers[-1]["end"])
            self.assertEqual(c.post(url+"/render",json={"cuts":cuts}).status_code,202)
            for _ in range(240):
                output=c.get(url).json()
                if output["status"]!="rendering":break
                time.sleep(.25)
            self.assertEqual(output["status"],"done",output.get("message"))
            path=video_routes.folder(p["id"])/"video.mp4"
            if shutil.which("ffprobe"):
                meta=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",str(path)]))
                stream=next(s for s in meta["streams"] if s["codec_type"]=="video")
                self.assertEqual((stream["width"],stream["height"]),(1080,1920))
                self.assertEqual(int(stream["nb_frames"]),sum(r["frames"] for r in schedule))
                self.assertAlmostEqual(float(stream["duration"]),output["duration"],places=2)
            self.assertEqual(c.post("/api/video/projects/"+p["id"]+"/publication").status_code,200)
            self.assertEqual(c.get("/api/video/ready").json()[0]["id"],p["id"])
