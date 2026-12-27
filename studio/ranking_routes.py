"""Ranking/Compilado: import, media binding, editable cuts, HTML export."""
import array
import base64
import cmath
import json
import math
import os
import shutil
import subprocess
import tempfile
import uuid
import wave
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, UploadFile, File
from fastapi.responses import FileResponse
from PIL import Image, ImageOps
from pydantic import BaseModel, Field
from . import video, video_routes as vr, quiz_motion
from .paths import ROOT
from .ranking_format import normalize

router=APIRouter(prefix="/api/ranking")
FPS=24
MEDIA_TYPES={"audio":("wav","audio/wav"),"clip":("mp4","video/mp4"),"cover":("jpg","image/jpeg"),"poster":("jpg","image/jpeg")}
WL=["-protocol_whitelist","file,pipe","-format_whitelist","wav,mp3,mov,flac,ogg,matroska,webm,aac,mp4"]

def read_kit(path):
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            matches=[i for i in z.infolist() if i.filename=="Ranking_Projeto.json"]
            if len(matches)!=1 or matches[0].file_size>1_000_000:raise ValueError("ZIP deve conter um Ranking_Projeto.json na raiz.")
            raw=z.read(matches[0])
    else:
        if path.stat().st_size>1_000_000:raise ValueError("JSON muito grande.")
        raw=path.read_bytes()
    return normalize(json.loads(raw.decode("utf-8-sig")))

def total(plan):
    return (round(plan["intro_seconds"]*FPS)+sum(round(r["duration"]*FPS) for r in plan["tracks"])+round(plan["outro_seconds"]*FPS))/FPS

def load(id):
    p=vr.load(id)
    if p.get("video_type")!="ranking":raise HTTPException(404,"Ranking não encontrado.")
    return p

def editable(p):
    if p["status"] in vr.BUSY:raise HTTPException(409,"Aguarde a renderização.")

def track(p,ident):
    r=next((r for r in p["ranking"]["tracks"] if r["track_id"]==ident),None)
    if r is None:raise HTTPException(404,"Faixa não encontrada.")
    return r

def media_path(d,ident,kind):
    return d/f"ranking-{ident}-{kind}.{MEDIA_TYPES[kind][0]}"

@router.get("/projects")
def projects():
    return [{k:p.get(k) for k in ("id","title","status","duration")} for p in vr.all_projects() if p.get("video_type")=="ranking"]

@router.post("/projects",status_code=201)
def create(kit:UploadFile=File(...)):
    id=str(uuid.uuid4());d=vr.folder(id);d.mkdir(parents=True)
    try:
        path=d/"kit.upload";vr.copy_upload(kit,path,8*1024*1024);plan=read_kit(path);path.unlink()
        p=dict(id=id,video_type="ranking",title=plan["title"],artist="Ranking musical",ranking=plan,ranking_media={},created_at=datetime.now(timezone.utc).isoformat(),status="ready",message="Importado. Vincule as mídias e confirme os cortes.",duration=total(plan))
        vr.save(p);return p
    except Exception as exc:
        shutil.rmtree(d,ignore_errors=True)
        if isinstance(exc,HTTPException):raise
        raise HTTPException(400,"Kit inválido: "+str(exc)) from exc

@router.get("/projects/{id}")
def get(id:uuid.UUID):return load(id)

@router.post("/projects/{id}/media/{ident}/{kind}")
def upload(id:uuid.UUID,ident:str,kind:Literal["audio","clip","cover","poster"],media:UploadFile=File(...)):
    with vr.lock:
        p=load(id);editable(p);track(p,ident);d=vr.folder(id)
        target=media_path(d,ident,kind);temp=d/("tmp-"+uuid.uuid4().hex+"."+MEDIA_TYPES[kind][0]);source=d/("upload-"+uuid.uuid4().hex)
        try:
            vr.copy_upload(media,source,vr.MAX_IMAGE if kind in ("cover","poster") else vr.MAX_FILE)
            if kind in ("cover","poster"):
                with Image.open(source) as im:
                    if im.format not in ("JPEG","PNG","WEBP") or im.width*im.height>25_000_000:raise ValueError("Use JPG, PNG ou WebP de até 25 MP.")
                    im=ImageOps.exif_transpose(im).convert("RGB");im.thumbnail((1280,1280));im.save(temp,"JPEG",quality=93)
            elif kind=="audio":
                video.ffmpeg([*WL,"-i",source.name,"-vn","-t","720","-ac","2","-ar","48000","-c:a","pcm_s16le",temp.name],d)
            else:
                video.ffmpeg([*WL,"-i",source.name,"-map","0:v:0","-map","0:a:0?","-t","720","-vf","scale=960:540:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1","-c:v","libx264","-preset","veryfast","-crf","21","-c:a","aac","-movflags","+faststart",temp.name],d,timeout=900)
            if not temp.is_file() or not temp.stat().st_size:raise ValueError("Mídia vazia.")
            temp.replace(target)
            p["ranking_media"].setdefault(ident,{})[kind]={"name":str(media.filename or kind)[:120]}
            vr.update(p,"ready","Mídia vinculada.");return p
        except Exception as exc:
            if isinstance(exc,HTTPException):raise
            raise HTTPException(400,"Falha ao importar mídia: "+str(exc)) from exc
        finally:source.unlink(missing_ok=True);temp.unlink(missing_ok=True)

