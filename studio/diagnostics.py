"""Minimal local diagnostics; never include credentials or request/response dumps."""
import os
import re
import traceback
from pathlib import Path

def redact(value, limit=1000):
    text = str(value or "")
    for name in ("OPENAI_API_KEY", "OPENAI_ADMIN_KEY", "HEYGEN_API_KEY", "HF_TOKEN", "HUGGING_FACE_HUB_TOKEN", "HF_HUB_TOKEN"):
        secret = os.getenv(name, "").strip()
        if secret:
            text = text.replace(secret, "[REDACTED]")
    text = re.sub(r"(?i)\bbearer\s+[^\s,;]+", "Bearer [REDACTED]", text)
    text = re.sub(r"\b(?:sk-(?:proj-)?|hf_)[A-Za-z0-9_-]{8,}\b", "[REDACTED]", text)
    text = re.sub(r"(?i)(https?://[^\s'\"]+?)\?[^\s'\"]+", r"\1?[REDACTED]", text)
    return " ".join(text.split())[:limit]

def describe(exc, stage):
    kind = type(exc).__name__
    message = redact(exc, 850) or "sem mensagem adicional"
    details = f"{stage}: {kind}: {message}"
    # No locals, raw HTTP responses, or source lines are included.
    frames = traceback.extract_tb(exc.__traceback__)
    lines = [details, "Pilha (arquivos, funções, linhas):"]
    lines += [f"  {Path(frame.filename).name}:{frame.lineno} — {frame.name}" for frame in frames]
    cause = exc.__cause__
    if cause is not None:
        lines.append(f"Causa: {type(cause).__name__}: {redact(cause, 500)}")
    return {"stage": stage, "type": kind, "message": message, "details": details, "log": "\n".join(lines)}
