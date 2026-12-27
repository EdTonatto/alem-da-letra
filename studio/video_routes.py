import json
import tempfile
import os
import shutil
import threading
import time
import logging
import uuid
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal
from datetime import datetime, timezone
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from . import video, cinematic, sample, retention, media_routes, kanban_routes, usage as usage_tracker
from .diagnostics import describe

router = APIRouter(prefix="/api/video")
from .paths import ROOT, DATA
PROJECTS = DATA / "videos"
executor = ThreadPoolExecutor(max_workers=1)
lock = threading.Lock()
# Windows may deny read/replace while another thread has the file open.
# Keep every project JSON read and write under the same lock.
storage_lock = threading.RLock()
logger = logging.getLogger('uvicorn.error')
BUSY = {"queued", "analyzing", "rendering"}
MAX_FILE = 300 * 1024 * 1024
MAX_IMAGE = 20 * 1024 * 1024

def folder(id):
    return PROJECTS / str(id)

def retry_file(operation):
    # A scanner, sync service, or other OS-level handle can still briefly deny access.
    for delay in (.05, .1, .2, .4, .8, 1.0, None):
        try:
            return operation()
        except PermissionError:
            if delay is None:
                raise
            time.sleep(delay)

def save(p):
    d = folder(p["id"])
    target = d / "project.json"
    tmp = d / ("project-" + uuid.uuid4().hex + ".tmp")
    with storage_lock:
        p["revision"] = int(p.get("revision", 0)) + 1
        payload = json.dumps(p, ensure_ascii=False, indent=2)
        try:
            retry_file(lambda: tmp.write_text(payload, encoding="utf-8"))
            retry_file(lambda: tmp.replace(target))
        finally:
            # A failed write must not destroy the previous valid project.json.
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                logger.warning("Não foi possível remover um arquivo temporário de projeto.")

def read_project(path):
    with storage_lock:
        try:
            return json.loads(retry_file(lambda: path.read_text(encoding="utf-8")))
        except FileNotFoundError as exc:
            raise HTTPException(404, "Projeto não encontrado.") from exc
        except PermissionError as exc:
            raise HTTPException(503, "Arquivo do projeto temporariamente bloqueado pelo Windows. Aguarde e atualize o andamento.") from exc
        except (OSError, ValueError) as exc:
            logger.exception("Falha ao ler o projeto local.")
            raise HTTPException(503, "Não foi possível ler o projeto local. Verifique o arquivo project.json e o console.") from exc

def load(id):
    return read_project(folder(id) / "project.json")


def check_revision(p, revision):
    if revision is not None and revision != p.get("revision", 0):
        raise HTTPException(409, "Este projeto foi alterado em outra janela ou dispositivo. Reabra o projeto antes de salvar ou renderizar.")


def all_projects(strict=True):
    if not PROJECTS.exists():
        return []
    result = []
    with storage_lock:
        for path in PROJECTS.glob("*/project.json"):
            try:
                result.append(read_project(path))
            except HTTPException as exc:
                if exc.status_code == 404:
                    continue
                # Do not assume there is no active job when a project cannot be read:
                # POST requests must not accidentally trigger duplicate paid work.
                if strict:
                    raise
                logger.warning("Projeto não pôde ser recuperado no início do Studio: %s", path.parent.name)
    return sorted(result, key=lambda p: p["created_at"], reverse=True)

def recover():
    for p in all_projects(strict=False):
        if p["status"] in BUSY:
            try:
                if p.pop("framing_in_progress",False) and p.get("timeline"):
                    p.update(status="ready",message="Análise visual interrompida. Revise o enquadramento; confira o uso antes de tentar novamente.")
                    save(p)
                    continue
                p.update(failure_phase="render" if p["status"] == "rendering" else "prepare",
                         status="error", message="Studio encerrado durante o trabalho. Verifique o uso da API antes de repetir.")
                save(p)
            except OSError:
                logger.exception("Não foi possível recuperar um projeto interrompido.")

def copy_upload(upload, destination, limit=MAX_FILE):
    total = 0
    try:
        with destination.open("wb") as f:
            while chunk := upload.file.read(1024 * 1024):
                total += len(chunk)
                if total > limit:
                    raise HTTPException(413, f"Um arquivo excede {limit // 1024 // 1024} MB.")
                f.write(chunk)
        if not total:
            raise HTTPException(400, "Arquivo vazio.")
    finally:
        upload.file.close()

def update(p, status, message):
    # A new edit or render invalidates publication approval, but keeps its metadata.
    if status != "done" and p.get("publication"):
        p["publication"]["ready_at"] = None
    p.update(status=status, message=message)
    save(p)

def phase(p, status, message):
    p["last_stage"] = message
    update(p, status, message)

def report_failure(p, exc, fallback_stage, failure_phase):
    info = describe(exc, p.get("last_stage") or fallback_stage)
    logger.error("%s", info["log"])
    p["diagnostic"] = {key: value for key, value in info.items() if key != "log"}
    p["failure_phase"] = failure_phase
    try:
        retry_file(lambda: (folder(p["id"]) / "diagnostico.txt").write_text(info["log"] + "\n", encoding="utf-8"))
    except OSError:
        logger.warning("Não foi possível salvar o arquivo de diagnóstico; consulte o console.")
    try:
        update(p, "error", info["details"])
    except OSError:
        logger.exception("Não foi possível salvar o estado de erro do projeto.")

def prepared_duration(d, name, clip=None):
    original, normalized = d / (name + ".upload"), d / (name + ".wav")
    if clip and not normalized.is_file():
        temp = d / (name + ".normalize.tmp.wav")
        try:
            duration = video.normalize(clip, temp.name, d, clip=True)
            temp.replace(normalized)
            return duration
        finally:
            temp.unlink(missing_ok=True)
    if original.is_file():
        length = video.normalize(original.name, normalized.name, d)
        original.unlink(missing_ok=True)
        return length
    if not normalized.is_file():
        raise FileNotFoundError(f"Não foi encontrado o áudio de {name}. Importe novamente o arquivo.")
    # Retry uses the immutable normalized files instead of requiring deleted uploads.
    with wave.open(str(normalized), "rb") as f:
        length = f.getnframes() / f.getframerate()
        if not .1 <= length <= video.MAX_SECONDS or f.getframerate() != 48000 or f.getnchannels() != 2:
            raise ValueError(f"Áudio normalizado de {name} inválido. Importe novamente o arquivo.")
    return length

