"""Quiz projects use the existing local project store and publication library."""
import os
import shutil
import uuid
import wave
import zipfile
from datetime import datetime, timezone
from fastapi import APIRouter, File, UploadFile, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from . import quiz, video, video_routes as vr, usage as usage_tracker

router = APIRouter(prefix="/api/quiz")


def load(id):
    p=vr.load(id)
    if p.get("video_type")!="quiz":
        raise HTTPException(404,"Projeto de quiz não encontrado.")
    quiz.ensure_tracks(p["quiz_phases"])
    return p


def editable(p):
    if p["status"] in vr.BUSY:
        raise HTTPException(409,"Aguarde a renderização.")


def details(p):
    rows,total=quiz.schedule(p)
    return dict(p,quiz_schedule=rows,duration=total,quiz_roles=quiz.role_map(p),quiz_gpt_configured=bool(os.getenv("OPENAI_API_KEY","").strip()),quiz_model=video.MODEL)


@router.get("/projects")
def projects():
    return [{k:p.get(k) for k in ("id","title","status","duration","created_at")} for p in vr.all_projects() if p.get("video_type")=="quiz"]


@router.post("/projects",status_code=201)
def create(kit: UploadFile=File(...)):
    id=str(uuid.uuid4())
    directory=vr.folder(id)
    directory.mkdir(parents=True)
    path=directory/"kit.zip"
    try:
        vr.copy_upload(kit,path,quiz.MAX_KIT)
        title,phases,questions=quiz.read_kit(path,directory)
        path.unlink()
        p=dict(id=id,title=title,artist="Quiz musical",video_type="quiz",status="ready",message="Importado. Vincule os áudios e confira os recortes.",
               created_at=datetime.now(timezone.utc).isoformat(),quiz_phases=phases,quiz_questions=questions,quiz_assets=[],quiz_edits={},
               quiz_ticks=True,quiz_voice_gain=0,quiz_music_gain=0,
               quiz_script=(directory/"quiz_script.txt").read_text(encoding="utf-8") if (directory/"quiz_script.txt").is_file() else "")
        p["duration"]=quiz.schedule(p)[1]
        vr.save(p)
        return details(p)
    except Exception as e:
        shutil.rmtree(directory,ignore_errors=True)
        if isinstance(e,HTTPException):raise
        if isinstance(e,(ValueError,KeyError,TypeError,AttributeError,zipfile.BadZipFile,OSError,RuntimeError)):
            raise HTTPException(400,"Kit inválido: "+str(e)) from e
        raise


@router.get("/projects/{id}")
def get(id:uuid.UUID):
    return details(load(id))


@router.post("/projects/{id}/audio")
def upload(id:uuid.UUID, audio:UploadFile=File(...)):
    with vr.lock:
        p=load(id);editable(p)
        if len(p["quiz_assets"])>=100:raise HTTPException(400,"Limite de 100 arquivos de áudio.")
        name="audio-"+uuid.uuid4().hex;d=vr.folder(id)
        original=d/(name+".upload");target=d/(name+".wav")
        try:
            vr.copy_upload(audio,original)
            video.ffmpeg(["-protocol_whitelist","file,pipe","-format_whitelist","wav,mp3,mov,flac,ogg,matroska,webm,aac","-i",original.name,
                          "-vn","-t",str(video.MAX_SECONDS+1),"-ac","2","-ar","48000","-c:a","pcm_s16le",target.name],d)
            with wave.open(str(target),"rb") as wav:duration=wav.getnframes()/wav.getframerate()
            if not .1<=duration<=video.MAX_SECONDS:raise ValueError("Áudio deve ter entre 0,1 e 720 segundos.")
            p["quiz_assets"].append(dict(id=name,name=(audio.filename or "Áudio")[:200],duration=duration))
            # Adding an unused asset does not invalidate an already rendered MP4.
            vr.save(p)
            return details(p)
        except Exception as e:
            target.unlink(missing_ok=True)
            if isinstance(e,HTTPException):raise
            raise HTTPException(400,"Não foi possível importar o áudio: "+str(e)) from e
        finally:original.unlink(missing_ok=True)


class AlignVoice(BaseModel):
    asset:str=Field(max_length=80)


@router.post("/projects/{id}/align")
def align(id:uuid.UUID,req:AlignVoice):
    p=load(id);editable(p)
    asset=next((a for a in p["quiz_assets"] if a["id"]==req.asset),None)
    if not asset:raise HTTPException(400,"Áudio não encontrado.")
    try:
        model=video.load_whisper_model()
        transcript=video.transcribe(vr.folder(id),asset["id"],"pt",model)
        cuts=quiz.suggest_voice_cuts(p["quiz_phases"],transcript,asset["duration"])
        return {"cuts":{k:dict(v,asset=asset["id"]) for k,v in cuts.items()},
                "missing":[r["id"] for r in p["quiz_phases"] if r["kind"] in {"voice","answer"} and r["id"] not in cuts]}
    except Exception as e:raise HTTPException(400,"Não foi possível alinhar a narração: "+str(e)) from e


class PlanRequest(BaseModel):
    confirm_usage:bool=False
    instructions:str=Field(default="",max_length=20000)
    roles:dict[str,str]=Field(default_factory=dict,max_length=100)


