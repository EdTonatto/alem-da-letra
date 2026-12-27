"""Prevent two local engines from mutating one Studio data directory."""
import os
from contextlib import contextmanager
from pathlib import Path

@contextmanager
def exclusive(home):
    p=Path(home)/"data"/"studio-worker.lock"
    p.parent.mkdir(parents=True,exist_ok=True)
    with p.open("a+b") as f:
        if f.tell()==0:f.write(b"0");f.flush()
        f.seek(0)
        try:
            if os.name=="nt":
                import msvcrt
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as exc:
            raise SystemExit("Já existe um Studio/worker usando esta pasta de dados. Feche-o antes de iniciar outro.") from exc
        try:yield
        finally:
            f.seek(0)
            if os.name=="nt":msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(f.fileno(),fcntl.LOCK_UN)
