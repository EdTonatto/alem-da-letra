"""Produce independently verified, reproducible-layout ZIPs and a bundled manifest."""
import hashlib
import json
import sys
import zipfile
from pathlib import Path

MODULES = [
    ("core", "Runtime Python", True),
    ("media", "FFmpeg e FFprobe", True),
    ("renderer", "Motor HTML (Playwright)", True),
    ("transcription", "Transcrição local (Whisper)", False),
    ("chromium", "Navegador de renderização reserva", False),
    ("import-tools", "Ferramentas opcionais de importação", False),
]

def package(root, out, tag, manifest):
    result = []
    for ident, label, required in MODULES:
        folder = root / ident
        archive = out / (ident + ".zip")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for f in sorted(folder.rglob("*")):
                if f.is_file() and "__pycache__" not in f.parts and not f.name.endswith(".pyc"):
                    info = zipfile.ZipInfo(f.relative_to(folder).as_posix(), (2020, 1, 1, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    with f.open("rb") as src, z.open(info, "w") as dst:
                        import shutil
                        shutil.copyfileobj(src, dst)
        with archive.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        result.append(dict(id=ident, label=label, required=required, sha256=digest,
                           size=archive.stat().st_size,
                           url=f"https://github.com/EdTonatto/alem-da-letra/releases/download/{tag}/{archive.name}"))
    manifest.write_text(json.dumps(result, indent=2), encoding="utf-8")

if __name__ == "__main__":
    root, out, tag, manifest = sys.argv[1:]
    package(Path(root), Path(out), tag, Path(manifest))