def pending_assembly(p):
    """An automatic project cannot be edited/rendered from a provisional track."""
    return bool(p.get("automatic")) and (
        p["status"] in {"queued", "analyzing"}
        or (p["status"] == "error" and p.get("failure_phase") != "render")
        or not p.get("timeline")
    )

def planned_preview(p):
    # Legacy projects may have adaptive timing or no planned_slots.
    if not p.get("automatic"):
        return [], None, False
    try:
        script_format = p.get("script_format", "timestamped")
        slots, strict = video.script_schedule(p.get("script", ""), script_format)
        return (slots if script_format == "detailed" else slots or p.get("planned_slots", [])), None, strict
    except ValueError as exc:
        return [], str(exc), False

def project_details(p):
    preview, issue, strict = planned_preview(p)
    changed = bool(preview and (p.get("timing_mode") != "fixed" or p.get("planned_slots") != preview
                                or bool(p.get("keep_narration_windows")) != strict))
    needs_new_plan = bool(p.get("automatic")) and (not p.get("edl_candidate") or changed)
    update_available = bool(not p.get("manual_timing_override") and strict and changed and not issue and p.get("timeline") and
                            not pending_assembly(p) and p["status"] not in BUSY)
    return dict(p, video_renderer=p.get("video_renderer","classic"),
                cinematic_settings=cinematic.settings(p).model_dump(), music_loud_volume=p.get("music_loud_volume",.95),
                caption_settings=video.CaptionSettings.model_validate(p.get("caption_settings") or {}).model_dump(),
                music_fade_seconds=p.get("music_fade_seconds", video.DEFAULT_MUSIC_FADE),
                music_bed_mode=p.get("music_bed_mode", video.DEFAULT_MUSIC_BED_MODE),
                scene_fade_seconds=p.get("scene_fade_seconds", video.DEFAULT_SCENE_FADE),
                scene_zoom_percent=p.get("scene_zoom_percent", video.DEFAULT_SCENE_ZOOM),
                scene_images=p.get("scene_images", {}),
                scene_framing=p.get("scene_framing", {}), framing_mode=p.get("framing_mode","center"),
                use_music_clips=bool(p.get("use_music_clips")),
                background_priority=video.background_priority(p),
                keep_narration_windows=bool(p.get("keep_narration_windows")),
                caption_schedule_update_available=update_available,
                visual_scenes=video.visual_scenes(p["timeline"], p.get("keep_narration_windows", False)) if p.get("timeline") and not pending_assembly(p) else [],
                pending_assembly=pending_assembly(p), schedule_preview=preview, schedule_error=issue,
                retry_needs_confirmation=needs_new_plan,
                has_transcription=(folder(p["id"]) / "transcription.json").is_file())

def enforce_script_schedule(p):
    """Explicit output timestamps win over adaptive mode. Never invent source cuts."""
    slots, issue, strict = planned_preview(p)
    if issue:
        raise ValueError(issue)
    if slots:
        if any(s.get("music_track") and s["music_track"] not in {t["id"] for t in video.project_music_tracks(p)} for s in slots):
            raise ValueError("O roteiro referencia uma faixa musical que não foi enviada.")
        changed = (p.get("timing_mode") != "fixed" or p.get("planned_slots") != slots or
                   bool(p.get("keep_narration_windows")) != strict)
        p.update(timing_mode="fixed", planned_slots=slots, keep_narration_windows=strict)
        return changed
    if p.get("script_format") == "detailed":
        changed = bool(p.get("planned_slots")) or not p.get("keep_narration_windows")
        p.update(planned_slots=[], keep_narration_windows=True)
        return changed
    return False

def prepare(p, automatic):
    d = folder(p["id"])
    try:
        if automatic:
            phase(p, "analyzing", "Interpretando os horários do roteiro…")
            if enforce_script_schedule(p):
                # Old adaptive candidates may not respect the fixed output schedule.
                p.pop("edl_candidate", None)
            # Never show or persist a fake, narration-only assembly.
            p.pop("timeline", None)
            p.pop("manual_source_slots", None)
            p.pop("duration", None)
            save(p)
        durations = {}
        sources = [(video.music_key(t["id"]), "música" if t["id"] == "A" and len(video.project_music_tracks(p)) == 1 else f"música {t['id']}") for t in video.project_music_tracks(p)]
        sources.append(("narration", "narração"))
        for name, label in sources:
            phase(p, "analyzing", f"Preparando áudio de {label}…")
            clip = next((t.get("clip") for t in video.project_music_tracks(p) if video.music_key(t["id"]) == name), None)
            durations[name] = prepared_duration(d, name, clip) if clip else prepared_duration(d, name)
        p["durations"] = durations
        save(p)
        if automatic:
            phase(p, "analyzing", "Conferindo cortes de origem explícitos…")
            video.validate_requested_sources(p.get("planned_slots", []), durations, p.get("allow_voice_speed", False))
            transcription = video.read_transcript(d / "transcription.json") or {}
            if p.get("edl_candidate"):
                phase(p, "analyzing", "Revalidando plano GPT já salvo (sem nova chamada à API)…")
                value = p["edl_candidate"]
            else:
                phase(p, "analyzing", "Preparando a transcrição local…")
                transcription = video.analyze(d, p, lambda msg: phase(p, "analyzing", msg))
                # Set the marker before sending the request. An interrupted connection
                # does not prove the provider did not process the request.
                p["openai_attempted"] = True
                phase(p, "analyzing", "GPT está buscando o refrão para a abertura e montando a timeline…" if video.musical_hook(p) else "GPT está interpretando o roteiro e preparando a timeline…")
                value, usage = video.plan(p, transcription, os.getenv("OPENAI_API_KEY", "").strip())
                usage_tracker.record_openai_usage(p, usage)
                p["usage"] = usage
                p["edl_candidate"] = value
                save(p)
            fixed_slots = p.get("planned_slots", []) if p.get("timing_mode") == "fixed" else []
            if fixed_slots and "windows" in value:
                phase(p, "analyzing", "Montando os cortes de cada bloco e seus horários de saída…")
                value = video.compile_fixed_plan(value, fixed_slots, p.get("keep_narration_windows", False))
                p["edl_candidate"] = value
                save(p)
            phase(p, "analyzing", "Validando cortes, horários e legendas da EDL…")
            t, duration = video.validate_timeline(value, durations,
                slots=p.get("planned_slots") if p.get("timing_mode") == "fixed" else None,
                allow_voice_speed=p.get("allow_voice_speed", False), require_explicit=True,
                keep_narration_windows=p.get("keep_narration_windows", False))
            if p.get("video_type")=="sample" and {s.music_track for s in t.segments if s.type=="music"}!={"A","B"}:
                raise ValueError("A montagem de Samples precisa de pelo menos uma audição exclusiva de cada faixa A e B. Revise o plano retornado.")
            video.validate_musical_hook(p, t)
            sample.validate_retention_timeline(p,t,cinematic.settings(p).retention)
            video.review_music_captions(t, transcription, p.get("music_language", "auto"))
            p["timeline"] = t.model_dump()
            p.pop("edl_candidate", None)
            p["duration"] = duration
        else:
            p["duration"] = min(durations["narration"], 300)
            p["timeline"] = {"segments": [{"type": "narration", "start": 0, "end": p["duration"], "music_start": 0, "captions": []}],
                             "notes": "Edição manual inicial: os intervalos devem ser definidos manualmente no JSON."}
        p.pop("diagnostic", None)
        p.pop("failure_phase", None)
        if p.get("framing_mode")=="smart":
            analyze_visual(p)
        else:
            phase(p, "ready", "Timeline pronta para revisar.")
    except Exception as exc:
        report_failure(p, exc, "Preparação", "prepare")

