"""Private companion access: a separate loopback listener behind Tailscale Serve.

Never expose the desktop's ephemeral session header to a remote browser.
Only Serve's verified personal identity + a paired, hashed session can access data.
"""
import base64
import hashlib
import io
import os
import re
import secrets
import sqlite3
import time
import uuid
from contextlib import closing
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from .paths import DATA, ROOT

router = APIRouter()
COOKIE = "__Host-studio-mobile"
PAIR_TTL = 300
SESSION_TTL = 30 * 86400
PUBLIC_ASSETS = {
    "/manifest.webmanifest", "/sw.js", "/favicon.ico",
    "/static/style.css", "/static/mobile.css", "/static/mobile-pair.js",
    "/static/app-icon.png", "/static/pwa-192.png", "/static/pwa-512.png",
    "/static/mobile-offline.html",
}
STATIC = ROOT / "static"


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def port():
    return int(os.getenv("STUDIO_MOBILE_PORT") or 0)


def is_mobile(request):
    server = request.scope.get("server") or ("", 0)
    return bool(port() and server[1] == port())


def database():
    DATA.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DATA / "mobile.sqlite3", timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def setup():
    with closing(database()) as db, db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS config (id INTEGER PRIMARY KEY CHECK(id=1), origin TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS pairing (id INTEGER PRIMARY KEY CHECK(id=1), hash TEXT NOT NULL, expires INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS devices (id TEXT PRIMARY KEY, label TEXT NOT NULL, identity TEXT NOT NULL,
                hash TEXT NOT NULL UNIQUE, created INTEGER NOT NULL, expires INTEGER NOT NULL);
        """)


def origin():
    with closing(database()) as db:
        row = db.execute("SELECT origin FROM config WHERE id=1").fetchone()
        return row["origin"] if row else ""


def valid_origin(value):
    value = value.strip().rstrip("/")
    try:
        parsed = urlsplit(value)
    except ValueError:
        raise HTTPException(400, "Endereço HTTPS inválido.") from None
    if (parsed.scheme != "https" or not re.fullmatch(
            r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+\.ts\.net", parsed.netloc)
            or parsed.path or parsed.query or parsed.fragment):
        raise HTTPException(400, "Informe o endereço HTTPS do Tailscale Serve (nome do PC e tailnet, terminando em .ts.net).")
    return value


def admin(request):
    if is_mobile(request) or not os.getenv("STUDIO_TOKEN"):
        raise HTTPException(403, "Configure o acesso exclusivamente no aplicativo Windows.")


def identity(request):
    return request.headers.get("tailscale-user-login", "").strip()[:320]


def device(request):
    token = request.cookies.get(COOKIE, "")
    if not token or len(token) > 120 or not identity(request):
        return None
    with closing(database()) as db:
        return db.execute("SELECT id,label,identity FROM devices WHERE hash=? AND identity=? AND expires>?",
                          (digest(token), identity(request), int(time.time()))).fetchone()


def reject(message, status=403):
    return JSONResponse({"detail": message}, status_code=status)


def authorize(request):
    """Return a denial/redirect or None. Called before ANY route, including files."""
    configured = origin()
    # Serve terminates TLS and injects a validated identity, stripping spoofed
    # headers. Funnel has no identity. The listener is never bound to the LAN.
    if not configured or not identity(request):
        return reject("Acesso mobile desativado ou conexão fora da rede privada Tailscale.")
    host = request.headers.get("host", "")
    if host not in {urlsplit(configured).netloc, f"127.0.0.1:{port()}", f"localhost:{port()}"}:
        return reject("Endereço do Studio não autorizado.")
    path, method = request.url.path, request.method
    if path.startswith(("/api/mobile/admin", "/api/desktop")):
        return reject("Disponível apenas no desktop.")
    if (method not in {"GET", "HEAD"} or path.startswith("/api/usage/")) and (
        request.headers.get("origin") != configured or request.headers.get("x-studio-client") != "local"
    ):
        # Same-origin GET requests sometimes omit Origin. Usage reads retain
        # the existing custom-header requirement, with Origin optional for GET.
        if not (method == "GET" and path.startswith("/api/usage/") and
                request.headers.get("origin") is None and request.headers.get("x-studio-client") == "local"):
            return reject("Origem não autorizada.")
    if method in {"GET", "HEAD"} and (path in PUBLIC_ASSETS or path == "/mobile/pair"):
        return None
    if method == "POST" and path == "/api/mobile/pair":
        return None
    if not device(request):
        if method == "GET" and path == "/":
            return RedirectResponse("/mobile/pair", status_code=303)
        return reject("Sessão mobile expirada. Pareie novamente pelo PC.", 401)
    return None


class Configuration(BaseModel):
    origin: str = Field(max_length=250)


class Pair(BaseModel):
    code: str = Field(min_length=20, max_length=120)
    label: str = Field(min_length=1, max_length=80)


@router.get("/api/mobile/admin")
def configuration(request: Request):
    admin(request)
    with closing(database()) as db, db:
        db.execute("DELETE FROM devices WHERE expires<=?", (int(time.time()),))
        devices = [dict(row) for row in db.execute("SELECT id,label,identity,created,expires FROM devices ORDER BY created DESC")]
    return {"available": bool(port()), "port": port(), "origin": origin(), "devices": devices}


@router.put("/api/mobile/admin")
def configure(request: Request, config: Configuration):
    admin(request)
    if not port():
        raise HTTPException(409, "Porta mobile indisponível. Libere a porta 8768 e reinicie o Studio.")
    value = valid_origin(config.origin) if config.origin.strip() else ""
    with closing(database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute("SELECT origin FROM config WHERE id=1").fetchone()
        if not previous or previous["origin"] != value:
            db.execute("DELETE FROM devices")
            db.execute("DELETE FROM pairing")
        db.execute("INSERT OR REPLACE INTO config VALUES (1,?)", (value,))
    return configuration(request)


@router.post("/api/mobile/admin/pair")
def create_pair(request: Request):
    admin(request)
    configured = origin()
    if not configured or not port():
        raise HTTPException(409, "Ative o acesso mobile primeiro.")
    code = secrets.token_urlsafe(24)
    expires = int(time.time()) + PAIR_TTL
    with closing(database()) as db, db:
        db.execute("INSERT OR REPLACE INTO pairing VALUES (1,?,?)", (digest(code), expires))
    # The fragment is not sent in requests, logs or referrers.
    url = configured + "/mobile/pair#code=" + code
    qr = None
    try:
        import qrcode
        image = qrcode.make(url)
        out = io.BytesIO()
        image.save(out, format="PNG")
        qr = "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()
    except ImportError:
        pass  # Manual code is usable on existing source installs.
    return {"code": code, "url": url, "expires": expires, "qr": qr}


@router.delete("/api/mobile/admin/devices/{id}")
def revoke(request: Request, id: uuid.UUID):
    admin(request)
    with closing(database()) as db, db:
        db.execute("DELETE FROM devices WHERE id=?", (str(id),))
    return {"ok": True}


@router.get("/mobile/pair")
def pair_page(request: Request):
    if not is_mobile(request):
        raise HTTPException(404, "Página disponível na conexão mobile.")
    return FileResponse(STATIC / "mobile-pair.html")


@router.post("/api/mobile/pair")
def pair(request: Request, body: Pair):
    if not is_mobile(request) or not identity(request):
        raise HTTPException(403, "Conexão mobile necessária.")
    now = int(time.time())
    token = secrets.token_urlsafe(32)
    with closing(database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT hash,expires FROM pairing WHERE id=1").fetchone()
        if not row or row["expires"] <= now or not secrets.compare_digest(row["hash"], digest(body.code.strip())):
            raise HTTPException(401, "Código inválido ou expirado. Gere um novo no PC.")
        db.execute("DELETE FROM pairing")
        db.execute("DELETE FROM devices WHERE expires<=?", (now,))
        db.execute("INSERT INTO devices VALUES (?,?,?,?,?,?)",
                   (str(uuid.uuid4()), body.label.strip() or "Celular", identity(request), digest(token), now, now + SESSION_TTL))
    response = JSONResponse({"ok": True})
    response.set_cookie(COOKIE, token, max_age=SESSION_TTL, secure=True, httponly=True, samesite="strict", path="/")
    return response


@router.get("/api/mobile/session")
def session(request: Request):
    current = device(request) if is_mobile(request) else None
    return {"mobile": is_mobile(request), "label": current["label"] if current else None}


@router.post("/api/mobile/logout")
def logout(request: Request):
    if not is_mobile(request):
        raise HTTPException(403, "Conexão mobile necessária.")
    current = device(request)
    if current:
        with closing(database()) as db, db:
            db.execute("DELETE FROM devices WHERE id=?", (current["id"],))
    response = JSONResponse({"ok": True})
    response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict", path="/")
    return response


@router.get("/manifest.webmanifest")
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


@router.get("/sw.js")
def service_worker():
    return FileResponse(STATIC / "sw.js", media_type="application/javascript")
