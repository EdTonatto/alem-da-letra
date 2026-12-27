"""Local library for authorized single-video downloads; no credentials or bypass options."""
import importlib.metadata
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit, parse_qs

from fastapi import APIRouter, HTTPException, File, Form, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .paths import DATA
MEDIA = DATA / "media"
MAX_BYTES = 300 * 1024 * 1024
MAX_SECONDS = 720
TIMEOUT = 900
ACTIVE = {"queued", "running"}
router = APIRouter(prefix="/api/media")
lock = threading.RLock()
executor = ThreadPoolExecutor(max_workers=1)
cancellations = {}
VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


def canonical_url(value):
    """Discard tracking/query extras and forbid arbitrary URLs, playlists and host spoofing."""
    try:
        u = urlsplit(value.strip())
        if u.scheme != "https" or u.username or u.password or u.port not in (None, 443):
            raise ValueError()
        host = u.hostname
        if host == "youtu.be":
            vid = u.path.strip("/")
        elif host in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}:
            if u.path == "/watch":
                ids = parse_qs(u.query).get("v", [])
                vid = ids[0] if len(ids) == 1 else ""
            elif u.path.startswith("/shorts/"):
                vid = u.path[len("/shorts/"):].strip("/")
            else:
                vid = ""
        else:
            vid = ""
        if not VIDEO_ID.fullmatch(vid):
            raise ValueError()
        return f"https://www.youtube.com/watch?v={vid}"
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(400, "Informe um link HTTPS de um vídeo individual do YouTube.") from None


def directory(id):
    return MEDIA / str(uuid.UUID(str(id)))


def save(job):
    d = directory(job["id"])
    temp = d / "job.tmp"
    with lock:
        temp.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, d / "job.json")


def get(id):
    try:
        return json.loads((directory(id) / "job.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise HTTPException(404, "Download não encontrado.") from None


def jobs():
    with lock:
        rows = []
        for path in MEDIA.glob("*/job.json"):
            try:
                rows.append(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
        return sorted(rows, key=lambda p: p["created_at"], reverse=True)


def recover():
    for job in jobs():
        if job["status"] in ACTIVE:
            shutil.rmtree(directory(job["id"]) / "work", ignore_errors=True)
            job.update(status="error", message="Download interrompido. Inicie um novo download.")
            save(job)


def dependencies():
    def installed(distribution):
        try:
            importlib.metadata.version(distribution)
            return True
        except importlib.metadata.PackageNotFoundError:
            return False
    return {"yt_dlp": installed("yt-dlp"),
            "ejs": installed("yt-dlp-ejs"),
            "ffmpeg": bool(shutil.which("ffmpeg")), "ffprobe": bool(shutil.which("ffprobe")),
            "deno": bool(shutil.which("deno"))}


class DownloadRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048)
    format: Literal["mp4", "mp3"]
    quality: Literal["480", "720", "1080"] = "720"
    authorized: Literal[True]


def command(job):
    args = [sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-cache-dir",
            "--no-playlist", "--no-simulate", "--no-remote-components", "--js-runtimes", "deno",
            "--no-colors", "--no-warnings", "--newline", "--progress",
            "--progress-template", "download:PROGRESS:%(progress._percent_str)s",
            "--print", "before_dl:TITLE:%(title)j", "--socket-timeout", "20",
            "--retries", "2", "--fragment-retries", "2", "--max-filesize", "300M",
            "--match-filter", f"!is_live & duration > 0 & duration <= {MAX_SECONDS}",
            "-o", "media.%(ext)s"]
    if job["format"] == "mp3":
        args += ["-f", "bestaudio/best", "--extract-audio", "--audio-format", "mp3", "--audio-quality", "192K"]
    else:
        h = job["quality"]
        args += ["-f", f"bv[ext=mp4][vcodec^=avc1][height<={h}]+ba[ext=m4a]/b[ext=mp4][height<={h}]",
                 "--merge-output-format", "mp4", "--remux-video", "mp4"]
    return [*args, "--", job["url"]]


def stop_process(proc):
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=10)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.TimeoutExpired):
        pass
    if proc.poll() is None:
        proc.kill()