def render_job(p):
    try:
        phase(p, "rendering", "Preparando renderização local…")
        duration = video.render(folder(p["id"]), p, p["timeline"], lambda msg: phase(p, "rendering", msg))
        p["duration"] = duration
        p.pop("diagnostic", None)
        p.pop("failure_phase", None)
        phase(p, "done", "Vídeo pronto! Veja e baixe o resultado." + (" " + p["caption_alignment_warning"] if p.get("caption_alignment_warning") else ""))
    except Exception as exc:
        report_failure(p, exc, "Renderização", "render")


@router.get("/status")
def status():
    import importlib.util
    try:
        video.get_ffmpeg()
        ffmpeg = True
    except Exception:
        ffmpeg = False
    return {"configured": bool(os.getenv("OPENAI_API_KEY", "").strip()), "model": video.MODEL,
            "whisper": importlib.util.find_spec("faster_whisper") is not None, "ffmpeg": ffmpeg}

@router.get("/projects")
def projects():
    return [{k: p.get(k) for k in ("id", "title", "artist", "status", "created_at", "duration", "video_type")} for p in [p for p in all_projects() if p.get("video_type") not in {"quiz","ranking"}][:200]]

@router.get("/projects/{id}")
def details(id: uuid.UUID):
    return project_details(load(id))

