import os
import secrets
import sqlite3
import json
import uuid
import threading
import shutil
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, UploadFile, File, Form, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from .heygen import HeyGen, HeyGenError, FREE, STS, MAX_UPLOAD, prepare_sts_audio

from .paths import ROOT, HOME, DATA
load_dotenv(HOME / ".env")
from . import video_routes, usage, media_routes, kanban_routes, social_routes, quiz_routes, mobile
STATIC = ROOT / "static"
KEY = os.getenv("HEYGEN_API_KEY", "").strip()
client = HeyGen(KEY)
mutex = threading.Lock()
worker = ThreadPoolExecutor(max_workers=1)

def database():
    return sqlite3.connect(DATA / "history.sqlite3", timeout=10)

def setup():
    DATA.mkdir(parents=True, exist_ok=True)
    with closing(database()) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, data TEXT NOT NULL)")
        for (raw,) in conn.execute("SELECT data FROM jobs").fetchall():
            job = json.loads(raw)
            if job["status"] in {"queued", "running"}:
                job.update(status="error", message="Studio encerrado durante a geração. Confira o uso no HeyGen antes de repetir.")
                conn.execute("UPDATE jobs SET data=? WHERE id=?", (json.dumps(job), job["id"]))
                if job.get("kind") == "sts":
                    (DATA / job["id"] / "input.wav").unlink(missing_ok=True)

