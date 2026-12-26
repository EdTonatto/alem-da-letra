"""Local-only bridge for the modular Windows shell, preserving Electron data."""
import ctypes
import json
import os
import re
import shutil
import uuid
from pathlib import Path
from ctypes import wintypes

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from .paths import HOME, DATA

router = APIRouter(prefix="/api/desktop/modular")
KEYS = {"HEYGEN_API_KEY", "OPENAI_API_KEY", "OPENAI_ADMIN_KEY", "OPENAI_MODEL",
        "WHISPER_MODEL", "YOUTUBE_ACCESS_TOKEN", "YOUTUBE_CLIENT_ID",
        "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN", "INSTAGRAM_USER_ID",
        "INSTAGRAM_ACCESS_TOKEN", "TIKTOK_ACCESS_TOKEN", "STUDIO_SYNC_TOKEN"}

def acquire_data_lock():
    import msvcrt
    HOME.mkdir(parents=True, exist_ok=True)
    f = (HOME / "modular.lock").open("a+b")
    f.seek(0)
    if not f.read(1):
        f.write(b"0"); f.flush()
    f.seek(0)
    try:
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        f.close()
        raise RuntimeError("A biblioteca já está em uso por outra instância.") from None
    return f

def validate(values):
    if not isinstance(values, dict):
        raise ValueError("Configuração inválida.")
    result = {}
    for key, value in values.items():
        if key not in KEYS or value in (None, ""):
            continue
        if not isinstance(value, str) or len(value) > (4096 if key.startswith(("YOUTUBE", "INSTAGRAM", "TIKTOK")) else 500) or re.search(r'[\s"\x00-\x1f\']', value):
            raise ValueError("Valor inválido para " + key)
        if key == "STUDIO_SYNC_TOKEN" and len(value) < 32:
            raise ValueError("Token Cloud deve ter ao menos 32 caracteres.")
        if key.endswith("_MODEL") and not re.fullmatch(r"[A-Za-z0-9_.:-]{1,100}", value):
            raise ValueError("Modelo inválido.")
        result[key] = value
    return result

class Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]

def dpapi(value, encrypt):
    if os.name != "nt":
        raise RuntimeError("O armazenamento protegido requer Windows.")
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    buffer = (ctypes.c_ubyte * len(value)).from_buffer_copy(value)
    source = Blob(len(value), buffer)
    destination = Blob()
    method = crypt.CryptProtectData if encrypt else crypt.CryptUnprotectData
    method.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                       ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    method.restype = wintypes.BOOL
    if not method(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(destination)):
        raise RuntimeError("Não foi possível acessar as credenciais protegidas do Windows.")
    try:
        return ctypes.string_at(destination.pbData, destination.cbData)
    finally:
        kernel.LocalFree.argtypes = [ctypes.c_void_p]
        kernel.LocalFree.restype = ctypes.c_void_p
        kernel.LocalFree(destination.pbData)

def read_settings():
    path = HOME / "credentials.bin"
    if not path.exists():
        return {}
    return validate(json.loads(dpapi(path.read_bytes(), False).decode("utf-8")))

def write_settings(values):
    path = HOME / "credentials.bin"
    temp = path.with_suffix(".tmp")
    temp.write_bytes(dpapi(json.dumps(validate(values), ensure_ascii=False).encode("utf-8"), True))
    os.replace(temp, path)

def authorize(request):
    from . import mobile
    if not os.getenv("STUDIO_MODULAR") or mobile.is_mobile(request) or not os.getenv("STUDIO_TOKEN"):
        raise HTTPException(403, "Disponível apenas no Studio Modular.")

def require_idle():
    from . import app, video_routes, media_routes, social_routes
    active = {"queued", "running", "analyzing", "rendering", "uploading"}
    # The shell independently checks every job category before stopping.
    if any(p.get("status") in active for p in [*app.jobs(), *video_routes.all_projects(), *media_routes.jobs(), *social_routes.activity()]):
        raise HTTPException(409, "Aguarde os trabalhos em andamento.")

@router.post("/settings")
def settings(request: Request, values: dict):
    authorize(request)
    require_idle()
    try:
        write_settings({**read_settings(), **validate(values)})
    except (ValueError, RuntimeError):
        raise HTTPException(400, "Não foi possível salvar as credenciais. Verifique os valores.") from None
    return True

@router.post("/data")
def data(request: Request):
    authorize(request)
    os.startfile(str(HOME))
    return True

class Preferences(BaseModel):
    keepRunning: bool
    startLogin: bool

def preferences():
    try:
        result = json.loads((HOME / "mobile-preferences.json").read_text(encoding="utf-8"))
        return {"keepRunning": result.get("keepRunning") is True, "startLogin": result.get("startLogin") is True}
    except (OSError, ValueError):
        return {"keepRunning": False, "startLogin": False}

@router.get("/preferences")
def get_preferences(request: Request):
    authorize(request)
    return preferences()

@router.put("/preferences")
def put_preferences(request: Request, value: Preferences):
    authorize(request)
    import winreg
    exe = os.environ.get("STUDIO_MODULAR_EXE")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
        if value.startLogin:
            if not exe:
                raise HTTPException(500, "Executável não localizado.")
            winreg.SetValueEx(key, "AlemDaLetraModular", 0, winreg.REG_SZ, f'"{exe}" --background')
        else:
            try:
                winreg.DeleteValue(key, "AlemDaLetraModular")
            except FileNotFoundError:
                pass
    result = {"keepRunning": value.keepRunning or value.startLogin, "startLogin": value.startLogin}
    tmp = HOME / "mobile-preferences.tmp"
    tmp.write_text(json.dumps(result), encoding="utf-8")
    os.replace(tmp, HOME / "mobile-preferences.json")
    return result

class ImportRequest(BaseModel):
    source: str

@router.post("/import")
def import_data(request: Request, value: ImportRequest):
    authorize(request)
    require_idle()
    from . import app, video_routes
    source = Path(value.source).resolve()
    src = source / "data"
    if not (source / "run.py").is_file() or not (src / "history.sqlite3").is_file() or src == DATA.resolve():
        raise HTTPException(400, "Selecione a pasta do Studio antigo, com run.py e data.")
    if app.jobs() or video_routes.all_projects() or any(p.name not in {"history.sqlite3", "mobile.sqlite3"} for p in DATA.iterdir()):
        raise HTTPException(409, "Importação permitida apenas em uma biblioteca vazia.")
    if any(p.is_symlink() or (getattr(p, "is_junction", lambda: False)()) for p in src.rglob("*")):
        raise HTTPException(400, "A pasta contém links ou junções não permitidos.")
    from dotenv import dotenv_values
    old = validate(dict(dotenv_values(source / ".env"))) if (source / ".env").is_file() else {}
    settings = {**old, **read_settings()}
    # Validate encryption before the data swap; preserve original and existing backup.
    if settings:
        dpapi(json.dumps(settings).encode(), True)
    stage = HOME / ("import-" + uuid.uuid4().hex)
    backup = HOME / (stage.name + "-backup")
    try:
        shutil.copytree(src, stage)
        DATA.rename(backup)
        try:
            stage.rename(DATA)
            if settings:
                write_settings(settings)
        except Exception:
            if DATA.exists():
                DATA.rename(stage)
            backup.rename(DATA)
            raise
    except Exception:
        raise HTTPException(500, "Falha na importação; os arquivos originais foram preservados.") from None
    finally:
        if stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
    return True