@router.post("/projects", status_code=202)
def create(
    video_type: Literal["meaning","sample"] = Form("meaning"),
    sample_metadata: str = Form("",max_length=3000),
    title: str = Form(..., min_length=1, max_length=100),
    artist: str = Form(..., min_length=1, max_length=100),
    script: str = Form("", max_length=30000),
    music_language: str = Form("auto"),
    script_format: Literal["timestamped", "detailed"] = Form("timestamped"),
    automatic: bool = Form(True),
    confirm_usage: bool = Form(False),
    timing_mode: str = Form("fixed"),
    allow_voice_speed: bool = Form(False),
    use_music_clips: bool = Form(True),
    background_priority: Literal["background","clip"] = Form("clip"),
    framing_mode: Literal["center","manual","smart"] = Form("center"),
    music: UploadFile | None = File(None),
    music_library_id: uuid.UUID | None = Form(None),
    extra_music: list[UploadFile] = File(default=[]),
    narration: UploadFile | None = File(None),
    narration_job: uuid.UUID | None = Form(None),
    background: UploadFile | None = File(None),
):
    metadata=None
    if video_type=="sample":
        if not automatic or script_format!="detailed":
            raise HTTPException(400,"Samples requer montagem GPT e roteiro detalhado.")
        if len(extra_music)!=1:
            raise HTTPException(400,"Samples requer exatamente duas faixas: A (hit) e B (original/comparação).")
        try:
            metadata=sample.SampleMetadata.model_validate_json(sample_metadata)
            if metadata.a.title!=title.strip() or metadata.a.artist!=artist.strip():
                raise ValueError("A identificação da faixa A não corresponde ao projeto.")
        except ValueError as exc:
            raise HTTPException(400,"Confira os metadados das duas músicas: "+str(exc)[:300]) from exc
    elif sample_metadata:
        raise HTTPException(400,"Metadados de sample exigem o modo Samples.")
    if bool(music) == bool(music_library_id):
        raise HTTPException(400, "Escolha um arquivo de música OU um download da biblioteca.")
    if len(extra_music) > len(video.MUSIC_TRACKS)-1:
        raise HTTPException(400, "Envie até quatro músicas por projeto (A–D).")
    if not title.strip() or not artist.strip():
        raise HTTPException(400, "Informe música e artista.")
    if music_language not in {"auto", "pt", "en", "es"}:
        raise HTTPException(400, "Idioma inválido.")
    if timing_mode not in {"fixed", "adaptive"}:
        raise HTTPException(400, "Modo de timing inválido.")
    slots, strict_caption_mode = [], False
    editorial = None
    sample_editorial = None
    if automatic:
        try:
            script_project = {"script": script, "script_format": script_format, "video_type": video_type}
            has_hook = video.musical_hook(script_project)
            editorial = retention.direction(script_project)
            sample_editorial = sample.retention_direction(script_project)
            if editorial and not has_hook:
                raise ValueError("Alta retenção requer FUNÇÃO: GANCHO MUSICAL no M01.")
            slots, strict_caption_mode = video.script_schedule(script, script_format)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if any(slot.get("music_track") and slot["music_track"] not in video.MUSIC_TRACKS[:1+len(extra_music)] for slot in slots):
            raise HTTPException(400, "O roteiro referencia uma faixa musical que não foi enviada.")
        if slots:
            timing_mode = "fixed"
    if bool(narration) == bool(narration_job):
        raise HTTPException(400, "Escolha um arquivo de narração OU uma narração do histórico.")
    if framing_mode=="smart" and (not confirm_usage or not os.getenv("OPENAI_API_KEY","").strip()):
        raise HTTPException(400,"Confirme o envio de quadros à OpenAI e configure a chave.")
    if automatic:
        if not confirm_usage or not script.strip():
            raise HTTPException(400, "Informe o roteiro e confirme o uso da API.")
        conf = status()
        if not conf["configured"] or not conf["whisper"]:
            raise HTTPException(400, "Configure a chave OpenAI e instale a transcrição local antes da análise automática.")
    with lock:
        if any(p["status"] in BUSY for p in all_projects()):
            raise HTTPException(409, "Aguarde o projeto atual terminar.")
        id = str(uuid.uuid4())
        d = folder(id)
        d.mkdir(parents=True)
        try:
            music_tracks = []
            for track, upload in zip(video.MUSIC_TRACKS, [music, *extra_music]):
                if track == "A" and music_library_id:
                    name, clip = media_routes.copy_for_project(music_library_id, d, video.music_key(track))
                    entry = {"id":track, "name":name[:180], "language":music_language}
                    if clip:
                        entry["clip"] = clip
                    music_tracks.append(entry)
                    continue
                if not upload or not upload.filename:
                    raise HTTPException(400, f"Informe o arquivo da música {track}.")
                # Filename is metadata only; all disk paths are derived from known track IDs.
                name = upload.filename.replace("\\", "/").rsplit("/", 1)[-1][:180]
                suffix = Path(name).suffix.lower()
                if (upload.content_type or "").startswith("video/") and suffix not in video.VIDEO_SUFFIXES:
                    raise HTTPException(400, "Videoclipe não suportado. Envie MP4, MOV, WebM, MKV ou M4V.")
                clip = video.music_key(track) + ".clip" + suffix if suffix in video.VIDEO_SUFFIXES else None
                copy_upload(upload, d / (clip or video.music_key(track) + ".upload"))
                entry = {"id":track, "name":name, "language":music_language if track=="A" else "auto"}
                if clip:
                    entry["clip"] = clip
                music_tracks.append(entry)
            if narration:
                copy_upload(narration, d / "narration.upload")
            else:
                source = DATA / str(narration_job) / "audio.wav"
                if not source.is_file():
                    raise HTTPException(400, "Narração do histórico indisponível.")
                shutil.copyfile(source, d / "narration.upload")
            bg = None
            if background and background.filename:
                suffix = Path(background.filename).suffix.lower()
                if suffix not in {".png", ".jpg", ".jpeg", ".webp", ".mp4", ".mov", ".webm", ".mkv"}:
                    raise HTTPException(400, "Fundo não suportado. Envie PNG, JPG, WebP ou vídeo MP4/MOV/WebM/MKV.")
                bg = "background" + suffix
                copy_upload(background, d / bg)
            p = dict(id=id, title=title.strip(), artist=artist.strip(), script=script.strip(), script_format=script_format, music_language=music_language, music_tracks=music_tracks,
                     model=video.MODEL, background=bg, background_priority=video.background_priority({"background":bg}, background_priority), framing_mode=framing_mode, use_music_clips=use_music_clips and any(t.get("clip") for t in music_tracks), music_volume=.025, music_fade_seconds=video.DEFAULT_MUSIC_FADE, music_bed_mode=video.DEFAULT_MUSIC_BED_MODE, automatic=automatic,
                     timing_mode=timing_mode if automatic else "adaptive", planned_slots=slots, keep_narration_windows=strict_caption_mode,
                     allow_voice_speed=allow_voice_speed,
                     created_at=datetime.now(timezone.utc).isoformat(), status="queued", message="Na fila…")
            if editorial:
                p.update(video_renderer="cinematic", cinematic_settings={"retention":True,"hook_text":editorial["hook"]})
            if metadata:
                p.update(video_type="sample",sample_metadata=metadata.model_dump(),video_renderer="cinematic",
                         cinematic_settings={"theme":"cinematic","dim":60,"blur":8,"visualizer":80,"dynamic":False,
                                             **({"retention":True,"hook_text":sample_editorial["hook"]} if sample_editorial else {})},
                         caption_settings={"mode":"karaoke","music_mode":"classic","position":"bottom"})
            save(p)
            executor.submit(prepare, p, automatic)
            return p
        except Exception:
            shutil.rmtree(d, ignore_errors=True)
            raise

class RetryRequest(BaseModel):
    confirm_usage: bool = False
    fresh_plan: bool = False
    script: str | None = Field(None, max_length=30000)
    script_format: Literal["timestamped", "detailed"] | None = None

@router.post("/projects/{id}/retry", status_code=202)
def retry_preparation(id: uuid.UUID, req: RetryRequest):
    with lock:
        p = load(id)
        upgrading = req.fresh_plan and project_details(p)["caption_schedule_update_available"]
        if upgrading and not req.confirm_usage:
            raise HTTPException(400, "Confirme a nova chamada ao GPT para atualizar a montagem.")
        if not upgrading and (p["status"] != "error" or p.get("failure_phase") == "render"):
            raise HTTPException(409, "Somente uma preparação que falhou ou um roteiro antigo pode ser retomado.")
        if any(item["status"] in BUSY for item in all_projects()):
            raise HTTPException(409, "Aguarde o projeto atual terminar.")
        if p.get("automatic"):
            previous_script = (p.get("script"), p.get("script_format"))
            if req.fresh_plan:
                p.pop("edl_candidate", None)
            if req.script is not None and req.script.strip() != p.get("script","").strip():
                if not req.script.strip():
                    raise HTTPException(400, "Informe o roteiro antes de retomar.")
                p.update(script=req.script.strip(), planned_slots=[], keep_narration_windows=False)
                p.pop("edl_candidate", None)
            if req.script_format is not None and req.script_format != p.get("script_format", "timestamped"):
                p.update(script_format=req.script_format, planned_slots=[], keep_narration_windows=False)
                p.pop("edl_candidate", None)
            try:
                has_hook = video.musical_hook(p)
                editorial = retention.direction(p)
                sample_editorial = sample.retention_direction(p)
                if editorial and not has_hook:
                    raise ValueError("Alta retenção requer FUNÇÃO: GANCHO MUSICAL no M01.")
                changed = enforce_script_schedule(p)
                if (editorial or sample_editorial) and previous_script != (p.get("script"), p.get("script_format")):
                    p["video_renderer"] = "cinematic"
                    p["cinematic_settings"] = dict(p.get("cinematic_settings") or {}, retention=True, hook_text=(editorial or sample_editorial)["hook"])
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
            if changed:
                p.pop("edl_candidate", None)
            # Reuse the currently configured model for a new API request.
            if not p.get("edl_candidate"):
                p["model"] = video.MODEL
        if p.get("automatic") and not p.get("edl_candidate"):
            if not req.confirm_usage:
                raise HTTPException(400, "Confirme uma possível chamada OpenAI antes de retomar.")
            if not os.getenv("OPENAI_API_KEY", "").strip():
                raise HTTPException(400, "Configure sua chave OpenAI antes de retomar.")
            if video.read_transcript(folder(id) / "transcription.json") is None and not status()["whisper"]:
                raise HTTPException(400, "Instale a transcrição local antes de retomar.")
        p.pop("diagnostic", None)
        p.pop("failure_phase", None)
        phase(p, "queued", "Retomando preparação com os arquivos já salvos…")
        executor.submit(prepare, p, bool(p.get("automatic")))
        return p

