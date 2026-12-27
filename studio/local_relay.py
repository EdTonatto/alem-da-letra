"""Outbound-only, opt-in live access to specifically registered local assets."""
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path

from .paths import DATA
from . import cloud_assets

MAX=1024*1024*1024
CHUNK=256*1024
stop_event=threading.Event()
thread=None
socket=None
socket_lock=threading.Lock()
connected=False
error=""
KINDS={"draft_cover","publication_cover","video","narration","media","preview","project_audio"}

def opted_in():
    return (DATA/"local-relay-enabled").is_file()

def enabled():
    from . import cloud_sync
    return opted_in() and cloud_sync.enabled()

def set_enabled(value):
    p=DATA/"local-relay-enabled"
    if value:
        p.parent.mkdir(parents=True,exist_ok=True);p.touch()
    else:
        p.unlink(missing_ok=True)
        disconnect()

def disconnect():
    with socket_lock:
        if socket:
            try:socket.close()
            except Exception:pass

def path_for(row):
    path=Path(row["path"]).resolve(strict=True)
    if not path.is_file() or not path.is_relative_to(DATA.resolve()):
        raise ValueError("Arquivo fora da biblioteca.")
    return path

def file_range(size,value):
    if not 0<size<=MAX:raise ValueError("Arquivo vazio ou excede 1 GiB.")
    if value is None:return 0,size-1
    m=re.fullmatch(r"bytes=(\d{0,12})-(\d{0,12})",value)
    if not m or (not m[1] and not m[2]):raise ValueError("Intervalo inválido.")
    if not m[1]:
        n=int(m[2])
        if n<=0:raise ValueError("Intervalo inválido.")
        return max(0,size-n),size-1
    start=int(m[1]);end=min(size-1,int(m[2])) if m[2] else size-1
    if start>=size or end<start:raise ValueError("Intervalo inválido.")
    return start,end

class Session:
    def __init__(self,ws):
        self.ws=ws
        self.transfers={}
    def send(self,ident,op,**values):
        self.ws.send(json.dumps({"id":ident,"op":op,**values},ensure_ascii=False))
    def close(self,ident):
        item=self.transfers.pop(ident,None)
        if item:item["file"].close()
    def close_all(self):
        for ident in list(self.transfers):self.close(ident)
    def handle(self,message):
        if not isinstance(message,str) or len(message)>12000:return
        if message=="pong":return
        try:
            a=json.loads(message);ident=str(uuid.UUID(a["id"]));op=a["op"]
        except (ValueError,KeyError,TypeError,AttributeError):return
        try:
            if op=="close":self.close(ident);return
            if op=="list":
                offset=a.get("offset",0)
                if not isinstance(offset,int) or not 0<=offset<=100000:raise ValueError("Página inválida.")
                items=[]
                for row in cloud_assets.files():
                    try:
                        path=path_for(row);size=path.stat().st_size
                        if 0<size<=MAX:items.append({"kind":row["kind"],"id":row["id"],"title":row["title"],"mime":row["mime"],"size":size})
                    except (OSError,ValueError):continue
                self.send(ident,"list",items=items[offset:offset+100],more=len(items)>offset+100)
                return
            if op=="open":
                if ident in self.transfers or len(self.transfers)>=4 or a["kind"] not in KINDS:raise ValueError("Transferência inválida.")
                file_id=str(uuid.UUID(a["file_id"]))
                if a["kind"]=="project_audio":
                    from . import cloud_audio
                    row=cloud_audio.find(file_id)
                else:
                    row=next((r for r in cloud_assets.files() if r["kind"]==a["kind"] and r["id"]==file_id),None)
                if not row:self.send(ident,"error",status=404);return
                path=path_for(row);f=path.open("rb")
                try:
                    size=os.fstat(f.fileno()).st_size
                    try:start,end=file_range(size,a.get("range"))
                    except ValueError:
                        self.send(ident,"error",status=416);f.close();return
                    f.seek(start)
                    self.transfers[ident]={"file":f,"remaining":end-start+1}
                    title="".join(c for c in str(row["title"]) if c.isalnum() or c in " -_")[:140] or "arquivo"
                    self.send(ident,"meta",size=size,start=start,end=end,mime=row["mime"],name=title+path.suffix)
                except Exception:
                    f.close();raise
                return
            if op=="read":
                t=self.transfers.get(ident);limit=a.get("limit")
                if not t or not isinstance(limit,int) or not 0<limit<=CHUNK or limit>t["remaining"]:raise ValueError("Leitura inválida.")
                raw=t["file"].read(limit)
                if len(raw)!=limit:raise ValueError("Arquivo alterado durante a transferência.")
                t["remaining"]-=len(raw)
                self.ws.send(ident.encode("ascii")+raw)
                if not t["remaining"]:self.close(ident)
        except (OSError,ValueError,KeyError,TypeError):
            self.close(ident);self.send(ident,"error",status=503)

def loop():
    global socket,connected,error
    try:from websockets.sync.client import connect
    except ImportError:
        error="Dependência websockets ausente; atualize o Studio."
        return
    from . import cloud_sync
    delay=2
    while not stop_event.is_set():
        if not enabled():
            stop_event.wait(2);continue
        ws=None;session=None
        try:
            tok=cloud_sync.token()
            ws=connect(cloud_sync.BASE.replace("https://","wss://",1)+"/sync/relay",additional_headers={"Authorization":"Bearer "+tok},open_timeout=5,close_timeout=1,ping_interval=20,ping_timeout=20,max_size=128*1024,compression=None)
            with socket_lock:socket=ws
            connected=True;error="";delay=2;session=Session(ws);last_ping=time.monotonic()
            while not stop_event.is_set() and enabled() and cloud_sync.token()==tok:
                try:
                    msg=ws.recv(timeout=2)
                    if not msg:break
                    session.handle(msg)
                except TimeoutError:
                    if time.monotonic()-last_ping>=20:
                        ws.send("ping");last_ping=time.monotonic()
        except Exception as exc:
            error="Canal local: "+type(exc).__name__
        finally:
            connected=False
            if session:session.close_all()
            if ws:
                try:ws.close()
                except Exception:pass
            with socket_lock:socket=None
        stop_event.wait(delay);delay=min(30,delay*2)

def start():
    global thread
    if thread and thread.is_alive():return
    stop_event.clear();thread=threading.Thread(target=loop,daemon=True,name="studio-local-relay");thread.start()

def stop():
    stop_event.set();disconnect()
    if thread and thread.is_alive():thread.join(timeout=1)