def worker(job, cancelled):
    d = directory(job["id"])
    work = d / "work"
    proc = None
    watcher = None
    finished = threading.Event()
    abort = []
    try:
        if cancelled.is_set():
            raise ValueError("Download cancelado.")
        work.mkdir()
        job.update(status="running", message="Consultando o vídeo…")
        save(job)
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        for key in ("OPENAI_API_KEY", "OPENAI_ADMIN_KEY", "HEYGEN_API_KEY", "HF_TOKEN", "HUGGING_FACE_HUB_TOKEN", "HF_HUB_TOKEN", "STUDIO_TOKEN"):
            env.pop(key, None)
        options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
        proc = subprocess.Popen(command(job), cwd=work, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                env=env, **options)

        def watch():
            started = time.monotonic()
            while not finished.wait(.4):
                try:
                    if cancelled.is_set():
                        abort.append("Download cancelado.")
                    elif time.monotonic() - started > TIMEOUT:
                        abort.append("Tempo limite de download excedido.")
                    elif sum(p.stat().st_size for p in work.iterdir() if p.is_file()) > 2 * MAX_BYTES:
                        abort.append("Download excedeu o limite de espaço temporário.")
                except OSError:
                    continue
                if abort:
                    stop_process(proc)
                    return
        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
        last_save = 0
        for line in proc.stdout:
            line = line.strip()
            if line.startswith("TITLE:"):
                try:
                    job["title"] = str(json.loads(line[6:]))[:180]
                    save(job)
                except ValueError:
                    pass
            elif line.startswith("PROGRESS:"):
                match = re.search(r"(\d+(?:\.\d+)?)%", line)
                if match and time.monotonic()-last_save > .5:
                    job.update(progress=min(99, float(match.group(1))), message="Baixando e preparando arquivo…")
                    save(job)
                    last_save = time.monotonic()
        code = proc.wait()
        finished.set()
        watcher.join()
        if cancelled.is_set():
            raise ValueError("Download cancelado.")
        if abort:
            raise ValueError(abort[0])
        output = work / ("media." + job["format"])
        if code or not output.is_file() or not output.stat().st_size:
            raise ValueError("Não foi possível baixar o vídeo. Confira o link, a disponibilidade, a autorização e as dependências; atualize o downloader se necessário. Vídeos ao vivo e acima de 12 minutos não são aceitos.")
        if output.stat().st_size > MAX_BYTES:
            raise ValueError("O arquivo resultante excede 300 MB.")
        with lock:
            if cancelled.is_set():
                raise ValueError("Download cancelado.")
            size = output.stat().st_size
            output.replace(d / output.name)
            job.update(status="done", progress=100, size=size, message="Arquivo pronto.")
            save(job)
    except Exception as exc:
        # Keep messages generic for unexpected errors, never expose tool output or local paths.
        message = str(exc) if isinstance(exc, ValueError) else "Falha local no download. Confira as dependências."
        job.update(status="cancelled" if cancelled.is_set() else "error", message=message)
        save(job)
    finally:
        finished.set()
        if proc is not None:
            stop_process(proc)
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            if proc.stdout:
                proc.stdout.close()
        if watcher is not None:
            watcher.join(timeout=12)
        shutil.rmtree(work, ignore_errors=True)
        with lock:
            cancellations.pop(job["id"], None)


def ready_file(id):
    job = get(id)
    if job["status"] != "done":
        raise HTTPException(409, "Arquivo ainda não está pronto.")
    fmt = job["format"]
    if fmt not in {"mp4", "mp3"}:
        raise HTTPException(404, "Formato indisponível.")
    path = directory(id) / ("media." + fmt)
    if not path.is_file():
        raise HTTPException(404, "Arquivo indisponível.")
    return job, path


def copy_for_project(id, target_dir, key):
    """Copy by verified library ID while holding the deletion lock."""
    with lock:
        job, path = ready_file(id)
        clip = key + ".clip.mp4" if job["format"] == "mp4" else None
        if path.stat().st_size > MAX_BYTES:
            raise HTTPException(413, "Arquivo excede 300 MB.")
        shutil.copyfile(path, target_dir / (clip or key + ".upload"))
        return job["title"] + "." + job["format"], clip


@router.get("/status")
def status():
    checks = dependencies()
    return {"ready": all(checks.values()), "dependencies": checks}


@router.get("/jobs")
def list_downloads():
    return jobs()