def scene_project(id, scene_key):
    p = load(id)
    if p["status"] in BUSY or pending_assembly(p) or not p.get("timeline"):
        raise HTTPException(409, "Aguarde a timeline validada antes de escolher as imagens.")
    if scene_key not in {s["key"] for s in video.visual_scenes(p["timeline"], p.get("keep_narration_windows", False))}:
        raise HTTPException(409, "O trecho mudou. Salve a timeline e selecione a imagem novamente.")
    return p


def remove_old_scene_file(d, p, name):
    if name and video.SCENE_IMAGE_NAME.fullmatch(name) and name not in p.get("scene_images", {}).values():
        try:
            (d / name).unlink(missing_ok=True)
        except OSError:
            logger.warning("Imagem antiga temporariamente bloqueada; mantida no disco.")


@router.post("/projects/{id}/scene-images")
def upload_scene_image(id: uuid.UUID, scene_key: str = Form(..., max_length=80), image: UploadFile = File(...)):
    suffix = Path(image.filename or "").suffix.lower()
    if suffix not in video.IMAGE_SUFFIXES:
        raise HTTPException(400, "Envie uma imagem PNG, JPG ou WebP.")
    with lock:
        p = scene_project(id, scene_key)
        d = folder(id)
        name = "scene-" + uuid.uuid4().hex + ".jpg"
        source = d / ("upload-" + uuid.uuid4().hex + suffix)
        old = p.get("scene_images", {}).get(scene_key)
        try:
            copy_upload(image, source, MAX_IMAGE)
            try:
                video.normalize_scene_image(source.name, name, d)
            except ValueError as exc:
                raise HTTPException(400, "Não foi possível abrir a imagem. Confira o formato. " + str(exc)[:300]) from exc
            p.setdefault("scene_images", {})[scene_key] = name
            update(p, "ready", "Imagem salva. Renderize o vídeo para aplicar os fundos.")
        except Exception:
            (d / name).unlink(missing_ok=True)
            raise
        finally:
            source.unlink(missing_ok=True)
        remove_old_scene_file(d, p, old)
        return project_details(p)


@router.delete("/projects/{id}/scene-images/{scene_key}")
def delete_scene_image(id: uuid.UUID, scene_key: str):
    with lock:
        p = scene_project(id, scene_key)
        old = p.setdefault("scene_images", {}).pop(scene_key, None)
        update(p, "ready", "Imagem removida. O fundo padrão será usado neste trecho.")
        remove_old_scene_file(folder(id), p, old)
        return project_details(p)


def analyze_visual(p):
    """Paid visual planning is isolated from the audio timeline. Failure keeps it editable."""
    p["framing_in_progress"]=True
    p["framing_mode"]="smart"
    phase(p,"analyzing","GPT: analisando quadros dos videoclipes para o recorte 9:16…")
    message="Timeline pronta para revisar."
    try:
        result, usage=video.suggest_framing(folder(p["id"]),p,os.getenv("OPENAI_API_KEY","").strip())
        if usage is not None:
            usage_tracker.record_openai_usage(p,usage)
        p["scene_framing"]={**p.get("scene_framing",{}),**result}
        message=(f"Enquadramento inteligente salvo em {len(result)} trecho(s). Revise os demais manualmente." if result
                 else "Nenhum quadro de vídeo utilizável para análise visual. Ajuste manualmente.")
    except Exception as exc:
        logger.warning("Análise visual não concluída (%s); timeline mantida.",type(exc).__name__)
        message="Análise visual não concluída. Timeline preservada; ajuste manualmente ou confirme outra tentativa após verificar o uso da API."
    finally:
        p.pop("framing_in_progress",None)
        phase(p,"ready",message)


class VisualRequest(BaseModel):
    confirm_usage: bool = False


@router.post("/projects/{id}/framing/analyze",status_code=202)
def analyze_framing(id: uuid.UUID, req: VisualRequest):
    with lock:
        p=load(id)
        if any(item["status"] in BUSY for item in all_projects()) or pending_assembly(p) or not p.get("timeline"):
            raise HTTPException(409,"Aguarde a timeline validada.")
        if not req.confirm_usage or not os.getenv("OPENAI_API_KEY","").strip():
            raise HTTPException(400,"Configure a chave OpenAI e confirme o envio de quadros.")
        if not video.video_scene_runs(folder(id),p):
            raise HTTPException(400,"Nenhum trecho usa um vídeo de fundo.")
        p["framing_in_progress"]=True
        phase(p,"analyzing","Preparando quadros para análise visual…")
        executor.submit(analyze_visual,p)
        return p


@router.get("/projects/{id}/framing/preview")
def framing_preview(id: uuid.UUID, scene_key: str, x: float = .5, y: float = .5, end: bool = False):
    p=load(id)
    if not p.get("timeline") or p["status"] in BUSY:
        raise HTTPException(409,"Aguarde a timeline.")
    if not 0<=x<=1 or not 0<=y<=1:raise HTTPException(400,"Enquadramento inválido.")
    runs=[r for r in video.video_scene_runs(folder(id),p) if r["scene_key"]==scene_key]
    if not runs:raise HTTPException(404,"Nenhum vídeo neste trecho.")
    try:
        frame=video.sample_run(folder(id),runs[-1] if end else runs[0],.85 if end else .15,
                              {"x_start":x,"y_start":y,"x_end":x,"y_end":y})
        if not frame:raise ValueError("Quadro ausente.")
        return Response(frame,media_type="image/jpeg")
    except (ValueError,OSError) as exc:
        raise HTTPException(400,"Não foi possível extrair a prévia local.") from exc


