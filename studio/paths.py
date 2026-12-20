"""Separate installed program files from the user's persistent data."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("STUDIO_HOME") or ROOT).resolve()
DATA = HOME / "data"
