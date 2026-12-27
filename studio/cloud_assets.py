"""Opt-in private R2 file transfers, using only known local records and IDs."""
import os
import tempfile
import threading
import uuid
from pathlib import Path

import httpx
from fastapi import HTTPException, UploadFile
from . import ai_routes, media_routes, video_routes
from .paths import DATA

MAX=300*1024*1024
transfer_lock=threading.Lock()

def files():
    from . import app as local, cloud_preview
    for p in ai_routes.drafts():
        cover=ai_routes.cover_path(p)
        if cover:yield {"kind":"draft_cover","id":p["id"],"title":p["title"],"path":cover,"mime":"image/jpeg","draft_id":p["id"]}
    for p in video_routes.all_projects(strict=False):
        preview=cloud_preview.current(p)
        if preview:yield {"kind":"preview","id":p["id"],"title":p["title"]+" · prévia","path":preview,"mime":"video/mp4"}
        if p.get("status")!="done":continue
        d=video_routes.folder(p["id"])
        video=d/"video.mp4"
        if video.is_file():yield {"kind":"video","id":p["id"],"title":p["title"],"path":video,"mime":"video/mp4"}
        name=(p.get("publication") or {}).get("cover")
        if isinstance(name,str) and Path(name).name==name and name.startswith("cover-") and name.endswith(".jpg") and (d/name).is_file():
            yield {"kind":"publication_cover","id":p["id"],"title":p["title"],"path":d/name,"mime":"image/jpeg"}
    for j in local.jobs():
        audio=DATA/str(uuid.UUID(j["id"]))/"audio.mp3"
        if j["status"]=="done" and audio.is_file():yield {"kind":"narration","id":j["id"],"title":j["title"],"path":audio,"mime":"audio/mpeg"}
    for j in media_routes.jobs():
        if j["status"]!="done":continue
        try:_,path=media_routes.ready_file(j["id"])
        except HTTPException:continue
        yield {"kind":"media","id":j["id"],"title":j["title"],"path":path,"mime":"video/mp4" if j["format"]=="mp4" else "audio/mpeg"}

def list_local():
    return [{**{k:v for k,v in r.items() if k!="path"},"size":r["path"].stat().st_size} for r in files()]

def client():
    from . import cloud_sync
    if not cloud_sync.enabled():raise HTTPException(409,"Ative a sincronização cloud.")
    return httpx.Client(base_url=cloud_sync.BASE,headers={"Authorization":"Bearer "+cloud_sync.token()},timeout=90,follow_redirects=False)

def checked(resp):
    if not resp.is_success:raise RuntimeError("Cloud: HTTP "+str(resp.status_code))
    return resp.json()

def upload(kind,ident):
    ident=str(uuid.UUID(str(ident)))
    if not transfer_lock.acquire(blocking=False):raise HTTPException(409,"Aguarde a transferência atual.")
    try:
        r=next((r for r in files() if r["kind"]==kind and r["id"]==ident),None)
        if not r:raise HTTPException(404,"Arquivo local não encontrado.")
        with client() as c,r["path"].open("rb") as f:
            size=os.fstat(f.fileno()).st_size
            if not 0<size<=MAX:raise HTTPException(413,"Arquivo excede 300 MB ou está vazio.")
            name="".join(x for x in r["title"] if x.isalnum() or x in " -_").strip()[:150] or "arquivo"
            info=checked(c.post("/sync/assets",json={"name":name+r["path"].suffix,"mime":r["mime"],"size":size,"draft_id":r.get("draft_id"),"authorized":True}))
            uri="/sync/assets/"+str(uuid.UUID(info["id"]))
            chunk=info.get("chunk")
            if not isinstance(chunk,int) or not 5*1024*1024<=chunk<=10*1024*1024:raise RuntimeError("Tamanho de parte cloud inválido.")
            try:
                remaining=size;index=1
                while remaining:
                    raw=f.read(min(chunk,remaining))
                    if not raw:raise RuntimeError("Arquivo mudou durante o envio.")
                    checked(c.put(uri+"/parts/"+str(index),content=raw));remaining-=len(raw);index+=1
                if f.read(1):raise RuntimeError("Arquivo mudou durante o envio.")
                return checked(c.post(uri+"/finish",json={}))
            except Exception:
                try:c.delete(uri)
                except httpx.HTTPError:pass
                raise
    finally:transfer_lock.release()

def receive(t):
    a=t["payload"];asset=str(uuid.UUID(a["asset_id"]));size=a["size"];mime=a["mime"]
    if not isinstance(size,int) or not 0<size<=MAX:raise ValueError("Tamanho de arquivo cloud inválido.")
    # No arbitrary URL: only an authenticated R2 object owned by this installation.
    if mime.startswith("image/") and (size>20*1024*1024 or not a.get("id")):raise ValueError("Capa incompatível.")
    if mime not in ("image/jpeg","image/png","image/webp","video/mp4","audio/mpeg"):raise ValueError("Formato não suportado no Studio.")
    with client() as c,tempfile.TemporaryFile() as f:
        with c.stream("GET","/sync/assets/"+asset+"/file") as response:
            if response.status_code!=200:raise RuntimeError("Arquivo cloud indisponível.")
            if response.headers.get("content-type")!=mime:raise ValueError("Formato do arquivo mudou.")
            count=0
            for chunk in response.iter_bytes(1024*1024):
                count+=len(chunk)
                if count>size:raise ValueError("Arquivo excede tamanho declarado.")
                f.write(chunk)
            if count!=size:raise ValueError("Transferência incompleta.")
        f.seek(0)
        if mime.startswith("image/"):
            ident=uuid.UUID(a["id"]);p=ai_routes.attach_cover(ident,f.read(),source="r2:"+asset,replace=True)
            return {"draft_id":p["id"],"message":"Capa importada do R2."}
        ext=".mp4" if mime=="video/mp4" else ".mp3"
        title=Path(str(a.get("name","arquivo"))).stem[:150]
        result=media_routes.import_local(UploadFile(file=f,filename=title+ext),authorized=True)
        return {"media_id":result["id"],"message":"Arquivo importado na biblioteca local. Selecione-o no Wizard."}
