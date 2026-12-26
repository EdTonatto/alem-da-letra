"""Bounded, sanitized diagnostics for the local AI Wizard."""
import json
import threading
from datetime import datetime, timezone
from .diagnostics import redact

_lock = threading.Lock()

def safe(value, key="", limit=1500):
    value=str(value or "")
    if key:
        value=value.replace(key,"[REDACTED]")
    return redact(value,limit)

def read(path):
    try:
        rows=json.loads(path.read_text(encoding="utf-8"))
        return rows if isinstance(rows,list) else []
    except (OSError,ValueError):
        return []

def append(path, *, key="", **fields):
    row={"time":datetime.now(timezone.utc).isoformat()}
    for name,value in fields.items():
        row[name]=value if isinstance(value,(int,float,bool)) else safe(value,key)
    with _lock:
        try:
            path.parent.mkdir(parents=True,exist_ok=True)
            rows=(read(path)+[row])[-60:]
            temp=path.with_suffix(".tmp")
            temp.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf-8")
            temp.replace(path)
        except OSError:
            pass  # Diagnostics must not obscure the original provider error.
    return row

class PipelineError(ValueError):
    pass
