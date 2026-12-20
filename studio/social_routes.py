"""Immediate publishing queue, independent from editable/renderable projects."""
import hashlib
import json
import shutil
import sqlite3
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from . import social, video_routes

router = APIRouter(prefix="/api/social")
mutex = threading.RLock()
worker = ThreadPoolExecutor(max_workers=3)
ACTIVE = {"queued","uploading"}


def now():
    return datetime.now(timezone.utc).isoformat()


def root():
    return video_routes.PROJECTS / ".social"


def db():
    root().mkdir(parents=True,exist_ok=True)
    conn=sqlite3.connect(root()/"jobs.sqlite3",timeout=10)
    conn.execute("CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, project TEXT, revision TEXT, platform TEXT, data TEXT)")
    return conn


def save(job):
    with mutex, closing(db()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO jobs VALUES (?,?,?,?,?)",
            (job["id"],job["project_id"],job["revision"],job["platform"],json.dumps(job,ensure_ascii=False)))


def jobs(project=None):
    with mutex, closing(db()) as conn:
        rows=conn.execute("SELECT data FROM jobs WHERE project=? ORDER BY rowid DESC",(str(project),)) if project else conn.execute("SELECT data FROM jobs ORDER BY rowid DESC")
        return [json.loads(r[0]) for r in rows]


def snapshot(job):
    return root()/(job["id"]+".mp4")


def public(job):
    return {k:job[k] for k in ("id","platform","status","message","created_at","remote_id","url","privacy") if k in job}


def recover():
    if not (root()/"jobs.sqlite3").exists():
        return
    for job in jobs():
        if job["status"] in ACTIVE:
            job.update(status="uncertain",message="Studio foi fechado durante o envio. Confira a plataforma antes de tentar novamente.")
            save(job)
        snapshot(job).unlink(missing_ok=True)


def execute(job):
    def progress(message,**fields):
        job.update(status="uploading",message=message,**fields)
        save(job)
    try:
        result=social.upload(job,snapshot(job),progress)
        job.update(result)
    except social.UploadError as exc:
        # If a TikTok draft was initialized, retain its identifier for checking.
        job.update(status="uncertain" if job.get("remote_id") else "error",message=str(exc))
    except social.UncertainUpload as exc:
        job.update(status="uncertain",message=str(exc))
    except Exception:
        job.update(status="uncertain",message="Envio interrompido ou resposta não confirmada. Confira a plataforma antes de reenviar.")
    finally:
        try:
            save(job)
        finally:
            snapshot(job).unlink(missing_ok=True)


class PublishRequest(BaseModel):
    platforms: list[Literal["youtube","instagram","tiktok"]] = Field(min_length=1,max_length=3)
    confirm: Literal[True]
    privacy: Literal["public","unlisted","private"] = "private"
    made_for_kids: bool | None = None
    ready_at: str


@router.get("/status")
def status():
    return {p:{"configured":social.configured(p)} for p in social.PLATFORMS}


@router.get("/projects/{id}")
def project_jobs(id:uuid.UUID):
    return [public(j) for j in jobs(id)]


@router.post("/projects/{id}",status_code=202)
def publish(id:uuid.UUID,req:PublishRequest):
    platforms=list(dict.fromkeys(req.platforms))
    if any(not social.configured(p) for p in platforms):
        raise HTTPException(400,"Configure as credenciais das redes selecionadas e reinicie o Studio.")
    if "youtube" in platforms and req.made_for_kids is None:
        raise HTTPException(400,"Informe se o vídeo é destinado a crianças.")
    with video_routes.lock, mutex:
        p=video_routes.load(id)
        if not video_routes.publication_ready(p) or p["publication"]["ready_at"]!=req.ready_at:
            raise HTTPException(409,"Renderize e aprove a versão atual antes de publicar.")
        d=video_routes.folder(id)
        source=d/"video.mp4"
        size=source.stat().st_size
        if not size:
            raise HTTPException(400,"Vídeo vazio.")
        # Hash the actual MP4, not its approval timestamp (unmark/re-mark is not a new video).
        digest=hashlib.sha256()
        with source.open("rb") as f:
            for chunk in iter(lambda:f.read(1024*1024),b""):
                digest.update(chunk)
        revision=digest.hexdigest()
        prior=jobs(id)
        if any(j["platform"] in platforms and (j["status"] in ACTIVE or
               (j["revision"]==revision and j["status"]!="error")) for j in prior):
            raise HTTPException(409,"Já existe um envio para uma das redes selecionadas. Confira o histórico para evitar publicações duplicadas.")
        info=p["publication"]
        caption="\n\n".join(x.strip() for x in (info.get("description",""),info.get("hashtags","")) if x.strip())
        title=f"{p['title']} — {p['artist']}"
        if "youtube" in platforms and (len(title)>100 or len(caption.encode("utf-8"))>5000 or "<" in title+caption or ">" in title+caption):
            raise HTTPException(400,"YouTube: título até 100 caracteres, descrição até 5.000 bytes, sem sinais < ou >.")
        if "instagram" in platforms and (len(caption)>2200 or caption.count("#")>30):
            raise HTTPException(400,"Instagram: reduza a legenda a 2.200 caracteres e até 30 hashtags.")
        queued=[]
        try:
            for platform in platforms:
                job={"id":uuid.uuid4().hex,"project_id":str(id),"platform":platform,
                     "revision":revision,"title":title,"caption":caption,"created_at":now(),
                     "privacy":req.privacy,"made_for_kids":req.made_for_kids,
                     "status":"queued","message":"Na fila de envio…"}
                queued.append(job)
                shutil.copyfile(source,snapshot(job))
            for job in queued:
                save(job)
        except Exception:
            for job in queued:
                snapshot(job).unlink(missing_ok=True)
                job.update(status="error",message="Não foi possível preparar a cópia local do vídeo.")
                save(job)
            raise HTTPException(500,"Não foi possível preparar o vídeo para envio.")
        for job in queued:
            worker.submit(execute,job)
        return [public(j) for j in queued]


@router.post("/projects/{id}/jobs/{job_id}/check")
def check(id:uuid.UUID,job_id:str):
    with mutex:
        job=next((j for j in jobs(id) if j["id"]==job_id),None)
        if not job or job["platform"]!="tiktok" or not job.get("remote_id") or job["status"] in ACTIVE:
            raise HTTPException(400,"Este envio não pode ser consultado.")
        if not social.configured("tiktok"):
            raise HTTPException(400,"Configure o token do TikTok.")
        try:
            job.update(social.check_tiktok(job["remote_id"]))
        except Exception:
            raise HTTPException(502,"Não foi possível consultar TikTok. Confira token e conexão; não reenvie o vídeo.")
        save(job)
        return public(job)

@router.get("/activity")
def activity():
    return [{"status":j["status"]} for j in jobs() if j["status"] in ACTIVE] if (root()/"jobs.sqlite3").exists() else []
