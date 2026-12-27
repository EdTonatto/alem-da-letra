"""Full visual preview of the saved local montage; never replaces the final MP4."""
import json
import shutil
import tempfile
import threading
import uuid
from pathlib import Path
from . import video_routes as vr, video, quiz, ranking_routes

lock=threading.RLock()
active=set()

def current(p):
    d=vr.folder(p["id"])
    try:
        meta=json.loads((d/"web-preview.json").read_text(encoding="utf-8"))
        path=d/"web-preview.mp4"
        return path if meta["revision"]==p["revision"] and path.is_file() else None
    except (OSError,ValueError,KeyError):return None

def state_path(project_id,task_id):
    return vr.folder(uuid.UUID(str(project_id)))/("web-preview-"+str(uuid.UUID(str(task_id)))+".json")

def put(path,**values):
    temp=path.with_suffix(".tmp")
    with lock:
        temp.write_text(json.dumps(values,ensure_ascii=False),encoding="utf-8")
        temp.replace(path)

def status(project_id,task_id):
    with lock:
        path=state_path(project_id,task_id)
        result=json.loads(path.read_text(encoding="utf-8"))
        if result["status"] in {"queued","running"} and task_id not in active:
            return {"status":"error","message":"Prévia interrompida; solicite novamente."}
        return result

def start(project_id,task_id,revision):
    with vr.lock:
        p=vr.load(uuid.UUID(str(project_id)))
        vr.check_revision(p,revision)
        if p["status"] not in ("ready","done") or any(x["status"] in vr.BUSY for x in vr.all_projects()):
            raise ValueError("Aguarde uma montagem revisada e o trabalho atual.")
        # Never mutate production state, media or publication metadata.
        with lock:
            if active:raise ValueError("Já existe uma prévia em execução.")
            path=state_path(project_id,task_id)
            for old in sorted(path.parent.glob("web-preview-*.json"),key=lambda f:f.stat().st_mtime,reverse=True)[10:]:old.unlink(missing_ok=True)
            put(path,status="queued",message="Prévia na fila local.")
            active.add(task_id)
            try:vr.executor.submit(run,p,task_id,path)
            except Exception:
                active.discard(task_id)
                raise

def run(p,task_id,path):
    d=vr.folder(p["id"])
    def report(message,**kw):
        put(path,status="running",message=str(message)[:300],quiz_render_progress=kw)
    try:
        with tempfile.TemporaryDirectory(dir=d,prefix="web-preview-") as temp:
            scratch=Path(temp)
            report("Preparando cópia temporária da montagem…")
            # Only local project inputs. No links to arbitrary paths; no R2.
            for f in d.iterdir():
                if f.is_file() and not f.is_symlink() and not f.name.startswith(("web-preview","render.tmp","project-")) and f.name not in {"video.mp4","cinematic-preview.mp4","quiz-preview.wav","project.json","mixed.wav","clip.wav","music-bed.wav"}:
                    shutil.copy2(f,scratch/f.name)
            if p.get("video_type")=="quiz":
                quiz.render(scratch,p,report)
            elif p.get("video_type")=="ranking":
                ranking_routes.render_movie(p,report,directory=scratch)
            else:
                video.render(scratch,p,p["timeline"],report)
            with vr.lock:
                latest=vr.load(p["id"])
                vr.check_revision(latest,p["revision"])
                (scratch/"video.mp4").replace(d/"web-preview.mp4")
                put(d/"web-preview.json",revision=p["revision"])
        put(path,status="done",message="Prévia completa disponível; vídeo final e publicação não foram alterados.")
    except Exception:
        put(path,status="error",message="Não foi possível gerar a prévia. Confira os cortes, as mídias e o Studio local.")
    finally:
        with lock:active.discard(task_id)
