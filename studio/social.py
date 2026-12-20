"""Official upload adapters. No browser automation or embedded account secrets."""
import os
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx

PLATFORMS = ("youtube", "instagram", "tiktok")
CHUNK = 32 * 1024 * 1024


class UploadError(Exception):
    """Provider rejected a request before publication."""


class UncertainUpload(Exception):
    """The provider may have accepted a request; do not automatically repost."""


def env(key):
    return os.getenv(key, "").strip()


def configured(platform):
    if platform == "youtube":
        return bool(env("YOUTUBE_ACCESS_TOKEN") or all(env(k) for k in (
            "YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN")))
    if platform == "instagram":
        return bool(env("INSTAGRAM_ACCESS_TOKEN") and re.fullmatch(r"\d+", env("INSTAGRAM_USER_ID")))
    return bool(env("TIKTOK_ACCESS_TOKEN"))


def token(platform, client):
    if platform == "youtube" and all(env(k) for k in (
            "YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN")):
        response = client.post("https://oauth2.googleapis.com/token", data={
            "client_id": env("YOUTUBE_CLIENT_ID"), "client_secret": env("YOUTUBE_CLIENT_SECRET"),
            "refresh_token": env("YOUTUBE_REFRESH_TOKEN"), "grant_type": "refresh_token"})
        return required(payload(response, "Google OAuth"), "access_token")
    return env(platform.upper()+"_ACCESS_TOKEN")


def required(data, field):
    value = data.get(field)
    if not isinstance(value, str) or not value:
        raise UncertainUpload("Resposta da plataforma incompleta; confira a conta antes de reenviar.")
    return value


def payload(response, service, final=False):
    # Never include upstream body, URL, credentials or access token in errors/logs.
    if not 200 <= response.status_code < 300:
        if final or response.status_code >= 500:
            raise UncertainUpload(f"{service}: HTTP {response.status_code}. Confira a plataforma antes de reenviar.")
        raise UploadError(f"{service}: HTTP {response.status_code}. Confira permissões, validade do token e limites.")
    try:
        result = response.json()
        if not isinstance(result, dict):
            raise ValueError()
    except ValueError as exc:
        raise UncertainUpload(f"{service}: resposta inválida; confira a plataforma.") from exc
    return result


def safe_url(url, hosts, prefix):
    p = urlsplit(url)
    if p.scheme != "https" or p.hostname not in hosts or p.username or p.password or p.port not in (None, 443) or not p.path.startswith(prefix):
        raise UncertainUpload("URL de transferência inválida retornada pela plataforma.")
    return url


def bearer(value):
    return {"Authorization": "Bearer "+value}


def youtube(client, job, path, progress):
    auth = bearer(token("youtube", client))
    size = path.stat().st_size
    progress("Preparando upload ao YouTube…")
    metadata = {"snippet": {"title": job["title"], "description": job["caption"], "categoryId": "24"},
                "status": {"privacyStatus": job["privacy"], "selfDeclaredMadeForKids": job["made_for_kids"]}}
    response = client.post("https://www.googleapis.com/upload/youtube/v3/videos",
        params={"uploadType":"resumable","part":"snippet,status"}, headers={**auth,
        "X-Upload-Content-Type":"video/mp4","X-Upload-Content-Length":str(size)}, json=metadata)
    if not 200 <= response.status_code < 300:
        payload(response,"YouTube")
    url = safe_url(response.headers.get("Location",""), {"www.googleapis.com","youtube.googleapis.com"}, "/upload/")
    progress("Enviando MP4 ao YouTube…")
    with path.open("rb") as f:
        # One streamed request using the initialized resumable session. On interruption,
        # report uncertain rather than opening a new session and risking duplicate posts.
        response = client.put(url, headers={**auth,"Content-Type":"video/mp4",
            "Content-Length":str(size),"Content-Range":f"bytes 0-{size-1}/{size}"}, content=f)
    result = payload(response, "YouTube", final=True)
    ident = required(result,"id")
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", ident):
        raise UncertainUpload("ID do YouTube inválido. Confira o YouTube Studio.")
    return {"status":"submitted","remote_id":ident,"url":"https://www.youtube.com/watch?v="+ident,
            "message":"Upload aceito pelo YouTube. Confira processamento e direitos autorais no Studio."}


