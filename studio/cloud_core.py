"""Incremental metadata migration to Cloud Core; local files remain untouched."""
import hashlib
import json
import os
import tempfile
from pathlib import Path

from .paths import DATA
from . import ai_routes, video_routes, media_routes, kanban_routes

FIELDS={
    "drafts":("id","title","kind","prompt","script","narration","description","project_id","created_at","tracks","kit","metadata","selection","narration_job","wizard_step","model","voice_direction"),
    "projects":("id","title","artist","video_type","status","revision","duration","created_at","timeline"),
    "media":("id","title","format","status","url","size","created_at","source"),
    "narrations":("id","title","status","created_at","voice_name","model","kind","duration","text","voice_direction","completed_phrases"),
}
BLOCKED={"password","secret","token","access_token","refresh_token","sync_token","api_key","apikey","authorization","credential","path","local_path","file","filename","audio_file","video_file","source_file"}
SETTINGS=("music_volume","music_fade_seconds","music_bed_mode","background_priority","framing_mode","timing_mode","use_music_clips","script_format","automatic")
def clean(value):
    if isinstance(value,dict):
        return {k:clean(v) for k,v in value.items() if k.lower() not in BLOCKED and not k.lower().endswith(("_path","_secret","_password","_token","_api_key"))}
    if isinstance(value,list):return [clean(v) for v in value]
    return value

def pick(value,fields):
    return {k:clean(value[k]) for k in fields if k in value}

def compact(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"))

def ledger_path():
    return DATA/"cloud-core-ledger.json"

def load_ledger():
    try:return json.loads(ledger_path().read_text(encoding="utf-8"))
    except (FileNotFoundError,ValueError):return {}

def save_ledger(ledger):
    path=ledger_path();path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,delete=False) as f:
        json.dump(ledger,f);tmp=Path(f.name)
    try:os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)

def records():
    from . import app as local, cloud_sync, cloud_preview, cloud_audio
    for draft in ai_routes.drafts():
        row=pick(draft,FIELDS["drafts"])
        row["voice_direction"]=draft.get("voice_direction") or []
        row.update(revision=cloud_sync.revision(draft),has_cover=bool(ai_routes.cover_path(draft)))
        yield "drafts",row
    for project in video_routes.all_projects(strict=False):
        row=pick(project,FIELDS["projects"])
        info=project.get("publication") or {}
        row.update(ready=bool(info.get("ready_at")),publication={
            **pick(info,("description","hashtags","tag_id","ready_at")),"has_cover":bool(info.get("cover"))},
            settings=pick(project,SETTINGS))
        if project.get("video_type")=="quiz" or "quiz_phases" in project:
            row["edit"]={"cuts":clean(project.get("quiz_edits",{}))}
        elif project.get("video_type")=="ranking" or "ranking" in project:
            row["edit"]={"tracks":[pick(t,("track_id","title","duration","source_start","clip_start")) for t in project["ranking"]["tracks"]]}
        row["audio_sources"]=cloud_audio.metadata(project)
        if project.get("video_type")=="quiz" or "quiz_phases" in project:
            from . import quiz_motion
            cfg=quiz_motion.settings(project)
            row["caption_settings"]={"captions":cfg["captions"],"karaoke":cfg["karaoke"],"theme":cfg["theme"],"renderer":cfg["renderer"]}
        elif project.get("video_type")!="ranking" and "ranking" not in project:
            from .video import CaptionSettings
            try:row["caption_settings"]=CaptionSettings.model_validate(project.get("caption_settings") or {}).model_dump()
            except ValueError:row["caption_settings"]=CaptionSettings().model_dump()
        row["message"]=str(project.get("message") or "")[:300]
        row["has_preview"]=bool(cloud_preview.current(project))
        if len(compact(row).encode())>270000:
            row.pop("timeline",None);row["timeline_omitted"]=True
        yield "projects",row
    for item in media_routes.jobs():
        if item.get("status")=="done":yield "media",pick(item,FIELDS["media"])
    # Read full local history instead of the UI's bounded 200-job query.
    from contextlib import closing
    with closing(local.database()) as conn:
        for (raw,) in conn.execute("SELECT data FROM jobs ORDER BY rowid DESC"):
            yield "narrations",pick(json.loads(raw),FIELDS["narrations"])
    board=kanban_routes.read_board()
    columns=[]
    for col in board.columns:
        columns.append({"id":str(col.id),"name":col.name,"cards":[str(c.id) for c in col.cards]})
        for card in col.cards:
            yield "ideas",dict(id=str(card.id),title=card.title,notes=card.notes,column=col.name,column_id=str(col.id),tag_id=str(card.tag_id) if card.tag_id else None)
    yield "boards",dict(id="main",revision=board.revision,columns=columns)
    yield "usage",dict(id="main",summary=clean(local.studio_usage(30)))
    for tag in kanban_routes.list_tags():yield "tags",pick(tag,("id","name"))

def sync_batch(send):
    """Send only changed records; no implicit deletion, one bounded batch per cycle."""
    ledger=load_ledger()
    pending={};changes={};size=0
    for collection,row in records():
        if not row.get("id"):continue
        raw=compact(row).encode("utf-8")
        if len(raw)>290000:
            # Preserve a discoverable record, without silently truncating editorial data.
            row={k:v for k,v in row.items() if k in ("id","title","kind","video_type","status","created_at","project_id","revision","has_cover","script","narration","description")}
            row["metadata_omitted"]=True
            raw=compact(row).encode("utf-8")
        key=collection+":"+str(row["id"]);fingerprint=hashlib.sha256(raw).hexdigest()
        if ledger.get(key)==fingerprint:continue
        if size+len(raw)>600000 or len(changes)>=25:break
        pending.setdefault(collection,[]).append(row);changes[key]=fingerprint;size+=len(raw)
    if not changes:return 0
    result=send("/sync/core/import",pending)
    if not result.get("ok"):raise RuntimeError("Importação cloud não confirmada.")
    ledger.update(changes);save_ledger(ledger)
    return len(changes)