def save(job):
    with closing(database()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO jobs VALUES (?,?)", (job["id"], json.dumps(job, ensure_ascii=False)))

def get_job(id, include_deleted=False):
    with closing(database()) as conn:
        row = conn.execute("SELECT data FROM jobs WHERE id=?", (id,)).fetchone()
    if not row:
        raise HTTPException(404, "Narração não encontrada.")
    job = json.loads(row[0])
    if job.get("deleted_at") and not include_deleted:
        raise HTTPException(404, "Narração não encontrada.")
    return job

def jobs():
    with closing(database()) as conn:
        return [job for (raw,) in conn.execute("SELECT data FROM jobs ORDER BY rowid DESC")
                if not (job := json.loads(raw)).get("deleted_at")][:200]

@asynccontextmanager
async def lifespan(app):
    setup()
    if os.getenv("STUDIO_TOKEN"):
        mobile.setup()
    video_routes.recover()
    media_routes.recover()
    social_routes.recover()
    yield

app = FastAPI(title="Além da Letra Studio — HeyGen + Vídeo", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

app.include_router(video_routes.router)
app.include_router(quiz_routes.router)
app.include_router(media_routes.router)
app.include_router(kanban_routes.router)
app.include_router(social_routes.router)
app.include_router(mobile.router)

@app.middleware("http")
async def local_only(request: Request, call_next):
    port = os.getenv("STUDIO_PORT", "8767")
    token = os.getenv("STUDIO_TOKEN", "")
    if mobile.is_mobile(request):
        denial = mobile.authorize(request)
        if denial is not None:
            denial.headers["Cache-Control"] = "no-store"
            return denial
    else:
        if token and not secrets.compare_digest(request.headers.get("x-studio-session", ""), token):
            return JSONResponse({"detail":"Sessão desktop inválida."}, status_code=403)
        if request.headers.get("host") not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
            return JSONResponse({"detail": "Acesso apenas local."}, status_code=403)
        if request.url.path.startswith("/api/") and (request.method != "GET" or request.url.path.startswith("/api/usage/")):
            if request.headers.get("x-studio-client") != "local" or request.headers.get("origin") not in {None, f"http://127.0.0.1:{port}", f"http://localhost:{port}"}:
                return JSONResponse({"detail": "Origem não autorizada."}, status_code=403)
    if request.url.path == "/api/sts" and request.method == "POST":
        length = request.headers.get("content-length")
        if length and (not length.isdigit() or int(length) > MAX_UPLOAD + 1024 * 1024):
            return JSONResponse({"detail": "Arquivo excede 100 MB."}, status_code=413)
    if request.url.path == "/api/video/projects" and request.method == "POST":
        length = request.headers.get("content-length")
        if length and (not length.isdigit() or int(length) > 6 * video_routes.MAX_FILE + 1024 * 1024):
            return JSONResponse({"detail": "Envio excede o limite total."}, status_code=413)
    if request.url.path.startswith("/api/video/projects/") and request.url.path.endswith("/publication") and request.method == "PUT":
        length = request.headers.get("content-length")
        if length and (not length.isdigit() or int(length) > video_routes.MAX_IMAGE + 1024 * 1024):
            return JSONResponse({"detail": "A capa excede 20 MB."}, status_code=413)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response

class Generation(BaseModel):
    id: uuid.UUID
    title: str = Field(default="", max_length=150)
    text: str = Field(min_length=1, max_length=10000)
    voice_id: str = Field(min_length=1, max_length=200)
    model: Literal["heygen-voice-1-turbo-free", "heygen-voice-1-turbo", "heygen-voice-1"] = FREE
    language: Literal["pt", "en", "es"] = "pt"
    speed: float = Field(default=1, ge=.75, le=1.25)
    expressiveness: float = Field(default=1, ge=0, le=1)
    confirm_usage: Literal[True]

    @field_validator("text")
    @classmethod
    def nonempty(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Informe um roteiro.")
        return value

def generate(job):
    def progress(message, **fields):
        job.update(status="running", message=message, **fields)
        save(job)
    try:
        progress("Gerando sua narração no HeyGen…")
        if job.get("kind") == "sts":
            result = client.convert(job, DATA / job["id"], progress)
        else:
            result = client.synthesize(job, DATA / job["id"], progress)
        job.update(status="done", message="Narração pronta.", **result)
    except HeyGenError as e:
        job.update(status="error", message=str(e))
    except Exception:
        job.update(status="error", message="Erro local inesperado. Confira o uso no HeyGen antes de repetir.")
    if job.get("kind") == "sts":
        (DATA / job["id"] / "input.wav").unlink(missing_ok=True)
    save(job)

@app.get("/api/usage/local")
def studio_usage(days: int = Query(30, ge=1, le=90)):
    with closing(database()) as conn:
        records = [json.loads(row[0]) for row in conn.execute("SELECT data FROM jobs")]
    return usage.local_summary(video_routes.all_projects(), records, days)


@app.get("/api/usage/openai")
def openai_usage(days: int = Query(30, ge=1, le=90)):
    return usage.openai_usage(os.getenv("OPENAI_ADMIN_KEY", "").strip(), days)


@app.get("/api/usage/heygen")
def heygen_usage():
    return usage.heygen_usage(client.key)


@app.get("/api/desktop/health")
def desktop_health():
    return {"desktop": bool(os.getenv("STUDIO_TOKEN"))}

@app.get("/api/status")
def status():
    return {"configured": bool(client.key), "max_chars": 10000, "max_upload_bytes": MAX_UPLOAD, "max_sts_seconds": 300}

@app.get("/api/voices")
def voices():
    try:
        return client.voices()
    except HeyGenError as e:
        raise HTTPException(502, str(e))

@app.get("/api/jobs")
def history():
    return jobs()

@app.get("/api/jobs/{id}")
def details(id: uuid.UUID):
    return get_job(str(id))

@app.delete("/api/jobs/{id}")
def delete_narration(id: uuid.UUID):
    # Serialize with project creation, which copies the narration WAV.
    with video_routes.lock, mutex:
        job = get_job(str(id))
        if job["status"] in {"queued", "running"}:
            raise HTTPException(409, "Aguarde a narração terminar antes de excluir.")
        directory = DATA / str(id)
        try:
            if directory.exists():
                video_routes.retry_file(lambda: shutil.rmtree(directory))
        except OSError as exc:
            raise HTTPException(409, "Não foi possível excluir o áudio. Feche os players e tente novamente.") from exc
        # Keep only the historical billing/idempotency data, not the script or audio.
        record = {k: job[k] for k in ("id", "created_at", "status", "kind", "model", "duration") if k in job}
        record["character_count"] = len(job.get("text") or "")
        record["deleted_at"] = datetime.now(timezone.utc).isoformat()
        save(record)
        return {"ok": True}

@app.post("/api/jobs", status_code=202)
def create(req: Generation):
    with mutex:
        id = str(req.id)
        try:
            existing = get_job(id, include_deleted=True)
        except HTTPException:
            pass
        else:
            if existing.get("deleted_at"):
                raise HTTPException(409, "Esta narração foi excluída. Gere uma nova se precisar.")
            return existing
        if any(j["status"] in {"queued", "running"} for j in jobs()):
            raise HTTPException(409, "Aguarde a narração atual terminar.")
        try:
            voice = next((v for v in client.voices() if v["voice_id"] == req.voice_id), None)
        except HeyGenError as e:
            raise HTTPException(502, str(e))
        if not voice:
            raise HTTPException(400, "Selecione uma voz privada ativa do workspace.")
        if voice["mode"] == "professional" and req.model != "heygen-voice-1":
            raise HTTPException(400, "Vozes profissionais requerem HeyGen Voice 1, modelo pago.")
        job = req.model_dump(mode="json")
        job.pop("confirm_usage")
        job.update(title=req.title.strip() or req.text[:55], voice_name=voice["name"], mode=voice["mode"],
                   created_at=datetime.now(timezone.utc).isoformat(), kind="tts", status="queued", message="Na fila…")
        save(job)
        worker.submit(generate, job)
        return job

@app.post("/api/sts", status_code=202)
def create_sts(
    id: uuid.UUID = Form(...),
    title: str = Form("", max_length=150),
    voice_id: str = Form(..., min_length=1, max_length=256),
    remove_background_noise: bool = Form(False),
    confirm_usage: bool = Form(...),
    audio: UploadFile = File(...),
):
    if not confirm_usage:
        raise HTTPException(400, "Confirme o envio do áudio e a cobrança da API.")
    with mutex:
        job_id = str(id)
        try:
            existing = get_job(job_id, include_deleted=True)
        except HTTPException:
            pass
        else:
            if existing.get("deleted_at"):
                raise HTTPException(409, "Esta narração foi excluída. Gere uma nova se precisar.")
            return existing
        if any(j["status"] in {"queued", "running"} for j in jobs()):
            raise HTTPException(409, "Aguarde a narração atual terminar.")
        try:
            voice = next((v for v in client.voices() if v["voice_id"] == voice_id), None)
        except HeyGenError as e:
            raise HTTPException(502, str(e))
        if not voice or voice.get("mode") != "instant":
            raise HTTPException(400, "Speech-to-Speech exige um clone instantâneo privado e ativo.")
        name = (audio.filename or "gravacao").replace("\\", "/").split("/")[-1][:200]
        directory = DATA / job_id
        directory.mkdir(parents=True, exist_ok=True)
        raw = directory / "upload.bin"
        normalized = directory / "input.wav"
        try:
            with raw.open("wb") as f:
                total = 0
                while chunk := audio.file.read(1024 * 1024):
                    total += len(chunk)
                    if total > MAX_UPLOAD:
                        raise HTTPException(413, "O arquivo excede 100 MB.")
                    f.write(chunk)
            duration = prepare_sts_audio(raw, normalized)
        except HeyGenError as exc:
            shutil.rmtree(directory, ignore_errors=True)
            raise HTTPException(400, str(exc))
        except Exception:
            shutil.rmtree(directory, ignore_errors=True)
            raise
        finally:
            raw.unlink(missing_ok=True)
            audio.file.close()
        job = dict(id=job_id, title=title.strip() or name or "Conversão de voz", kind="sts",
                   text="", voice_id=voice_id, voice_name=voice["name"], mode=voice["mode"],
                   model=STS, source_name=name, source_duration=duration,
                   remove_background_noise=remove_background_noise,
                   created_at=datetime.now(timezone.utc).isoformat(), status="queued", message="Na fila…")
        save(job)
        worker.submit(generate, job)
        return job

@app.get("/api/jobs/{id}/audio/{fmt}")
def audio(id: uuid.UUID, fmt: Literal["wav", "mp3"], download: bool = False):
    job = get_job(str(id))
    file = DATA / str(id) / f"audio.{fmt}"
    if job["status"] != "done" or not file.is_file():
        raise HTTPException(404, "Áudio indisponível.")
    name = "".join(c for c in job["title"] if c.isalnum() or c in " -_").strip()[:100] or "narracao"
    return FileResponse(file, media_type="audio/wav" if fmt=="wav" else "audio/mpeg", filename=f"{name}.{fmt}" if download else None)

@app.get("/favicon.ico")
def favicon():
    return FileResponse(STATIC / "favicon.ico", media_type="image/x-icon")

@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")

app.mount("/static", StaticFiles(directory=STATIC), name="static")