def instagram(client, job, path, progress):
    auth = bearer(token("instagram", client))
    # Facebook Login for Business supports local resumable uploads to Instagram.
    version = env("INSTAGRAM_GRAPH_VERSION") or "v26.0"
    if not re.fullmatch(r"v\d+\.\d+", version):
        raise UploadError("Versão da Graph API inválida.")
    base = "https://graph.facebook.com/"+version
    account = env("INSTAGRAM_USER_ID")
    progress("Criando contêiner do Reel…")
    data = payload(client.post(f"{base}/{account}/media", headers=auth, data={
        "media_type":"REELS","upload_type":"resumable","caption":job["caption"],"share_to_feed":"true"}), "Instagram")
    ident = required(data,"id")
    if not ident.isdigit():
        raise UncertainUpload("ID do contêiner do Instagram inválido.")
    url = safe_url(data.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{version}/{ident}",
                   {"rupload.facebook.com"}, "/ig-api-upload/")
    progress("Enviando MP4 ao Instagram…")
    size = path.stat().st_size
    with path.open("rb") as f:
        result = payload(client.post(url, headers={"Authorization":"OAuth "+auth["Authorization"][7:],
            "offset":"0","file_size":str(size),"Content-Length":str(size),"Content-Type":"application/octet-stream"}, content=f), "Instagram")
    if result.get("success") is not True:
        raise UploadError("Instagram não confirmou o envio do vídeo.")
    progress("Instagram está processando o Reel…")
    for _ in range(60):
        result = payload(client.get(f"{base}/{ident}", headers=auth, params={"fields":"status_code"}), "Instagram")
        status = result.get("status_code")
        if status == "FINISHED":
            break
        if status in ("ERROR","EXPIRED"):
            raise UploadError("Instagram não conseguiu processar o Reel.")
        time.sleep(5)
    else:
        raise UploadError("Instagram não concluiu o processamento; a publicação não foi solicitada.")
    progress("Publicando Reel…")
    result = payload(client.post(f"{base}/{account}/media_publish", headers=auth,
        data={"creation_id":ident}), "Instagram", final=True)
    post = required(result,"id")
    return {"status":"published","remote_id":post,"message":"Reel publicado no Instagram."}


def tiktok_data(response, final=False):
    result = payload(response,"TikTok",final=final)
    code = result.get("error",{}).get("code")
    if code != "ok":
        # Provider's error code is useful, but only if it is a simple identifier.
        code = code if isinstance(code,str) and re.fullmatch(r"[a-zA-Z0-9_]{1,80}",code) else "desconhecido"
        raise (UncertainUpload if final else UploadError)(f"TikTok: {code}. Confira permissões e limites.")
    if not isinstance(result.get("data"),dict):
        raise UncertainUpload("TikTok respondeu sem dados.")
    return result["data"]


def tiktok_status(client, ident):
    result = tiktok_data(client.post("https://open.tiktokapis.com/v2/post/publish/status/fetch/",
        headers=bearer(token("tiktok",client)),json={"publish_id":ident}))
    status=result.get("status")
    if status == "SEND_TO_USER_INBOX":
        return {"status":"draft","message":"Rascunho enviado. Abra a notificação na caixa de entrada do TikTok e finalize a publicação."}
    if status == "PUBLISH_COMPLETE":
        return {"status":"published","message":"TikTok confirmou a publicação."}
    if status == "FAILED":
        return {"status":"error","message":"TikTok informou falha no processamento. Confira a conta antes de repetir."}
    return {"status":"processing","message":"TikTok está processando o envio. Atualize o status depois."}


def tiktok(client, job, path, progress):
    auth = bearer(token("tiktok",client))
    size = path.stat().st_size
    chunk = min(size,CHUNK)
    count = size//chunk
    progress("Criando rascunho no TikTok…")
    result = tiktok_data(client.post("https://open.tiktokapis.com/v2/post/publish/inbox/video/init/",
        headers=auth,json={"source_info":{"source":"FILE_UPLOAD","video_size":size,"chunk_size":chunk,"total_chunk_count":count}}))
    ident = required(result,"publish_id")
    url = safe_url(required(result,"upload_url"),{"open-upload.tiktokapis.com"},"/")
    # Persist publish_id before transfer so status can be checked after interruptions.
    progress("Enviando MP4 ao TikTok…",remote_id=ident)
    with path.open("rb") as f:
        for i in range(count):
            start=i*chunk
            end=size if i==count-1 else start+chunk
            body=f.read(end-start)
            response=client.put(url,headers={"Content-Type":"video/mp4","Content-Length":str(len(body)),
                "Content-Range":f"bytes {start}-{end-1}/{size}"},content=body)
            if response.status_code != (201 if i==count-1 else 206):
                raise UncertainUpload(f"TikTok: upload HTTP {response.status_code}. Consulte o status antes de reenviar.")
    progress("Aguardando confirmação do TikTok…",remote_id=ident)
    for _ in range(12):
        result=tiktok_status(client,ident)
        if result["status"]!="processing":
            break
        time.sleep(5)
    return {**result,"remote_id":ident}


def upload(job, path: Path, progress):
    with httpx.Client(timeout=httpx.Timeout(180,connect=20),follow_redirects=False) as client:
        return {"youtube":youtube,"instagram":instagram,"tiktok":tiktok}[job["platform"]](client,job,path,progress)


def check_tiktok(ident):
    with httpx.Client(timeout=20,follow_redirects=False) as client:
        return tiktok_status(client,ident)
