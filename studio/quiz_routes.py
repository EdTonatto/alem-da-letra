"""Quiz projects use the existing local project store and publication library."""
import os
import time
from typing import Literal
from PIL import Image, ImageOps
import shutil
import uuid
import wave
import zipfile
from datetime import datetime, timezone
from fastapi import APIRouter, File, UploadFile, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from . import quiz, quiz_motion, quiz_captions, video, video_routes as vr, usage as usage_tracker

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
    d=vr.folder(p["id"])
    return dict(p,quiz_visual=quiz_motion.settings(p),quiz_background=quiz_motion.background_asset(d,p),quiz_images=[slot for slot in quiz_motion.slots(p) if (d/quiz_motion.image_name(slot)).is_file()],quiz_has_cards=not any(r.get("timer_over_music") for r in rows) and all((d/r["image"]).is_file() for r in rows),quiz_schedule=rows,duration=total,quiz_roles=quiz.role_map(p),quiz_gpt_configured=bool(os.getenv("OPENAI_API_KEY","").strip()),quiz_model=video.MODEL)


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
        title,phases,questions=(quiz.read_kit(path,directory) if zipfile.is_zipfile(path) else quiz.read_timeline(path,directory))
        path.unlink()
        p=dict(id=id,title=title,artist="Quiz musical",video_type="quiz",status="ready",message="Importado. Vincule os áudios e confira os recortes.",
               created_at=datetime.now(timezone.utc).isoformat(),quiz_phases=phases,quiz_questions=questions,quiz_assets=[],quiz_edits={},
               quiz_ticks=True,quiz_voice_gain=0,quiz_music_gain=0,quiz_renderer="motion",quiz_theme="rock",quiz_captions=True,quiz_karaoke=True,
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
        transcript=quiz_captions.read_cache(vr.folder(id),asset["id"])
        if not quiz_captions.transcript_words(transcript):
            model=video.load_whisper_model()
            transcript=video.transcribe(vr.folder(id),asset["id"],"pt",model)
            video.write_transcript(vr.folder(id)/("transcript-"+asset["id"]+".json"),transcript)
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


class BackgroundOptions(BaseModel):
    enabled:bool=True
    dim:int=Field(default=70,ge=0,le=100)
    blur:int=Field(default=3,ge=0,le=20)
    fit:Literal["cover","contain"]="cover"
    x:int=Field(default=50,ge=0,le=100)
    y:int=Field(default=50,ge=0,le=100)
    offset:float=Field(default=0,ge=0,le=720)
    loop:bool=True
    dynamic:bool=False


class Edit(BaseModel):
    revision:int|None=Field(None,ge=0)
    cuts:dict[str,Cut]=Field(default_factory=dict,max_length=100)
    ticks:bool=True
    voice_gain:float=Field(default=0,ge=-30,le=6)
    music_gain:float=Field(default=0,ge=-30,le=6)
    renderer:Literal["motion","cards"]|None=None
    theme:Literal["rock","arcade","minimal"]|None=None
    captions:bool|None=None
    karaoke:bool|None=None
    background:BackgroundOptions|None=None


def apply(p,edit):
    vr.check_revision(p, edit.revision)
    ids={r["id"] for r in p["quiz_phases"] if r["kind"]!="timer"}
    assets={a["id"] for a in p["quiz_assets"]}
    if any(k not in ids or cut.asset not in assets for k,cut in edit.cuts.items()):
        raise HTTPException(400,"Trecho ou áudio não pertence ao quiz.")
    p.update(quiz_edits={k:v.model_dump() for k,v in edit.cuts.items()},quiz_ticks=edit.ticks,quiz_voice_gain=edit.voice_gain,quiz_music_gain=edit.music_gain)
    if edit.renderer=="cards" and any(r.get("timer_over_music") for r in p["quiz_phases"]):
        raise HTTPException(400,"Alta retenção requer motor HTML.")
    if edit.renderer is not None:p["quiz_renderer"]=edit.renderer
    if edit.theme is not None:p["quiz_theme"]=edit.theme
    if edit.captions is not None:p["quiz_captions"]=edit.captions
    if edit.karaoke is not None:p["quiz_karaoke"]=edit.karaoke
    if edit.background is not None:p["quiz_background_options"]=edit.background.model_dump()
    try:p["duration"]=quiz.schedule(p)[1]
    except ValueError as e:raise HTTPException(400,str(e)) from e


@router.put("/projects/{id}")
def save(id:uuid.UUID,edit:Edit):
    with vr.lock:
        p=load(id);editable(p)
        previous=(p["quiz_edits"],p["quiz_ticks"],p["quiz_voice_gain"],p["quiz_music_gain"],quiz_motion.settings(p))
        apply(p,edit)
        if previous!=(p["quiz_edits"],p["quiz_ticks"],p["quiz_voice_gain"],p["quiz_music_gain"],quiz_motion.settings(p)):
            vr.update(p,"ready","Alterações salvas. Renderize para atualizar o MP4.")
        return details(p)



def caption_job(p):
    try:
        rows,_=quiz.schedule(p)
        count=quiz_captions.sync_assets(vr.folder(p["id"]),p,rows,lambda msg:vr.phase(p,"analyzing",msg))
        vr.update(p,"ready",f"Sincronização local concluída ({count} fonte(s)). Gere a prévia para conferir as palavras alinhadas e as aproximações.")
    except Exception as exc:
        vr.report_failure(p,exc,"Sincronização das legendas do quiz","prepare")


@router.post("/projects/{id}/caption-align",status_code=202)
def caption_align(id:uuid.UUID,edit:Edit):
    with vr.lock:
        p=load(id);editable(p);apply(p,edit)
        rows,_=quiz.schedule(p)
        if not any(r["kind"] in {"voice","answer"} and r.get("asset") for r in rows):
            raise HTTPException(400,"Vincule uma fala da narração antes de sincronizar.")
        if any(other["status"] in vr.BUSY for other in vr.all_projects()):
            raise HTTPException(409,"Aguarde a montagem ou renderização em andamento.")
        vr.update(p,"analyzing","Sincronização local da narração na fila…")
        vr.executor.submit(caption_job,p)
        return details(p)


def render_progress(p,stage,completed=None,total=None,unit=None,reset=False):
    """Persist actual units completed for each render stage, not invented total %."""
    now=time.time()
    previous={} if reset else p.get("quiz_render_progress",{})
    p["quiz_render_progress"]={
        "stage":stage,"completed":completed,"total":total,"unit":unit,
        "started_at":previous.get("started_at",now),
        "stage_started_at":previous.get("stage_started_at",now) if previous.get("stage")==stage else now,
        "updated_at":now,
    }


def job(p):
    def report(msg,*,stage,completed=None,total=None,unit=None):
        render_progress(p,stage,completed,total,unit)
        vr.phase(p,"rendering",msg)
    try:
        p["duration"]=quiz.render(vr.folder(p["id"]),p,report)
        p.pop("failure_phase",None);p.pop("diagnostic",None)
        render_progress(p,"done",1,1)
        vr.update(p,"done","Quiz pronto! Confira o MP4.")
    except Exception as exc:
        if p.get("quiz_render_progress"):
            p["quiz_render_progress"]["updated_at"]=time.time()
        vr.report_failure(p,exc,"Renderização do quiz","render")


@router.post("/projects/{id}/render",status_code=202)
def render(id:uuid.UUID,edit:Edit):
    with vr.lock:
        p=load(id);editable(p);apply(p,edit)
        try:quiz.schedule(p,True)
        except ValueError as e:raise HTTPException(400,str(e)) from e
        if quiz_motion.settings(p)["renderer"]=="cards" and not all((vr.folder(id)/r["image"]).is_file() for r in p["quiz_phases"]):
            raise HTTPException(400,"Kit sem cards completos: escolha HTML animado.")
        render_progress(p,"queued",reset=True)
        vr.update(p,"rendering","Quiz na fila de renderização…")
        vr.executor.submit(job,p)
        return details(p)


@router.get("/projects/{id}/files/{name}")
def file(id:uuid.UUID,name:str):
    p=load(id)
    images={r["image"] for r in p["quiz_phases"]}|{quiz_motion.image_name(slot) for slot in quiz_motion.slots(p)}
    audio={a["id"]+".wav" for a in p["quiz_assets"]}|{"quiz-preview.wav"}
    media="image/png" if name in images else "audio/wav" if name in audio else "video/mp4" if name==quiz_motion.BACKGROUND_FILE and p.get("quiz_background") else None
    if not media or not (vr.folder(id)/name).is_file():raise HTTPException(404,"Arquivo indisponível.")
    return FileResponse(vr.folder(id)/name,media_type=media)


@router.post("/projects/{id}/preview")
def preview(id:uuid.UUID, edit:Edit):
    """A temporary exact audio mix and the same frame manifest used by export."""
    with vr.lock:
        p=load(id);editable(p);apply(p,edit)
        try:
            rows,total=quiz.schedule(p,True)
            d=vr.folder(id)
            temporary=d/"quiz-preview.tmp.wav"
            try:
                waves=quiz.write_mix(d,p,rows,temporary)
                temporary.replace(d/"quiz-preview.wav")
            finally:
                temporary.unlink(missing_ok=True)
            return quiz_motion.manifest(d,p,rows,total,waves,lambda name:f"/api/quiz/projects/{id}/files/{name}?v={uuid.uuid4().hex}")
        except (ValueError,OSError) as exc:
            raise HTTPException(400,str(exc)) from exc


@router.post("/projects/{id}/images/{slot}")
def image_upload(id:uuid.UUID,slot:str,image:UploadFile=File(...)):
    with vr.lock:
        p=load(id);editable(p)
        if slot not in quiz_motion.slots(p):raise HTTPException(400,"Destino de imagem inválido.")
        d=vr.folder(id);source=d/"motion-upload.tmp";target=d/quiz_motion.image_name(slot);temporary=d/"motion-normalized.tmp.png"
        try:
            vr.copy_upload(image,source,20*1024*1024)
            with Image.open(source) as im:
                if im.format not in {"PNG","JPEG","WEBP"} or im.width*im.height>25_000_000:
                    raise ValueError("Use PNG, JPG ou WebP de até 25 megapixels.")
                im=ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((1920,1920))
                im.save(temporary,"PNG")
            temporary.replace(target)
            vr.update(p,"ready","Imagem do quiz atualizada.")
            return details(p)
        except (ValueError,OSError,Image.DecompressionBombError) as exc:
            raise HTTPException(400,"Imagem inválida: "+str(exc)) from exc
        finally:
            source.unlink(missing_ok=True);temporary.unlink(missing_ok=True)


@router.delete("/projects/{id}/images/{slot}")
def image_delete(id:uuid.UUID,slot:str):
    with vr.lock:
        p=load(id);editable(p)
        if slot not in quiz_motion.slots(p):raise HTTPException(400,"Destino de imagem inválido.")
        (vr.folder(id)/quiz_motion.image_name(slot)).unlink(missing_ok=True)
        vr.update(p,"ready","Imagem removida.")
        return details(p)


@router.post("/projects/{id}/background-video")
def background_upload(id:uuid.UUID,clip:UploadFile=File(...)):
    with vr.lock:
        p=load(id);editable(p)
        suffix=os.path.splitext(clip.filename or "")[1].lower()
        if suffix not in video.VIDEO_SUFFIXES:
            raise HTTPException(400,"Use MP4, MOV, M4V, MKV ou WebM.")
        d=vr.folder(id);source=d/("motion-video-upload"+suffix);temporary=d/"motion-video-normalized.tmp.mp4"
        try:
            vr.copy_upload(clip,source)
            asset=quiz_motion.normalize_background(d,source.name,temporary.name)
            temporary.replace(d/quiz_motion.BACKGROUND_FILE)
            p["quiz_background"]={**asset,"name":(clip.filename or "Vídeo")[:200]}
            p["quiz_background_options"]={**quiz_motion.background_settings(p),"enabled":True,"offset":0}
            vr.update(p,"ready","Vídeo de fundo importado sem áudio. Ajuste e gere a prévia.")
            return details(p)
        except (ValueError,OSError) as exc:
            raise HTTPException(400,"Vídeo inválido: "+str(exc)) from exc
        finally:
            source.unlink(missing_ok=True);temporary.unlink(missing_ok=True)


@router.delete("/projects/{id}/background-video")
def background_delete(id:uuid.UUID):
    with vr.lock:
        p=load(id);editable(p)
        (vr.folder(id)/quiz_motion.BACKGROUND_FILE).unlink(missing_ok=True)
        p.pop("quiz_background",None)
        vr.update(p,"ready","Vídeo de fundo removido. Os fundos estáticos foram preservados.")
        return details(p)
