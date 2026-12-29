"""One local project inventory for MCP, integrated GPT and legacy assemblies."""
import uuid
from fastapi import APIRouter, HTTPException
from . import ai_routes as ai, video_routes as vr, social_routes as social

router = APIRouter(prefix="/api/project-hub")

def trash():
    return ai.DATA / "project-trash"

def deleted_draft(id):
    return (trash() / "drafts" / (str(id) + ".json")).exists()

@router.get("")
def inventory():
    with ai.lock, vr.lock:
        projects = {p["id"]: p for p in vr.all_projects()}
        rows = []
        for draft in ai.drafts():
            project = projects.pop(draft.get("project_id"), None)
            rows.append(dict(id=draft["id"], source="MCP" if draft.get("cloud_task") else "GPT",
                             title=draft["title"], kind=draft["kind"], draft=True,
                             step=draft.get("wizard_step", "plan"), status=project["status"] if project else None,
                             project_id=project["id"] if project else None, created_at=draft["created_at"]))
        for p in projects.values():
            rows.append(dict(id=p["id"], source="Local", title=p["title"], kind=p.get("video_type", "meaning"),
                             draft=False, step="assembly", status=p["status"], project_id=p["id"], created_at=p["created_at"]))
    return sorted(rows, key=lambda p: p["created_at"], reverse=True)

@router.delete("/{kind}/{id}")
def delete(kind: str, id: uuid.UUID):
    if kind not in {"draft", "assembly"}:
        raise HTTPException(404, "Tipo de projeto inválido.")
    with ai.lock, vr.lock, vr.storage_lock:
        draft = ai.load(id) if kind == "draft" else None
        pid = draft.get("project_id") if draft else str(id)
        linked = [p for p in ai.drafts() if p.get("project_id") == pid] if pid else []
        if kind == "assembly" and linked:
            raise HTTPException(409, "Exclua pelo projeto assistido correspondente.")
        if draft and any(p["id"] != draft["id"] for p in linked):
            raise HTTPException(409, "Montagem compartilhada por outro projeto.")
        if pid and (vr.folder(uuid.UUID(pid)) / "project.json").is_file():
            p = vr.load(uuid.UUID(pid))
            if p["status"] in vr.BUSY or p.get("framing_in_progress") or any(j["status"] in social.ACTIVE for j in social.jobs(pid)):
                raise HTTPException(409, "Aguarde a conclusão dos trabalhos deste projeto.")
        moves = []
        if draft:
            moves.append((ai.path(id), trash() / "drafts" / (str(id)+".json")))
            covers = ai.path(id).parent / "covers" / str(id)
            if covers.exists():
                moves.append((covers, trash() / "covers" / str(id)))
        if pid and vr.folder(uuid.UUID(pid)).exists():
            moves.append((vr.folder(uuid.UUID(pid)), trash() / "assemblies" / pid))
        moved = []
        try:
            for source, dest in moves:
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.exists():
                    raise FileExistsError(dest)
                source.rename(dest)
                moved.append((source,dest))
        except OSError as exc:
            for source,dest in reversed(moved):
                dest.rename(source)
            raise HTTPException(409, "Não foi possível mover o projeto para a lixeira. Feche a prévia e tente novamente.") from exc
    return {"deleted": True, "id": str(id)}