@router.delete("/projects/{id}/media/{ident}/{kind}")
def remove(id:uuid.UUID,ident:str,kind:Literal["audio","clip","cover","poster"]):
    with vr.lock:
        p=load(id);editable(p);track(p,ident);media_path(vr.folder(id),ident,kind).unlink(missing_ok=True)
        p["ranking_media"].get(ident,{}).pop(kind,None);vr.update(p,"ready","Mídia removida.");return p

@router.get("/projects/{id}/media/{ident}/{kind}")
def file(id:uuid.UUID,ident:str,kind:Literal["audio","clip","cover","poster"]):
    p=load(id);track(p,ident);path=media_path(vr.folder(id),ident,kind)
    if not path.is_file():raise HTTPException(404,"Mídia não vinculada.")
    return FileResponse(path,media_type=MEDIA_TYPES[kind][1])

class Cut(BaseModel):
    track_id:str
    duration:float=Field(ge=3,le=20)
    source_start:float|None=Field(default=None,ge=0,le=720)
    clip_start:float|None=Field(default=None,ge=0,le=720)

class Edit(BaseModel):
    revision:int|None=None
    tracks:list[Cut]=Field(min_length=1,max_length=30)

def apply(p,edit):
    vr.check_revision(p,edit.revision)
    if [r.track_id for r in edit.tracks]!=[r["track_id"] for r in p["ranking"]["tracks"]]:raise HTTPException(400,"Lista de faixas inválida.")
    plan=json.loads(json.dumps(p["ranking"]))
    for row,cut in zip(plan["tracks"],edit.tracks):row.update(cut.model_dump())
    try:p["ranking"]=normalize(plan)
    except ValueError as exc:raise HTTPException(400,str(exc)) from exc
    p["duration"]=total(p["ranking"])

@router.put("/projects/{id}")
def edit_project(id:uuid.UUID,edit:Edit):
    with vr.lock:
        p=load(id);editable(p);apply(p,edit);vr.update(p,"ready","Cortes salvos.");return p

def data_url(path):
    return "data:image/jpeg;base64,"+base64.b64encode(path.read_bytes()).decode("ascii") if path.is_file() else None

