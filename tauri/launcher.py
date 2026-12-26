"""Start the unchanged FastAPI backend with per-component import paths."""
import os
import runpy
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root))
for component in os.environ.get("STUDIO_MODULE_PATHS", "").split(os.pathsep):
    if component:
        sys.path.append(component)

from studio.modular_desktop import read_settings, acquire_data_lock

# Keep the lock alive until the backend exits. No two modular processes may own
# the same database. The shell additionally detects a running legacy Electron.
lock = acquire_data_lock()
os.environ.update(read_settings())
sys.argv = [str(root / "run.py"), "--desktop"]
runpy.run_path(str(root / "run.py"), run_name="__main__")