@router.post("/import", status_code=201)
def import_local(file: UploadFile=File(...), authorized: bool=Form(False)):
    """Only ingest user-supplied bytes; never resolve or retrieve an external URL."""
    if not authorized:raise HTTPException(400,"Confirme a autorização de uso do arquivo.")
    fmt=Path(file.filename or "").suffix.lower().lstrip(".")
    if fmt not in ("mp3","mp4"):raise HTTPException(400,"Importe um arquivo MP3 ou MP4.")
    id=str(uuid.uuid4());d=directory(id);d.mkdir(parents=True)
    output=d/("media."+fmt)
    try:
        total=0
        with output.open("wb") as dest:
            while chunk:=file.file.read(1024*1024):
                total+=len(chunk)
                if total>MAX_BYTES:raise HTTPException(413,"Arquivo excede 300 MB.")
                dest.write(chunk)
        if not total:raise HTTPException(400,"Arquivo vazio.")
        probe=subprocess.run(["ffprobe","-v","error","-protocol_whitelist","file,pipe","-f","mp3" if fmt=="mp3" else "mov","-show_entries","stream=codec_type:format=duration,format_name","-of","json",str(output)],
                             capture_output=True,text=True,timeout=30,check=True)
        info=json.loads(probe.stdout)
        streams={x.get("codec_type") for x in info.get("streams",[])}
        names=info.get("format",{}).get("format_name","").split(",")
        duration=float(info.get("format",{}).get("duration",0))
        if not 0<duration<=MAX_SECONDS or "audio" not in streams or (fmt=="mp4" and ("video" not in streams or "mp4" not in names)) or (fmt=="mp3" and "mp3" not in names):
            raise HTTPException(400,"Arquivo incompatível ou acima de 12 minutos.")
        job=dict(id=id,url=None,format=fmt,quality="local",title=Path(file.filename or "Mídia").stem[:180],
                 created_at=datetime.now(timezone.utc).isoformat(),status="done",progress=100,size=total,message="Arquivo local importado.",source="local")
        save(job);return job
    except HTTPException:
        shutil.rmtree(d,ignore_errors=True);raise
    except (OSError,ValueError,subprocess.SubprocessError):
        shutil.rmtree(d,ignore_errors=True);raise HTTPException(400,"Não foi possível validar o arquivo. Confira o formato e FFprobe.") from None
    finally:file.file.close()


@router.post("/jobs", status_code=202)
def create(req: DownloadRequest):
    return create_download(req)

def create_download(req: DownloadRequest, job_id=None):
    url = canonical_url(req.url)
    if req.authorized is not True:
        raise HTTPException(400, "Confirme a autorização do download.")
    if not status()["ready"]:
        raise HTTPException(409, "Execute instalar_downloads.bat e reinicie o Studio.")
    with lock:
        if any(j["status"] in ACTIVE for j in jobs()):
            raise HTTPException(409, "Aguarde ou cancele o download atual.")
        id = str(uuid.UUID(str(job_id))) if job_id else str(uuid.uuid4())
        if (directory(id) / "job.json").exists():
            return get(id)
        directory(id).mkdir(parents=True)
        job = dict(id=id, url=url, format=req.format, quality=req.quality, title="Vídeo do YouTube",
                   created_at=datetime.now(timezone.utc).isoformat(), status="queued", progress=0, message="Na fila…")
        save(job)
        event = threading.Event()
        cancellations[id] = event
        executor.submit(worker, job, event)
        return job


@router.post("/jobs/{id}/cancel")
def cancel(id: uuid.UUID):
    with lock:
        job = get(id)
        event = cancellations.get(str(id))
        if job["status"] not in ACTIVE or event is None:
            raise HTTPException(409, "Download não está ativo.")
        event.set()
        return {"status": "cancelling"}


@router.delete("/jobs/{id}")
def delete(id: uuid.UUID):
    with lock:
        job = get(id)
        if job["status"] in ACTIVE or str(id) in cancellations:
            raise HTTPException(409, "Aguarde o download terminar.")
        shutil.rmtree(directory(id))
        return {"deleted": True}


@router.get("/jobs/{id}/file")
def file(id: uuid.UUID):
    with lock:
        job, path = ready_file(id)
        safe_title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", job["title"]).strip(" .")[:150] or "video"
        return FileResponse(path, media_type="video/mp4" if job["format"] == "mp4" else "audio/mpeg",
                            filename=safe_title+"."+job["format"])