def save_framing_settings(p,req,timeline):
    mode=req.framing_mode
    if mode is not None:p["framing_mode"]=mode
    value=req.scene_framing if req.scene_framing is not None else p.get("scene_framing",{})
    keys={s["key"] for s in video.visual_scenes(timeline,p.get("keep_narration_windows",False))}
    p["scene_framing"]={k:video.checked_framing(v) for k,v in value.items() if k in keys}


class RenderRequest(BaseModel):
    revision: int | None = Field(None, ge=0)
    video_renderer: Literal["classic","cinematic"] | None = None
    cinematic_settings: cinematic.CinematicSettings | None = None
    music_loud_volume: float | None = Field(None, ge=0, le=1)
    timeline: video.Timeline
    caption_settings: video.CaptionSettings | None = None
    music_volume: float = Field(.025, ge=0, le=.5)
    music_fade_seconds: float | None = Field(None, ge=0, le=video.MAX_MUSIC_FADE)
    music_bed_mode: Literal["continuous", "manual"] | None = None
    use_music_clips: bool | None = None
    background_priority: Literal["background","clip"] | None = None
    scene_fade_seconds: float | None = Field(None, ge=0, le=video.MAX_SCENE_FADE)
    scene_zoom_percent: float | None = Field(None, ge=0, le=video.MAX_SCENE_ZOOM)
    framing_mode: Literal["center","manual","smart"] | None = None
    scene_framing: dict[str,dict] | None = Field(None,max_length=240)

class ReviewRequest(BaseModel):
    revision: int | None = Field(None, ge=0)
    video_renderer: Literal["classic","cinematic"] | None = None
    cinematic_settings: cinematic.CinematicSettings | None = None
    music_loud_volume: float | None = Field(None, ge=0, le=1)
    timeline: dict
    caption_settings: video.CaptionSettings | None = None
    manual_origins: list[int] | None = Field(None, max_length=120)
    source_shift: bool = False
    music_volume: float = Field(.025, ge=0, le=.5)
    music_fade_seconds: float | None = Field(None, ge=0, le=video.MAX_MUSIC_FADE)
    music_bed_mode: Literal["continuous", "manual"] | None = None
    use_music_clips: bool | None = None
    background_priority: Literal["background","clip"] | None = None
    scene_fade_seconds: float | None = Field(None, ge=0, le=video.MAX_SCENE_FADE)
    scene_zoom_percent: float | None = Field(None, ge=0, le=video.MAX_SCENE_ZOOM)
    framing_mode: Literal["center","manual","smart"] | None = None
    scene_framing: dict[str,dict] | None = Field(None,max_length=240)

def review_slots(p, overrides=None):
    """Keep fixed output windows; only waive explicit source anchors manually moved."""
    if p.get("timing_mode") != "fixed":
        return None
    overrides = p.get("manual_source_slots", []) if overrides is None else overrides
    return [{k: v for k, v in slot.items()
             if slot["start"] not in overrides or k not in ("source_start", "source_end")}
            for slot in p.get("planned_slots", [])]


def source_shift_overrides(p, timeline):
    original = video.Timeline.model_validate(p["timeline"])
    old, _ = video.validate_timeline(original.model_dump(), p["durations"],
        allow_voice_speed=p.get("allow_voice_speed", False),
        keep_narration_windows=p.get("keep_narration_windows", False),
        segment_limit=len(original.segments))
    if len(old.segments) != len(timeline.segments):
        raise ValueError("O ajuste de origem não pode adicionar ou remover trechos.")
    overrides = set(p.get("manual_source_slots", []))
    for before, after in zip(old.segments, timeline.segments):
        eps = .000002
        changed = abs(after.start - before.start) > eps or abs(after.end - before.end) > eps
        if (before.type != after.type or before.music_track != after.music_track or
                abs(before.output_start - after.output_start) > eps or
                abs(before.output_end - after.output_end) > eps or
                abs((before.end-before.start)-(after.end-after.start)) > eps or
                (after.type == "narration" and abs(before.music_start-after.music_start) > eps) or
                (after.type == "music" and changed and abs(after.music_start-after.start) > eps)):
            raise ValueError("O ajuste deve preservar a duração, os horários de saída e a faixa do trecho.")
        if changed:
            for slot in p.get("planned_slots", []):
                if (abs(slot["start"] - before.output_start) <= video.TIMING_EPSILON
                        and "source_start" in slot):
                    overrides.add(slot["start"])
    return sorted(overrides)


def remap_manual_edit(p, timeline, origins):
    """A visual trim/removal may shorten the script, but cannot invent a source cut."""
    old = video.Timeline.model_validate(p["timeline"])
    if (len(origins) != len(timeline.segments) or origins != sorted(set(origins)) or
            any(i < 0 or i >= len(old.segments) for i in origins)):
        raise ValueError("O vínculo dos trechos editados mudou. Reabra o projeto.")
    for new, index in zip(timeline.segments, origins):
        previous = old.segments[index]
        if (new.type != previous.type or new.music_track != previous.music_track or
                new.start < previous.start - .002 or new.end > previous.end + .002 or
                video.segment_duration(new) > video.segment_duration(previous) + .002):
            raise ValueError("O corte manual deve preservar o áudio e a faixa de origem do trecho selecionado.")
    keep = p.get("keep_narration_windows", False)
    old_scenes = video.visual_scenes(old, keep)
    new_scenes = video.visual_scenes(timeline, keep)
    previous_images = {(s["segment_index"], s["type"]): p.get("scene_images", {}).get(s["key"]) for s in old_scenes}
    result = {}
    for s in new_scenes:
        name = previous_images.get((origins[s["segment_index"]], s["type"]))
        if name:
            result[s["key"]] = name
    return result


