"""Opt-in outbound-only cloud bridge. Never uploads files, keys, or local paths."""
import base64
import hashlib
import json
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx
from fastapi import APIRouter, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from .paths import DATA
from . import ai_routes, media_routes, video_routes, quiz_routes, ranking_routes, kanban_routes, cloud_core, cloud_assets, local_relay

BASE = "https://alem-da-letra-mcp.edtonatto.workers.dev"
router = APIRouter(prefix="/api/cloud")
lock = threading.RLock()
sync_lock = threading.Lock()
stop_event = threading.Event()
thread = None
last_sync = None
last_error = ""
storage_enabled = False
TERMINAL = {"done", "error", "rejected"}
executing = set()

def token():
    return os.getenv("STUDIO_SYNC_TOKEN", "").strip()

def enabled():
    return len(token())>=32 and not (DATA / "cloud-sync-disabled").exists()

def state_path():
    return DATA / "cloud-sync.json"

def read_state():
    p = state_path()
    if not p.exists(): return {}
    return json.loads(p.read_text(encoding="utf-8"))

def write_state(s):
    p = state_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)

def call(path, payload=None):
    if len(token()) < 32: raise RuntimeError("Configure STUDIO_SYNC_TOKEN com pelo menos 32 caracteres.")
    with httpx.Client(timeout=15, follow_redirects=False) as client:
        resp = client.request("GET" if payload is None else "POST", BASE + path,
            headers={"Authorization": "Bearer " + token()}, json=payload)
        if resp.status_code != 200: raise RuntimeError("Servidor cloud HTTP " + str(resp.status_code))
        return resp.json()

