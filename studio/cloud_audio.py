"""Private read-only audio source catalogue for the web timeline.
Only audio/video already bound to a local project is eligible; no arbitrary paths.
"""
import re
import uuid
from . import video, video_routes as vr, ranking_routes

def sources(p):
    ident=uuid.UUID(str(p["id"]))
    d=vr.folder(ident)
    def row(key,name,path,mime="audio/wav"):
        if not path.is_file() or path.is_symlink():return None
        return {"key":key,"kind":"project_audio","id":str(uuid.uuid5(ident,key)),
                "title":str(name)[:180],"mime":mime,"path":path}
    if p.get("video_type")=="quiz" or "quiz_phases" in p:
        for a in p.get("quiz_assets",[]):
            key=a.get("id","")
            if not re.fullmatch(r"audio-[a-f0-9]{32}",key):continue
            r=row(key,a.get("name","Áudio do quiz"),d/(key+".wav"))
            if r:yield r
    elif p.get("video_type")=="ranking" or "ranking" in p:
        for t in p.get("ranking",{}).get("tracks",[]):
            key=t.get("track_id","")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",key):continue
            audio=ranking_routes.media_path(d,key,"audio")
            clip=ranking_routes.media_path(d,key,"clip")
            r=row(key,t.get("title",key),audio) or row(key,t.get("title",key),clip,"video/mp4")
            if r:yield r
    else:
        r=row("narration","Narração",d/"narration.wav")
        if r:yield r
        for t in video.project_music_tracks(p):
            key=t.get("id")
            if key not in video.MUSIC_TRACKS:continue
            r=row(key,t.get("name",key),d/(video.music_key(key)+".wav"))
            if r:yield r

def find(file_id):
    for p in vr.all_projects(strict=False):
        for r in sources(p):
            if r["id"]==file_id:return r
    return None

def metadata(p):
    return {r["key"]:{k:r[k] for k in ("id","mime","title")} for r in sources(p)}