def apply_review_options(p, req, timeline, duration):
    if p.get("video_type")=="sample":
        enabled=req.cinematic_settings.retention if req.cinematic_settings is not None else cinematic.settings(p).retention
        sample.validate_retention_timeline(p,timeline,enabled)
    if req.caption_settings is not None:
        p["caption_settings"] = req.caption_settings.model_dump()
    p.pop("caption_alignment_warning", None)
    p.update(timeline=timeline.model_dump(), duration=duration, music_volume=req.music_volume,
             music_fade_seconds=req.music_fade_seconds if req.music_fade_seconds is not None else p.get("music_fade_seconds", video.DEFAULT_MUSIC_FADE),
             music_bed_mode=req.music_bed_mode or p.get("music_bed_mode", video.DEFAULT_MUSIC_BED_MODE),
             background_priority=video.background_priority(p, req.background_priority),
             use_music_clips=(req.use_music_clips if req.use_music_clips is not None else bool(p.get("use_music_clips"))) and any(t.get("clip") for t in video.project_music_tracks(p)),
             scene_fade_seconds=req.scene_fade_seconds if req.scene_fade_seconds is not None else p.get("scene_fade_seconds", video.DEFAULT_SCENE_FADE),
             scene_zoom_percent=req.scene_zoom_percent if req.scene_zoom_percent is not None else p.get("scene_zoom_percent", video.DEFAULT_SCENE_ZOOM))
    if p.get("video_type")=="sample":
        p["video_renderer"]="cinematic"
    elif req.video_renderer is not None:
        p["video_renderer"]=req.video_renderer
    if req.cinematic_settings is not None:
        p["cinematic_settings"]=req.cinematic_settings.model_dump()
    if req.music_loud_volume is not None:
        p["music_loud_volume"]=req.music_loud_volume


@router.post("/projects/{id}/timeline")
def save_timeline(id: uuid.UUID, req: ReviewRequest):
    with lock:
        p = load(id)
        check_revision(p, req.revision)
        pending = pending_assembly(p)
        correcting = pending and p["status"] == "error" and p.get("edl_candidate")
        if p["status"] in BUSY or not p.get("durations") or (pending and not correcting):
            raise HTTPException(409, "Aguarde a montagem validada. O roteiro provisório não contém cortes reais de áudio.")
        manual = req.manual_origins is not None
        if req.source_shift and (manual or pending):
            raise HTTPException(409, "Salve os cortes anteriores e aguarde uma timeline pronta antes de ajustar a origem.")
        if manual and pending:
            raise HTTPException(409, "Aguarde uma timeline pronta antes de cortar trechos.")
        try:
            value = req.timeline
            if correcting:
                enforce_script_schedule(p)
                if "windows" in value and p.get("planned_slots"):
                    value = video.compile_fixed_plan(value, p["planned_slots"], p.get("keep_narration_windows", False))
            timeline, duration = video.validate_timeline(value, p["durations"],
                slots=review_slots(p) if not manual and not req.source_shift else None,
                allow_voice_speed=p.get("allow_voice_speed", False), require_explicit=bool(correcting),
                keep_narration_windows=p.get("keep_narration_windows", False),
                segment_limit=len(p.get("timeline", {}).get("segments", [])) if manual or req.source_shift or p.get("manual_timing_override") else None)
            overrides = source_shift_overrides(p, timeline) if req.source_shift else None
            if req.source_shift:
                video.validate_fixed_slots(timeline, review_slots(p, overrides) or [], p.get("keep_narration_windows", False))
            images = remap_manual_edit(p, timeline, req.manual_origins) if manual else None
            save_framing_settings(p,req,timeline)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if manual:
            note = "Timing editado manualmente. Os horários das notas do roteiro original podem ter mudado; revise cortes e legendas."
            if note not in timeline.notes:
                timeline.notes = (timeline.notes + "\n" + note).strip()
            p.update(manual_timing_override=True, timing_mode="adaptive", scene_images=images)
        if req.source_shift:
            p["manual_source_slots"] = overrides
            note = "Origem do áudio ajustada manualmente, sem alterar os tempos de saída. Confira as legendas."
            if note not in timeline.notes:
                timeline.notes = (timeline.notes + "\n" + note).strip()
        try:
            apply_review_options(p, req, timeline, duration)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        p.pop("edl_candidate", None)
        p.pop("diagnostic", None)
        p.pop("failure_phase", None)
        update(p, "ready", "Edição salva. Renderize novamente para atualizar o MP4.")
        return p

@router.post("/projects/{id}/cinematic-preview")
def cinematic_preview(id: uuid.UUID, req: RenderRequest):
    # Preview an unsaved draft without changing the saved EDL or render settings.
    with lock:
        p = load(id)
        if any(item["status"] in BUSY for item in all_projects()) or not p.get("durations") or pending_assembly(p):
            raise HTTPException(409, "Aguarde a montagem ou renderização atual terminar.")
        directory=folder(id)
        try:
            timeline,duration=video.validate_timeline(req.timeline.model_dump(),p["durations"],
                slots=review_slots(p),
                allow_voice_speed=p.get("allow_voice_speed",False),
                keep_narration_windows=p.get("keep_narration_windows",False),
                segment_limit=len(p.get("timeline",{}).get("segments",[])) if p.get("manual_timing_override") else None)
            save_framing_settings(p,req,timeline)
            apply_review_options(p,req,timeline,duration)
            with tempfile.TemporaryDirectory(dir=directory,prefix="cinema-preview-") as tmp:
                return cinematic.preview(directory,Path(tmp),p,timeline,duration,lambda _:None)
        except (ValueError,OSError) as exc:
            raise HTTPException(400,str(exc)) from exc
        finally:
            for name in ("mixed.wav","music-bed.wav","clip.wav"):
                (directory/name).unlink(missing_ok=True)


@router.post("/projects/{id}/render", status_code=202)
def render(id: uuid.UUID, req: RenderRequest):
    with lock:
        p = load(id)
        check_revision(p, req.revision)
        if any(item["status"] in BUSY for item in all_projects()):
            raise HTTPException(409, "Aguarde o projeto atual terminar.")
        if not p.get("durations") or pending_assembly(p):
            raise HTTPException(409, "Aguarde a montagem validada. O roteiro provisório não pode ser renderizado.")
        try:
            timeline, duration = video.validate_timeline(req.timeline.model_dump(), p["durations"],
                slots=review_slots(p),
                allow_voice_speed=p.get("allow_voice_speed", False),
                keep_narration_windows=p.get("keep_narration_windows", False),
                segment_limit=len(p.get("timeline", {}).get("segments", [])) if p.get("manual_timing_override") else None)
            save_framing_settings(p,req,timeline)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        try:
            apply_review_options(p, req, timeline, duration)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        p.pop("edl_candidate", None)
        update(p, "rendering", "Na fila de renderização…")
        executor.submit(render_job, p)
        return p