def revision(d):
    raw=json.dumps({k:d.get(k) for k in ("script","narration","description","selection","project_id","narration_job")},sort_keys=True,ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()

def select(row, keys):
    return {k:row.get(k) for k in keys}

def snapshot():
    from . import app as local
    drafts=[]
    for d in ai_routes.drafts()[:20]:
        drafts.append(dict(select(d,("id","title","kind","script","narration","description","project_id","created_at")),revision=revision(d),has_cover=bool(ai_routes.cover_path(d))))
    # Bounded snapshot: retain metadata even if long scripts would exceed upload limit.
    while len(json.dumps(drafts,ensure_ascii=False).encode()) > 420000 and drafts:
        drafts.pop()
    projects=[dict(select(p,("id","title","artist","video_type","status","revision","duration","created_at")),ready=bool(p.get("publication",{}).get("ready_at"))) for p in video_routes.all_projects(strict=False)[:100]]
    media=[select(m,("id","title","format","status","url")) for m in media_routes.jobs()[:100] if m.get("status")=="done"]
    narrations=[select(j,("id","title","status","created_at","voice_name")) for j in local.jobs()[:100]]
    board=kanban_routes.read_board()
    ideas=[dict(id=str(c.id), title=c.title, notes=c.notes[:300], column=col.name) for col in board.columns for c in col.cards][:100]
    usage=local.studio_usage(30)
    return dict(drafts=drafts,projects=projects,media=media,narrations=narrations,ideas=ideas,
                usage=usage, device="studio-windows")

def references(value):
    """Canonical HTTPS references only. They aren't proof of rights or verified excerpts."""
    found=set()
    if isinstance(value,dict):
        for k,v in value.items():
            if k=="youtube_url" and isinstance(v,str):
                try:found.add(media_routes.canonical_url(v))
                except HTTPException:pass
            else:found.update(references(v))
    elif isinstance(value,list):
        for v in value:found.update(references(v))
    return found

def import_draft(t):
    ident=uuid.UUID(t["id"])
    a=t["payload"]
    with ai_routes.lock:
        if ai_routes.path(ident).exists():
            existing=ai_routes.load(ident)
            if existing.get("cloud_task")!=t["id"]:raise ValueError("ID local já utilizado.")
            return {"draft_id":str(ident),"title":existing["title"],"message":"Rascunho importado; referências e cortes devem ser revisados."}
        kind=a["kind"]
        if kind not in ("meaning","sample","quiz","ranking"):raise ValueError("Tipo inválido.")
        plan=ai_routes.normalize(a["plan"],kind,references(a["plan"]))
        p=dict(plan,id=str(ident),kind=kind,prompt=str(a["prompt"])[:6000],
               created_at=datetime.now(timezone.utc).isoformat(),model="ChatGPT MCP",
               project_id=None,cloud_task=t["id"],sources=[],reference_status="A CONFIRMAR")
        ai_routes.save(p)
        return {"draft_id":str(ident),"title":p["title"],"message":"Rascunho importado; referências e cortes devem ser revisados."}

def prepare_draft(t):
    a=t["payload"];ident=uuid.UUID(a["id"]);p=ai_routes.load(ident)
    selected=p.get("selection",{})
    required={r["id"] for r in p.get("tracks",[])}
    voice=p.get("narration_job")
    if not required or not required<=set(selected) or (p["kind"]!="ranking" and not voice):
        return "done",{"draft_id":p["id"],"handoff":"wizard","message":"Selecione e confirme mídias locais e narração no Wizard; nenhuma API executada."}
    media={k:uuid.UUID(selected[k]) for k in required}
    if p["kind"] in ("ranking","quiz"):
        p=ai_routes.import_project(ident)
        p=ai_routes.bind(ident,ai_routes.Bindings(media=media,narration=uuid.UUID(voice) if voice else None,confirm=True))
        project_id=uuid.UUID(p["project_id"])
        if p["kind"]=="ranking":
            return "done",{"draft_id":p["id"],"project_id":str(project_id),"message":"Ranking importado; confirme os recortes de origem no editor."}
        quiz_routes.plan(project_id,quiz_routes.PlanRequest(confirm_usage=True))
    else:
        if p.get("project_id"):
            return "done",{"draft_id":p["id"],"project_id":p["project_id"],"message":"Existe montagem vinculada; revise o projeto antes de repetir."}
        from contextlib import ExitStack
        with ExitStack() as stack:
            uploads=[]
            if p["kind"]=="sample":
                j,path=media_routes.ready_file(media["B"])
                uploads.append(UploadFile(file=stack.enter_context(path.open("rb")),filename=j["title"]+"."+j["format"]))
            track=p["tracks"][0]
            result=video_routes.create(video_type=p["kind"],sample_metadata=json.dumps(p["metadata"]) if p["kind"]=="sample" else "",
                title=track["title"],artist=track["artist"],script=p["script"],music_language="auto",script_format="detailed",
                automatic=True,confirm_usage=True,timing_mode="adaptive",allow_voice_speed=False,use_music_clips=True,
                background_priority="clip",framing_mode="center",music=None,music_library_id=media["A"],extra_music=uploads,
                narration=None,narration_job=uuid.UUID(voice),background=None)
        project_id=uuid.UUID(result["id"])
        with ai_routes.lock:
            p=ai_routes.load(ident);p["project_id"]=str(project_id);ai_routes.save(p)
    return "running",{"project_id":str(project_id),"draft_id":str(ident)}

def receive_cover(t, replace=False):
    a=t["payload"];ident=uuid.UUID(a["id"]);asset_id=str(uuid.UUID(a["upload_id"]))
    p=ai_routes.load(ident)
    source="mcp:"+asset_id
    if p.get("cover_source")==source and ai_routes.cover_path(p):
        return {"draft_id":p["id"],"message":"Capa já vinculada."}
    data=call("/sync/covers/"+asset_id)
    parts=data.get("parts")
    if not isinstance(parts,list) or not 1<=len(parts)<=32 or any(not isinstance(x,str) or len(x)>64000 for x in parts):
        raise ValueError("Partes da capa inválidas.")
    raw=b"".join(base64.b64decode(x,validate=True) for x in parts)
    if not 0<len(raw)<=1536000 or len(raw)!=a["size"] or hashlib.sha256(raw).hexdigest()!=a["sha256"]:
        raise ValueError("Integridade da capa não confere.")
    p=ai_routes.attach_cover(ident,raw,source=source,replace=replace)
    return {"draft_id":p["id"],"message":"Capa vinculada à publicação do projeto."}

def action(t, voice_id=None, model=None):
    from . import app as local
    a=t["payload"]; kind=t["kind"]
    if kind=="import_draft": return "done",import_draft(t)
    if kind=="asset_import":return "done",cloud_assets.receive(t)
    if kind=="wizard_bind":
        ident=uuid.UUID(a["id"])
        with ai_routes.lock:
            p=ai_routes.load(ident)
            if revision(p)!=a["revision"]:raise ValueError("Conflito: o Wizard local mudou. Atualize o Studio Web.")
            req=ai_routes.Review(media=a["media"],narration_job=a.get("narration_job"),narration=p["narration"],script=p["script"],wizard_step=a["step"])
            for media_id in req.media.values():media_routes.ready_file(media_id)
            if req.narration_job:
                n=local.get_job(str(req.narration_job))
                if n["status"]!="done":raise ValueError("Narração ainda indisponível.")
            ai_routes.review(ident,req)
        return "done",{"draft_id":str(ident),"handoff":"wizard","message":"Seleção revisada; continue no Wizard."}
    if kind=="core_edit":
        with ai_routes.lock:
            p=ai_routes.load(uuid.UUID(a["id"]))
            changes=a.get("changes",{})
            if not changes or not set(changes)<={"script","narration","description"}:raise ValueError("Alteração cloud inválida.")
            if p["kind"] not in ("meaning","sample") and set(changes)-{"description"}:raise ValueError("Tipo de edição incompatível.")
            # Compare against the exact synced revision, or only the original
            # editable fields when the draft was created while the PC was offline.
            if a.get("revision"):
                if revision(p)!=a["revision"]:raise ValueError("Conflito: rascunho local foi alterado; revise a edição cloud.")
            elif any(str(p.get(k,"")).strip()!=str(a.get("base",{}).get(k,"")).strip() for k in changes):
                raise ValueError("Conflito: texto local difere da versão cloud.")
            for k,value in changes.items():
                p[k]=ai_routes.clean(value,{"script":30000,"narration":10000,"description":10000}[k],k!="description")
            if "narration" in changes:p["narration_job"]=None
            ai_routes.save(p)
        return "done",{"draft_id":p["id"],"revision":revision(p)}
    if kind=="edit_draft":
        with ai_routes.lock:
            p=ai_routes.load(uuid.UUID(a["id"]))
            if p["kind"] not in ("meaning","sample") or revision(p)!=a["revision"]:raise ValueError("Rascunho mudou ou não aceita edição de texto; atualize o plano.")
            p.update(script=ai_routes.clean(a["script"],30000),narration=ai_routes.clean(a["narration"],10000))
            ai_routes.save(p)
        return "done",{"draft_id":p["id"],"revision":revision(p)}
    if kind=="create_idea":
        board=kanban_routes.read_board()
        ident=uuid.UUID(t["id"])
        if not any(c.id==ident for col in board.columns for c in col.cards):
            board.columns[0].cards.append(kanban_routes.Idea(id=ident,title=a["title"],notes=a.get("notes","")))
            kanban_routes.save_board(board)
        return "done",{"idea_id":str(ident)}
    if kind=="narration":
        p=ai_routes.load(uuid.UUID(a["id"]))
        if not voice_id or not model:raise ValueError("Selecione uma voz e modelo HeyGen.")
        j=local.create(local.Generation(id=uuid.UUID(t["id"]),title=p["title"][:150],text=p["narration"],
                  voice_id=voice_id,model=model,confirm_usage=True))
        return "running",{"narration_id":j["id"],"draft_id":p["id"]}
    if kind=="prepare":
        return prepare_draft(t)
    if kind=="cover_asset":return "done",receive_cover(t,replace=True)
    if kind=="cover":
        ident=uuid.UUID(a["id"])
        p=ai_routes.load(ident)
        with ai_routes.lock:
            p=ai_routes.load(ident)
            p["cloud_cover_brief"]=str(a["brief"])[:4000]
            ai_routes.save(p)
        return "done",{"draft_id":p["id"],"message":"Briefing salvo; gerar e importar imagem original no editor."}
    if kind=="render":
        ident=uuid.UUID(a["id"]);p=video_routes.load(ident)
        if p.get("status") not in ("ready","done"):raise ValueError("O projeto precisa ter uma montagem salva e revisada.")
        if p.get("video_type")=="quiz" or "quiz_phases" in p:
            edit=quiz_routes.Edit(revision=p.get("revision"),cuts=p["quiz_edits"],ticks=p.get("quiz_ticks",True),voice_gain=p.get("quiz_voice_gain",0),music_gain=p.get("quiz_music_gain",0))
            quiz_routes.render(ident,edit)
        elif p.get("video_type")=="ranking" or "ranking" in p:
            rows=[{k:r.get(k) for k in ("track_id","duration","source_start","clip_start")} for r in p["ranking"]["tracks"]]
            ranking_routes.render(ident,ranking_routes.Edit(revision=p.get("revision"),tracks=rows))
        else:
            fields={k:p[k] for k in video_routes.RenderRequest.model_fields if k in p}
            video_routes.render(ident,video_routes.RenderRequest(**fields))
        return "running",{"project_id":str(ident)}
    raise ValueError("Operação desconhecida.")

def set_status(t,status,result):
    with lock:
        s=read_state()
        s[t["id"]]=dict(task=t,status=status,result=result,reported=False)
        archived=[k for k,v in s.items() if v.get("reported") and v.get("status") in TERMINAL]
        for old in archived[:-200]:s.pop(old,None)
        write_state(s)

def flush():
    with lock: items=list(read_state().values())
    for row in items:
        if row.get("reported"):continue
        call("/sync/result",dict(id=row["task"]["id"],status=row["status"],result=row["result"]))
        with lock:
            s=read_state()
            if s.get(row["task"]["id"])==row:
                row["reported"]=True;s[row["task"]["id"]]=row;write_state(s)

def monitor():
    from . import app as local
    with lock: items=list(read_state().values())
    for row in items:
        if row["status"]!="running":continue
        t=row["task"];r=row["result"]
        with lock:
            if t["id"] in executing:continue
        try:
            if r.get("narration_id"):
                current=local.get_job(r["narration_id"])
            elif r.get("project_id"):
                current=video_routes.load(uuid.UUID(r["project_id"]))
            else:
                # On a crash before proof of start, NEVER retry a potentially paid action.
                set_status(t,"error",{"message":"Execução interrompida; confira histórico local antes de repetir."});continue
        except (HTTPException, OSError, ValueError):
            set_status(t,"error",{"message":"Registro local indisponível; confira o histórico antes de repetir."});continue
        local_status=current["status"]
        if t["kind"]=="prepare" and local_status=="ready":local_status="done"
        if local_status in TERMINAL:
            if local_status=="done" and r.get("narration_id") and r.get("draft_id"):
                with ai_routes.lock:
                    p=ai_routes.load(uuid.UUID(r["draft_id"]))
                    if not p.get("narration_job") and p["narration"]==current.get("text"):
                        p["narration_job"]=r["narration_id"];ai_routes.save(p)
            set_status(t,local_status,{**r,"message":"Concluído no Studio." if local_status=="done" else "Falhou no Studio. Confira os detalhes no aplicativo."})

def synchronize():
    global last_sync,last_error,storage_enabled
    if not enabled() or not sync_lock.acquire(blocking=False):return
    try:
        monitor()
        flush()
        remote=call("/sync/pull?core=2")
        storage_enabled=bool(remote.get("storage"))
        tasks=remote.get("tasks",[])
        for t in tasks:
            try:
                uuid.UUID(t["id"])
                with lock: exists=t["id"] in read_state()
                if exists:continue
                if t["status"]=="running":
                    set_status(t,"error",{"message":"Sem registro de execução neste PC; não repetido."})
                elif t["kind"]=="import_draft":
                    status,result=action(t);set_status(t,status,result)
                elif t["kind"]=="cover_asset":
                    p=ai_routes.load(uuid.UUID(t["payload"]["id"]))
                    if ai_routes.cover_path(p) and p.get("cover_source")!="mcp:"+t["payload"]["upload_id"]:
                        set_status(t,"awaiting_approval",{"message":"Já existe uma capa. Confirme a substituição."})
                    else:
                        set_status(t,"done",receive_cover(t,replace=False))
                else:set_status(t,"awaiting_approval",{"message":"Aguardando aprovação no Studio."})
            except Exception as e:
                set_status(t,"error",{"message":safe_error(e)})
        flush()
        call("/sync/snapshot?core=1" if remote.get("core_version")==1 else "/sync/snapshot",snapshot())
        if remote.get("core_version")==1:cloud_core.sync_batch(call)
        last_sync=time.time();last_error=""
    except Exception as e:last_error=safe_error(e)
    finally:sync_lock.release()

def safe_error(e):
    if isinstance(e, HTTPException):return str(e.detail)[:300]
    if isinstance(e,(ValueError,RuntimeError)):return str(e)[:300]
    return "Falha local: "+type(e).__name__

def loop():
    while not stop_event.is_set():
        if enabled():synchronize()
        stop_event.wait(30)

def start():
    global thread
    if thread and thread.is_alive():return
    stop_event.clear();thread=threading.Thread(target=loop,name="studio-cloud-sync",daemon=True);thread.start()
    local_relay.start()

def stop():
    local_relay.stop()
    stop_event.set()
    if thread and thread.is_alive():thread.join(timeout=.2)

def desktop(req):
    from . import mobile
    if mobile.is_mobile(req):raise HTTPException(403,"Aprovação de tarefas cloud somente no desktop.")

@router.get("/status")
def status(req:Request):
    desktop(req)
    with lock: rows=list(read_state().values())
    return {"configured":len(token())>=32,"enabled":enabled(),"last_sync":last_sync,"error":last_error,"storage":storage_enabled,"relay_enabled":local_relay.opted_in(),"relay_connected":local_relay.connected,"relay_error":local_relay.error,"tasks":rows[-100:][::-1]}

class Toggle(BaseModel):
    enabled:bool

@router.put("/enabled")
def toggle(body:Toggle,req:Request):
    desktop(req)
    p=DATA / "cloud-sync-disabled"
    if body.enabled:
        if len(token())<32:raise HTTPException(400,"Configure o token antes.")
        p.unlink(missing_ok=True)
    else:
        p.parent.mkdir(parents=True,exist_ok=True);p.touch()
    return status(req)

@router.post("/sync")
def sync_now(req:Request):
    desktop(req)
    synchronize()
    return status(req)

class Decision(BaseModel):
    approve:bool
    voice_id:str|None=Field(None,max_length=200)
    model:str|None=Field(None,max_length=100)

@router.post("/tasks/{ident}")
def decide(ident:uuid.UUID,decision:Decision,req:Request):
    desktop(req)
    if not enabled():raise HTTPException(409,"Sincronização desativada.")
    with lock:
        s=read_state();row=s.get(str(ident))
        if not row or row["status"]!="awaiting_approval":raise HTTPException(409,"Tarefa já processada ou indisponível.")
        t=row["task"]
        # Persist before a side effect, so a lost network response cannot repeat a paid action.
        if decision.approve:
            if t["kind"]=="narration" and (not decision.voice_id or not decision.model):raise HTTPException(400,"Selecione voz e modelo.")
            s[str(ident)]=dict(task=t,status="running",result={},reported=False);write_state(s)
            executing.add(str(ident))
        else:set_status(t,"rejected",{"message":"Recusado no Studio."});return {"status":"rejected"}
    try:
        new,result=action(t,decision.voice_id,decision.model)
    except Exception as e:
        new,result="error",{"message":safe_error(e)}
    with lock:
        set_status(t,new,result)
        executing.discard(str(ident))
    return {"status":new,"result":result}


@router.get("/assets/local")
def local_assets(req:Request):
    desktop(req)
    return {"items":cloud_assets.list_local()}

class AssetExport(BaseModel):
    kind:str=Field(max_length=40)
    id:uuid.UUID
    authorized:bool=False

@router.post("/assets/export")
def export_asset(body:AssetExport,req:Request):
    desktop(req)
    if not enabled() or not body.authorized:raise HTTPException(403,"Confirme a autorização de armazenamento.")
    try:return cloud_assets.upload(body.kind,body.id)
    except HTTPException:raise
    except Exception as exc:raise HTTPException(502,safe_error(exc)) from exc


@router.put("/local-relay")
def relay_toggle(body:Toggle,req:Request):
    desktop(req)
    if body.enabled and not enabled():raise HTTPException(409,"Ative a sincronização cloud antes.")
    local_relay.set_enabled(body.enabled)
    return status(req)
