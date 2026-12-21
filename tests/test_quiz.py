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
from unittest.mock import patch, Mock
from fastapi.testclient import TestClient
from studio import app, quiz, quiz_captions, quiz_routes, video, video_routes, kanban_routes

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

def html_kit():
    _, timeline = kit()
    timeline["visual_render_mode"] = "html"
    for event in timeline["events"]:
        if event["type"] != "image":
            continue
        name = event["file"]
        state = ("intro" if "Abertura" in name else "outro" if "Encerramento" in name else
                 "countdown" if "Timer" in name else "answer" if "Resposta" in name else "question")
        event.update(file=None, render_mode="html", visual_state=state)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("Quiz_Timeline.json", json.dumps(timeline))
        z.writestr("Quiz_Roteiro_Detalhado.txt", "Roteiro HTML sem cards")
        z.writestr("sfx/tick.wav", wav(.08))
        z.writestr("sfx/acerto.wav", wav(.43))
    return buffer.getvalue(), timeline

class QuizTests(unittest.TestCase):
    def test_skill_format_and_fixed_countdown(self):
        _,t=kit()
        phases=quiz.parse(t)
        self.assertEqual([p["kind"] for p in phases],["voice","voice","music","timer","timer","timer","answer","voice"])
        t["questions"][0]["reveal_start"]=5.9
        with self.assertRaises(ValueError):quiz.parse(t)

    def test_current_html_kit_without_images(self):
        data,timeline=html_kit()
        phases=quiz.parse(timeline)
        self.assertEqual([p["kind"] for p in phases],["voice","voice","music","timer","timer","timer","answer","voice"])
        self.assertEqual(phases[2]["track_id"],"M01")
        with tempfile.TemporaryDirectory() as tmp, patch.object(video_routes,"PROJECTS",Path(tmp)/"videos"), TestClient(app.app,base_url="http://127.0.0.1:8767",headers={"X-Studio-Client":"local"}) as c:
            for filename, payload, mime in [("kit.zip",data,"application/zip"),("Quiz_Timeline.json",json.dumps(timeline).encode(),"application/json")]:
                result=c.post("/api/quiz/projects",files={"kit":(filename,payload,mime)})
                self.assertEqual(result.status_code,201,result.text)
                p=result.json()
                self.assertFalse(p["quiz_has_cards"])
                self.assertEqual(p["quiz_visual"]["renderer"],"motion")
                self.assertEqual(len(p["quiz_schedule"]),8)
                self.assertEqual(p["duration"],8)
                p["quiz_assets"]=[{"id":"music","duration":20}]
                p["quiz_edits"]={"Q01_MUSICA":{"asset":"music","start":4,"length":3.5}}
                rows,total=quiz.schedule(p)
                self.assertEqual(total,10.5)
                self.assertEqual(rows[2]["cut_start"],4)
                self.assertEqual(rows[2]["end"],5.5)
                self.assertEqual([r["frames"] for r in rows if r["kind"]=="timer"],[30,30,30])
                self.assertEqual(rows[6]["start"],8.5)
                self.assertTrue(all(a["end"]==b["start"] for a,b in zip(rows,rows[1:])))
        next(e for e in timeline["events"] if e.get("visual_state")=="answer")["visual_state"]="question"
        with self.assertRaises(ValueError):quiz.parse(timeline)

    def test_json_without_static_cards(self):
        _,timeline=kit()
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);p=d/"timeline.json";p.write_text(json.dumps(timeline))
            title,phases,questions=quiz.read_timeline(p,d)
            self.assertEqual(title,timeline["title"])
            self.assertEqual(len(phases),8)
            self.assertEqual(questions[0]["correct_index"],1)
            self.assertTrue((d/"tick.wav").is_file())
            self.assertTrue((d/"acerto.wav").is_file())

    def test_quiz_karaoke_respects_source_cut_and_answer_delay(self):
        row={"kind":"answer","start":15,"end":18,"cut_start":10,"cut_length":2,"text":"A resposta é Helena!"}
        transcript=[{"words":[[8,9,"Antes"],[10.1,10.25,"a"],[10.35,10.7,"resposta"],[10.8,10.95,"é"],[11.1,11.5,"Helena"],[12.2,12.5,"depois"]]}]
        words,mode=quiz_captions.word_timing(row,transcript)
        self.assertEqual(mode,"aligned")
        self.assertEqual([w["text"] for w in words],["A","resposta","é","Helena!"])
        self.assertAlmostEqual(words[0]["start"],.35)
        self.assertAlmostEqual(words[3]["start"],1.35)
        self.assertAlmostEqual(words[3]["end"],1.75)
        partial,mode=quiz_captions.word_timing(dict(row,text="A resposta é mesmo Helena!"),transcript)
        self.assertEqual(mode,"partial")
        self.assertFalse(partial[3]["matched"])
        self.assertGreaterEqual(partial[3]["start"],partial[2]["end"])
        self.assertLessEqual(partial[3]["end"],partial[4]["start"])
        est,mode=quiz_captions.word_timing(row,[])
        self.assertEqual(mode,"estimated")
        self.assertEqual(est[0]["start"],.25)
        self.assertEqual(est[-1]["end"],2.25)

    def test_voice_alignment_skips_uncertain_phrases(self):
        phases=[{"id":"INTRO","kind":"voice","text":"Vamos jogar"},
                {"id":"Q01_PERGUNTA","kind":"voice","text":"Qual é a música"},
                {"id":"Q01_RESPOSTA","kind":"answer","text":"Resposta desconhecida"},
                {"id":"OUTRO","kind":"voice","text":"Siga e compartilhe"}]
        words=[[.1,.3,"Vamos"],[.4,.6,"jogar"],[1,1.2,"Qual"],[1.2,1.3,"é"],[1.3,1.4,"a"],[1.4,1.8,"música"],[2,2.2,"outra"],[3,3.3,"Siga"],[3.4,3.5,"e"],[3.5,4,"compartilhe"]]
        suggest=quiz.suggest_voice_cuts(phases,[{"words":words}],5)
        self.assertEqual(set(suggest),{"INTRO","Q01_PERGUNTA","OUTRO"})
        self.assertLess(suggest["INTRO"]["start"]+suggest["INTRO"]["length"],suggest["Q01_PERGUNTA"]["start"])

    def test_gpt_plan_validates_roles_and_missing_cuts(self):
        _,timeline=kit()
        phases=quiz.parse(timeline)
        self.assertEqual(next(r for r in phases if r["kind"]=="music")["track_id"],"M01")
        self.assertEqual(quiz.infer_role("M01 - Artista - Faixa.mp3",phases),"M01")
        self.assertEqual(quiz.infer_role("NARRACAO.mp3",phases),"voice")
        project={"quiz_phases":phases,"quiz_assets":[{"id":"v","name":"NARRACAO.mp3","duration":10},{"id":"m","name":"M01.mp3","duration":30}],
                 "quiz_roles":{"v":"voice","m":"M01"},"quiz_edits":{},"quiz_questions":timeline["questions"],"title":"Teste","model":"test"}
        decisions={"cuts":[{"phase":"INTRO","asset":"v","start":0,"end":1,"status":"matched","note":""},
                            {"phase":"Q01_PERGUNTA","asset":"v","start":.5,"end":2,"status":"matched","note":""},
                            {"phase":"Q01_MUSICA","asset":"m","start":10,"end":15,"status":"provisional","note":"Confirmar refrão"},
                            {"phase":"Q01_RESPOSTA","asset":"m","start":0,"end":1,"status":"matched","note":""},
                            {"phase":"OUTRO","asset":"v","start":9,"end":11,"status":"matched","note":""}],"notes":"Revisar"}
        response=Mock(status_code=200)
        response.json.return_value={"status":"completed","output":[{"content":[{"type":"output_text","text":json.dumps(decisions)}]}],"usage":{"input_tokens":35,"output_tokens":28}}
        with patch("httpx.post",return_value=response) as post:
            value,usage=quiz.gpt_plan(project,{"v":[],"m":[]},"test-key")
            self.assertEqual(usage["input_tokens"],35)
            payload=post.call_args.kwargs["json"]
            self.assertEqual(payload["text"]["format"]["type"],"json_schema")
            self.assertFalse(payload["store"])
            self.assertEqual(json.loads(payload["input"])["assets"][1]["role"],"M01")
        cuts,notes,summary=quiz.validate_gpt_plan(project,value)
        self.assertEqual(set(cuts),{"INTRO","Q01_MUSICA"})
        self.assertEqual(cuts["Q01_MUSICA"]["start"],10)
        self.assertEqual(notes["Q01_MUSICA"]["status"],"provisional")
        self.assertEqual(notes["Q01_PERGUNTA"]["status"],"unresolved")
        self.assertEqual(notes["Q01_RESPOSTA"]["status"],"unresolved")
        self.assertEqual(notes["OUTRO"]["status"],"unresolved")

    def test_automatic_assembly_api_and_usage(self):
        data,_=kit()
        with tempfile.TemporaryDirectory() as tmp, patch.object(video_routes,"PROJECTS",Path(tmp)/"videos"),patch.object(kanban_routes,"DATA",Path(tmp)),patch.dict("os.environ",{"OPENAI_API_KEY":"test-key"}),TestClient(app.app,base_url="http://127.0.0.1:8767",headers={"X-Studio-Client":"local"}) as c:
            p=c.post("/api/quiz/projects",files={"kit":("kit.zip",data,"application/zip")}).json()
            url="/api/quiz/projects/"+p["id"]
            p=c.post(url+"/audio",files={"audio":("NARRACAO.wav",wav(8),"audio/wav")}).json()
            p=c.post(url+"/audio",files={"audio":("M01 - Faixa.wav",wav(8),"audio/wav")}).json()
            voice,music=[a["id"] for a in p["quiz_assets"]]
            self.assertEqual(p["quiz_roles"],{voice:"voice",music:"M01"})
            self.assertEqual(c.post(url+"/plan",json={}).status_code,400)
            self.assertEqual(c.post(url+"/plan",json={"confirm_usage":True,"roles":{voice:"M99"}}).status_code,400)
            cuts=[]
            cursor=0
            for row in p["quiz_phases"]:
                if row["kind"]=="timer":continue
                if row["kind"]=="music":asset,start,end=music,2,4
                else:asset,start,end=voice,cursor,cursor+1;cursor+=1
                cuts.append(dict(phase=row["id"],asset=asset,start=start,end=end,status="matched",note="Teste"))
            with patch.object(quiz,"transcribe_assets",return_value={voice:[],music:[]}),patch.object(quiz,"gpt_plan",return_value=({"cuts":cuts,"notes":"Plano de teste"},{"input_tokens":25,"output_tokens":25})) as mocked:
                response=c.post(url+"/plan",json={"confirm_usage":True,"instructions":"Pista no refrão"})
                self.assertEqual(response.status_code,202,response.text)
                for _ in range(100):
                    p=c.get(url).json()
                    if p["status"]!="analyzing":break
                    time.sleep(.05)
                self.assertEqual(p["status"],"ready",p["message"])
                self.assertEqual(len(p["quiz_edits"]),5)
                self.assertEqual(p["quiz_edits"]["Q01_MUSICA"]["asset"],music)
                self.assertEqual(p["quiz_edits"]["Q01_MUSICA"]["start"],2)
                self.assertEqual(p["usage_history"][0]["usage"]["input_tokens"],25)
                self.assertEqual([r["frames"] for r in p["quiz_schedule"] if r["kind"]=="timer"],[30,30,30])
                self.assertEqual(mocked.call_count,1)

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
            preview=c.post(url+"/preview",json={"cuts":cuts,"theme":"arcade"})
            self.assertEqual(preview.status_code,200,preview.text)
            model=preview.json()
            self.assertEqual(model["theme"],"arcade")
            self.assertTrue(model["karaoke"])
            self.assertGreater(model["caption_summary"]["estimated"],0)
            for row in model["rows"]:
                if row["kind"] in {"voice","answer"}:
                    self.assertTrue(row["caption_words"])
                else:self.assertNotIn("caption_words",row)
            # Explicit local alignment transcribes the assigned voice asset once.
            with patch.object(video,"load_whisper_model",return_value=object()),patch.object(video,"transcribe",return_value=[{"words":[[.21,.30,"Vamos"],[.31,.5,"jogar"]]}]) as transcribe:
                aligned=c.post(url+"/caption-align",json={"cuts":cuts,"karaoke":True})
                self.assertEqual(aligned.status_code,202,aligned.text)
                for _ in range(100):
                    status=c.get(url).json()
                    if status["status"]!="analyzing":break
                    time.sleep(.04)
                self.assertEqual(status["status"],"ready",status.get("message"))
                self.assertEqual(transcribe.call_count,1)
                self.assertTrue((video_routes.folder(p["id"])/("transcript-"+asset+".json")).is_file())
            preview_model=c.post(url+"/preview",json={"cuts":cuts,"karaoke":False}).json()
            self.assertFalse(preview_model["karaoke"])
            self.assertTrue(all("caption_words" not in row for row in preview_model["rows"]))
            model=c.post(url+"/preview",json={"cuts":cuts,"theme":"arcade","karaoke":True}).json()
            self.assertEqual([r["timer"] for r in model["rows"] if r["kind"]=="timer"],[3,2,1])
            self.assertEqual(model["questions"][0]["correct_index"],1)
            self.assertTrue(next(r for r in model["rows"] if r["kind"]=="music")["wave"])
            audio=c.get(url+"/files/quiz-preview.wav")
            with wave.open(io.BytesIO(audio.content),"rb") as w:
                self.assertEqual(w.getnframes(),round(model["duration"]*48000))
            image=c.post(url+"/images/global",files={"image":("bg.png",png(),"image/png")})
            self.assertEqual(image.status_code,200,image.text)
            self.assertIn("global",image.json()["quiz_images"])
            preview=c.post(url+"/preview",json={"cuts":cuts}).json()
            self.assertIn("global",preview["images"])
            self.assertEqual(c.delete(url+"/images/global").status_code,200)
            with patch.object(quiz_routes,"render_progress",wraps=quiz_routes.render_progress) as progress:
                queued=c.post(url+"/render",json={"cuts":cuts,"renderer":"cards"})
                self.assertEqual(queued.status_code,202,queued.text)
                self.assertIn("quiz_render_progress",queued.json())
                for _ in range(240):
                    output=c.get(url).json()
                    if output["status"]!="rendering":break
                    time.sleep(.25)
                self.assertEqual(output["status"],"done",output.get("message"))
                events=[(call.args[1],call.args[2] if len(call.args)>2 else None,
                         call.args[3] if len(call.args)>3 else None) for call in progress.call_args_list]
                frames=[(done,total) for stage,done,total in events if stage=="frames"]
                expected_frames=sum(r["frames"] for r in schedule)
                self.assertEqual(frames[0],(0,expected_frames))
                self.assertEqual(frames[-1],(expected_frames,expected_frames))
                self.assertEqual([done for done,total in frames],sorted(done for done,total in frames))
                self.assertIn(("audio",len(schedule),len(schedule)),events)
                self.assertEqual([e[0] for e in events[-3:]],["mux","verify","done"])
            self.assertEqual(output["quiz_render_progress"]["stage"],"done")
            self.assertEqual(output["quiz_render_progress"]["completed"],1)
            self.assertGreaterEqual(output["quiz_render_progress"]["updated_at"],output["quiz_render_progress"]["started_at"])
            path=video_routes.folder(p["id"])/"video.mp4"
            if shutil.which("ffprobe"):
                meta=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",str(path)]))
                stream=next(s for s in meta["streams"] if s["codec_type"]=="video")
                self.assertEqual((stream["width"],stream["height"]),(1080,1920))
                self.assertEqual(int(stream["nb_frames"]),sum(r["frames"] for r in schedule))
                self.assertAlmostEqual(float(stream["duration"]),output["duration"],places=2)
            self.assertEqual(c.post("/api/video/projects/"+p["id"]+"/publication").status_code,200)
            self.assertEqual(c.get("/api/video/ready").json()[0]["id"],p["id"])