def publication_ready(p):
    return (p["status"] == "done" and bool(p.get("publication", {}).get("ready_at"))
            and (folder(p["id"]) / "video.mp4").is_file())


def publication_details(p, tags=None):
    info = p.get("publication", {})
    cover = info.get("cover")
    tag = kanban_routes.resolved_tag(info.get("tag_id"), tags)
    return {**{k: p.get(k) for k in ("id", "title", "artist", "duration")},
            "ready_at": info.get("ready_at"), "description": info.get("description", ""),
            "hashtags": info.get("hashtags", ""),
            "tag_id": tag["id"] if tag else None, "tag_name": tag["name"] if tag else None,
            "cover": cover if cover and (folder(p["id"]) / cover).is_file() else None}


@router.get("/ready")
def ready_videos():
    tags = kanban_routes.list_tags()
    return sorted([publication_details(p, tags) for p in all_projects() if publication_ready(p)],
                  key=lambda p: p["ready_at"], reverse=True)


@router.post("/projects/{id}/publication")
def mark_publication(id: uuid.UUID, tag_id: str | None = None):
    with lock:
        p = load(id)
        if p["status"] != "done" or not (folder(id) / "video.mp4").is_file():
            raise HTTPException(409, "Renderize a versão final do vídeo antes de marcar como pronto.")
        publication = p.setdefault("publication", {})
        if tag_id is not None:
            publication["tag_id"] = kanban_routes.validate_tag(tag_id)
        from . import ai_routes
        linked=next((draft for draft in ai_routes.drafts() if draft.get("project_id")==str(id)),None)
        new_cover=None
        if linked:
            if "description" not in publication and "hashtags" not in publication:
                publication["description"]=linked.get("description") or ""
                publication["hashtags"]=""
            if "cover" not in publication:
                source=ai_routes.cover_path(linked)
                if source:
                    new_cover="cover-"+uuid.uuid4().hex+".jpg"
                    shutil.copyfile(source,folder(id)/new_cover)
                    publication["cover"]=new_cover
        if not publication.get("ready_at"):
            publication["ready_at"] = datetime.now(timezone.utc).isoformat()
        try:save(p)
        except Exception:
            if new_cover:(folder(id)/new_cover).unlink(missing_ok=True)
            raise
        return publication_details(p)


@router.put("/projects/{id}/publication")
def save_publication(id: uuid.UUID, description: str = Form("", max_length=13002),
                     hashtags: str = Form("", max_length=3000),
                     cover: UploadFile | None = File(None), remove_cover: bool = Form(False),
                     tag_id: str | None = Form(None)):
    with lock:
        p = load(id)
        if not publication_ready(p):
            raise HTTPException(409, "O vídeo precisa estar marcado como pronto para publicação.")
        info = p["publication"]
        if tag_id is not None:
            info["tag_id"] = kanban_routes.validate_tag(tag_id)
        d = folder(id)
        previous = info.get("cover")
        name = None
        if cover:
            suffix = Path(cover.filename or "").suffix.lower()
            if suffix not in video.IMAGE_SUFFIXES:
                raise HTTPException(400, "Envie uma capa PNG, JPG ou WebP.")
            source = d / ("cover-upload-" + uuid.uuid4().hex + suffix)
            name = "cover-" + uuid.uuid4().hex + ".jpg"
            try:
                copy_upload(cover, source, MAX_IMAGE)
                # Preserve the cover's aspect ratio instead of cropping it to the video.
                try:
                    video.ffmpeg(["-protocol_whitelist", "file,pipe", "-f", "image2", "-pattern_type", "none",
                                  "-i", source.name, "-map", "0:v:0", "-an", "-sn", "-dn", "-frames:v", "1",
                                  "-vf", "scale=2160:3840:force_original_aspect_ratio=decrease,setsar=1",
                                  "-c:v", "mjpeg", "-q:v", "2", "-threads", "1", name], d)
                    if not (d / name).is_file() or not (d / name).stat().st_size:
                        raise ValueError("Imagem vazia.")
                except ValueError as exc:
                    raise HTTPException(400, "Não foi possível abrir a capa.") from exc
            except Exception:
                (d / name).unlink(missing_ok=True)
                raise
            finally:
                source.unlink(missing_ok=True)
        info.update(description=description, hashtags=hashtags)
        if name or remove_cover:
            info["cover"] = name
        try:
            save(p)
        except Exception:
            if name:
                (d / name).unlink(missing_ok=True)
            raise
        if previous and previous != info.get("cover") and previous.startswith("cover-") and Path(previous).name == previous:
            try:
                (d / previous).unlink(missing_ok=True)
            except OSError:
                logger.warning("Capa anterior temporariamente bloqueada; mantida no disco.")
        return publication_details(p)


@router.delete("/projects/{id}/publication")
def unmark_publication(id: uuid.UUID):
    with lock:
        p = load(id)
        if p.get("publication"):
            p["publication"]["ready_at"] = None
            save(p)
        return {"ok": True}


@router.get("/projects/{id}/files/{name}")
def file(id: uuid.UUID, name: str, download: bool = False):
    p = load(id)
    media = {"video.mp4": "video/mp4", cinematic.PREVIEW_FILE: "video/mp4", "legendas.srt": "application/x-subrip", "transcription.json": "application/json",
             "music.wav": "audio/wav", "narration.wav": "audio/wav", "diagnostico.txt": "text/plain; charset=utf-8"}
    for track in video.project_music_tracks(p):
        media[video.music_key(track["id"]) + ".wav"] = "audio/wav"
    if video.SCENE_IMAGE_NAME.fullmatch(name) and name in (p.get("scene_images") or {}).values():
        media[name] = "image/jpeg"
    if name == p.get("background") and name in {"background.png","background.jpg","background.jpeg","background.webp"}:
        media[name] = {".png":"image/png",".jpg":"image/jpeg",".jpeg":"image/jpeg",".webp":"image/webp"}[Path(name).suffix]
    if name == p.get("publication", {}).get("cover") and name.startswith("cover-") and name.endswith(".jpg"):
        media[name] = "image/jpeg"
    if name not in media or (name in {"video.mp4", "legendas.srt"} and p["status"] != "done"):
        raise HTTPException(404, "Arquivo indisponível.")
    path = folder(id) / name
    if not path.is_file():
        raise HTTPException(404, "Arquivo indisponível.")
    return FileResponse(path, media_type=media[name], filename=name if download else None)
