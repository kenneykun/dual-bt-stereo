"""Where files live, both from source and inside a frozen exe."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "DualBTStereo"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bundle_dir() -> Path:
    """Directory holding read-only assets (exe temp dir when frozen)."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    """Writable directory for config + logs (must survive a restart)."""
    if is_frozen():
        base = Path(os.environ.get("APPDATA") or Path.home()) / APP_NAME
    else:
        base = Path(__file__).resolve().parent.parent / "configs"
    base.mkdir(parents=True, exist_ok=True)
    return base


def resource(rel: str) -> Path:
    return bundle_dir() / rel