def plan_job(p):
    prior_edits=p["quiz_edits"].copy()
    try:
        transcripts=quiz.transcribe_assets(vr.folder(p["id"]),p,lambda msg:vr.phase(p,"analyzing",msg))
        p["openai_attempted"]=True
        vr.phase(p,"analyzing","GPT está interpretando roteiro, faixas e tempos reais…")
        candidate,usage=quiz.gpt_plan(p,transcripts,os.getenv("OPENAI_API_KEY","").strip())
        usage_tracker.record_openai_usage(p,usage)
        vr.save(p)
        cuts,notes,summary=quiz.validate_gpt_plan(p,candidate)
        # Unresolved suggestions do not overwrite previously confirmed manual edits.
        p["quiz_edits"]={**prior_edits,**cuts}
        p["quiz_plan_notes"]=notes
        p["quiz_plan_summary"]=summary
        p["duration"]=quiz.schedule(p)[1]
        p.pop("diagnostic",None);p.pop("failure_phase",None)
        unresolved=sum(x["status"]=="unresolved" for x in notes.values())
        provisional=sum(x["status"]=="provisional" for x in notes.values())
        vr.update(p,"ready",f"GPT montou {len(cuts)} recortes; {provisional} provisórios, {unresolved} a conferir. Revise antes de renderizar.")
    except Exception as exc:
        p["quiz_edits"]=prior_edits
        p["duration"]=quiz.schedule(p)[1]
        vr.report_failure(p,exc,"Montagem automática do quiz","prepare")


@router.post("/projects/{id}/plan",status_code=202)
def plan(id:uuid.UUID,req:PlanRequest):
    with vr.lock:
        p=load(id);editable(p)
        if not req.confirm_usage:raise HTTPException(400,"Confirme o consumo de créditos GPT.")
        if not os.getenv("OPENAI_API_KEY","").strip():raise HTTPException(400,"Configure a chave OpenAI em Conexões.")
        if not p["quiz_assets"]:raise HTTPException(400,"Envie a narração e as músicas antes de montar.")
        if any(other["status"] in vr.BUSY for other in vr.all_projects()):
            raise HTTPException(409,"Aguarde a montagem ou renderização em andamento.")
        try:p["quiz_roles"]=quiz.role_map(p,req.roles)
        except ValueError as e:raise HTTPException(400,str(e)) from e
        p.update(quiz_instructions=req.instructions,model=video.MODEL)
        vr.update(p,"analyzing","Montagem automática na fila…")
        vr.executor.submit(plan_job,p)
        return details(p)


class Cut(BaseModel):
    asset:str=Field(max_length=80)
    start:float=Field(ge=0,le=720)
    length:float=Field(ge=.1,le=720)
    hold:float|None=Field(default=None,ge=.1,le=720)


class Edit(BaseModel):
    cuts:dict[str,Cut]=Field(default_factory=dict,max_length=100)
    ticks:bool=True
    voice_gain:float=Field(default=0,ge=-30,le=6)
    music_gain:float=Field(default=0,ge=-30,le=6)


def apply(p,edit):
    ids={r["id"] for r in p["quiz_phases"] if r["kind"]!="timer"}
    assets={a["id"] for a in p["quiz_assets"]}
    if any(k not in ids or cut.asset not in assets for k,cut in edit.cuts.items()):
        raise HTTPException(400,"Trecho ou áudio não pertence ao quiz.")
    p.update(quiz_edits={k:v.model_dump() for k,v in edit.cuts.items()},quiz_ticks=edit.ticks,quiz_voice_gain=edit.voice_gain,quiz_music_gain=edit.music_gain)
    try:p["duration"]=quiz.schedule(p)[1]
    except ValueError as e:raise HTTPException(400,str(e)) from e


@router.put("/projects/{id}")
def save(id:uuid.UUID,edit:Edit):
    with vr.lock:
        p=load(id);editable(p)
        previous=(p["quiz_edits"],p["quiz_ticks"],p["quiz_voice_gain"],p["quiz_music_gain"])
        apply(p,edit)
        if previous!=(p["quiz_edits"],p["quiz_ticks"],p["quiz_voice_gain"],p["quiz_music_gain"]):
            vr.update(p,"ready","Alterações salvas. Renderize para atualizar o MP4.")
        return details(p)


def job(p):
    try:
        p["duration"]=quiz.render(vr.folder(p["id"]),p,lambda msg:vr.phase(p,"rendering",msg))
        p.pop("failure_phase",None);p.pop("diagnostic",None)
        vr.update(p,"done","Quiz pronto! Confira o MP4.")
    except Exception as exc:vr.report_failure(p,exc,"Renderização do quiz","render")


@router.post("/projects/{id}/render",status_code=202)
def render(id:uuid.UUID,edit:Edit):
    with vr.lock:
        p=load(id);editable(p);apply(p,edit)
        try:quiz.schedule(p,True)
        except ValueError as e:raise HTTPException(400,str(e)) from e
        vr.update(p,"rendering","Quiz na fila de renderização…")
        vr.executor.submit(job,p)
        return details(p)


@router.get("/projects/{id}/files/{name}")
def file(id:uuid.UUID,name:str):
    p=load(id)
    images={r["image"] for r in p["quiz_phases"]}
    audio={a["id"]+".wav" for a in p["quiz_assets"]}
    media="image/png" if name in images else "audio/wav" if name in audio else None
    if not media or not (vr.folder(id)/name).is_file():raise HTTPException(404,"Arquivo indisponível.")
    return FileResponse(vr.folder(id)/name,media_type=media)