def spectrum(samples,start):
    # Real FFT of a 512-sample mono window; aggregate logarithmic frequency bands.
    n=512
    a=[complex((samples[start+i] if start+i<len(samples) else 0)/32768*(.5-.5*math.cos(2*math.pi*i/(n-1)))) for i in range(n)]
    j=0
    for i in range(1,n):
        bit=n>>1
        while j&bit:j^=bit;bit>>=1
        j^=bit
        if i<j:a[i],a[j]=a[j],a[i]
    length=2
    while length<=n:
        w=cmath.exp(-2j*math.pi/length)
        for i in range(0,n,length):
            z=1
            for k in range(i,i+length//2):
                u=a[k];v=a[k+length//2]*z;a[k]=u+v;a[k+length//2]=u-v;z*=w
        length*=2
    return [min(1,math.log1p(25*max(abs(a[j])/n for j in range(low,high)))/math.log(3)) for b in range(50) for low,high in [(max(1,int(255**(b/50))),max(max(1,int(255**(b/50)))+1,min(256,int(255**((b+1)/50)+1))))]]

def render_movie(p,report,directory=None):
    from playwright.sync_api import sync_playwright
    d=directory if directory is not None else vr.folder(p["id"]);plan=json.loads(json.dumps(p["ranking"]));nintro=round(plan["intro_seconds"]*FPS);noutro=round(plan["outro_seconds"]*FPS)
    plan["intro_seconds"]=nintro/FPS;plan["outro_seconds"]=noutro/FPS
    with tempfile.TemporaryDirectory(prefix="ranking-",dir=d) as td:
        work=Path(td);entries=[];frames_total=nintro+noutro
        mix=work/"mix.wav"
        with wave.open(str(mix),"wb") as out:
            out.setparams((2,2,48000,0,"NONE","not compressed"));out.writeframes(b"\0"*(nintro*2000*4))
            for r in plan["tracks"]:
                ident=r["track_id"];count=round(r["duration"]*FPS);r["duration"]=count/FPS;frames_total+=count
                audio=media_path(d,ident,"audio");clip=media_path(d,ident,"clip")
                if not audio.is_file():audio=clip
                report(f"Preparando {ident} · {r['title']}")
                cut=work/(ident+".wav")
                video.ffmpeg([*WL,"-i",str(audio),"-ss",r["source_start"],"-t",r["duration"],"-vn","-ac","2","-ar","48000","-c:a","pcm_s16le",str(cut)],work)
                with wave.open(str(cut),"rb") as w:raw=w.readframes(w.getnframes())
                need=count*2000*4
                if len(raw)<need-4800:raise ValueError(f"{ident}: o recorte de áudio excede a gravação.")
                raw=(raw+b"\0"*need)[:need];out.writeframes(raw)
                stereo=array.array("h",raw);mono=array.array("h",((stereo[i]+stereo[i+1])//2 for i in range(0,len(stereo),6)))
                clipdir=None
                if clip.is_file():
                    clipdir=work/ident;clipdir.mkdir()
                    video.ffmpeg([*WL,"-i",str(clip),"-ss",r["clip_start"],"-t",r["duration"],"-an","-vf",f"fps={FPS},scale=960:540:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1","-q:v","3",str(clipdir/"%06d.jpg")],work,timeout=240)
                    if len(list(clipdir.glob("*.jpg")))<count-1:raise ValueError(f"{ident}: o trecho de vídeo excede o clipe.")
                r["cover"]=data_url(media_path(d,ident,"cover"));r["poster"]=data_url(media_path(d,ident,"poster"))
                entries.append((count,mono,clipdir))
            out.writeframes(b"\0"*(noutro*2000*4))
        output=work/"render.mp4"
        # HTML/Canvas generates the same deterministic frames as the design demo.
        with sync_playwright() as pw:
            options=quiz_motion.browser_options()
            try:browser=pw.chromium.launch(headless=True,args=["--allow-file-access-from-files"],**(options if (os.getenv("STUDIO_CHROMIUM") or os.getenv("PLAYWRIGHT_BROWSERS_PATH")) else {}))
            except Exception:
                if not options:raise
                browser=pw.chromium.launch(headless=True,args=["--allow-file-access-from-files"],**options)
            try:
                page=browser.new_page(viewport={"width":1080,"height":1920})
                page.goto((ROOT/"static"/"ranking-render.html").as_uri())
                page.evaluate("model=>RankingCinema.mount(model)",plan)
                cmd=[video.get_ffmpeg(),"-nostdin","-hide_banner","-loglevel","error","-y","-f","image2pipe","-framerate",str(FPS),"-c:v","mjpeg","-i","pipe:0","-i",str(mix),"-c:v","libx264","-preset","veryfast","-crf","19","-pix_fmt","yuv420p","-c:a","aac","-b:a","192k","-movflags","+faststart",str(output)]
                with (work/"encoder.log").open("wb") as log:
                    proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=log)
                    try:
                        idx=0
                        def frame(clip=None,bands=None):
                            nonlocal idx
                            jpeg=page.evaluate("args=>RankingCinema.seek(...args)",[idx/FPS,clip,bands]);proc.stdin.write(base64.b64decode(jpeg));idx+=1
                            if idx%FPS==0 or idx==frames_total:report(f"HTML · {idx}/{frames_total} quadros ({idx/frames_total:.0%})")
                        for _ in range(nintro):frame()
                        for count,mono,clipdir in entries:
                            last=None
                            for f in range(count):
                                path=clipdir/f"{f+1:06d}.jpg" if clipdir else None
                                if path and path.is_file():last=data_url(path)
                                frame(last,spectrum(mono,round(f*16000/FPS)))
                        for _ in range(noutro):frame()
                        proc.stdin.close()
                        if proc.wait(timeout=180) or idx!=frames_total or not output.is_file():raise ValueError("Falha de codificação FFmpeg.")
                    finally:
                        if proc.poll() is None:proc.kill();proc.wait()
                        if not proc.stdin.closed:proc.stdin.close()
            finally:browser.close()
        output.replace(d/"video.mp4")
    return frames_total/FPS

def job(p):
    try:
        p["duration"]=render_movie(p,lambda m:vr.phase(p,"rendering",m))
        p.pop("failure_phase",None);p.pop("diagnostic",None);vr.update(p,"done","Ranking pronto! Confira o MP4.")
    except Exception as exc:vr.report_failure(p,exc,"Ranking HTML","render")

@router.post("/projects/{id}/render",status_code=202)
def render(id:uuid.UUID,edit:Edit):
    with vr.lock:
        p=load(id);editable(p)
        if any(q["status"] in vr.BUSY for q in vr.all_projects()):raise HTTPException(409,"Aguarde o trabalho atual.")
        apply(p,edit);d=vr.folder(id)
        for r in p["ranking"]["tracks"]:
            ident=r["track_id"];audio=media_path(d,ident,"audio");clip=media_path(d,ident,"clip")
            if not (audio.is_file() or clip.is_file()):raise HTTPException(400,f"{ident}: vincule áudio ou videoclipe com som.")
            if r["source_start"] is None:raise HTTPException(400,f"{ident}: confirme o início do áudio.")
            if clip.is_file() and r["clip_start"] is None:raise HTTPException(400,f"{ident}: confirme o início do videoclipe.")
        vr.update(p,"rendering","Na fila de renderização HTML…");vr.executor.submit(job,p);return p

@router.get("/projects/{id}/output")
def output(id:uuid.UUID,download:bool=False):
    p=load(id);path=vr.folder(id)/"video.mp4"
    if p["status"]!="done" or not path.is_file():raise HTTPException(404,"Vídeo ainda indisponível.")
    return FileResponse(path,media_type="video/mp4",filename="ranking.mp4" if download else None)
