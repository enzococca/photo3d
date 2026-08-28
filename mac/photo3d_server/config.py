from __future__ import annotations

import os
import socket
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Optional

PRESET_NAMES = ("preview", "medium", "high")
DEFAULT_PORT = 8765
DEFAULT_METASHAPE = Path("/Applications/MetashapePro.app/Contents/MacOS/MetashapePro")
FALLBACK_ROOT = Path.home() / "Pictures" / "Photo3D"
MIN_FREE_BYTES = 2 * 1024**3
SERVICE_TYPE = "_photo3d._tcp.local."


def _home_device() -> int:
    try:
        return Path.home().stat().st_dev
    except OSError:
        return -1


def external_volumes(volumes_dir: Path = Path("/Volumes"), system_dev: Optional[int] = None) -> list[Path]:
    """Volumi montati in /Volumes diversi dal disco di sistema e scrivibili."""
    if system_dev is None:
        system_dev = _home_device()
    if not volumes_dir.is_dir():
        return []
    found: list[Path] = []
    for entry in sorted(volumes_dir.iterdir()):
        if entry.is_symlink() or not entry.is_dir():
            continue
        if not os.access(entry, os.W_OK):
            continue
        try:
            if entry.stat().st_dev == system_dev:
                continue
        except OSError:
            continue
        found.append(entry)
    return found


def resolve_root(
    explicit: Optional[str] = None,
    env: Optional[Mapping[str, str]] = None,
    volumes_dir: Path = Path("/Volumes"),
    system_dev: Optional[int] = None,
) -> Path:
    env = os.environ if env is None else env
    if explicit:
        return Path(explicit).expanduser()
    if env.get("PHOTO3D_ROOT"):
        return Path(env["PHOTO3D_ROOT"]).expanduser()
    volumes = external_volumes(volumes_dir, system_dev)
    if volumes:
        return volumes[0] / "Photo3D"
    return FALLBACK_ROOT


def default_service_name() -> str:
    return socket.gethostname().split(".")[0] or "Mac"


@dataclass
class Settings:
    root: Path
    port: int = DEFAULT_PORT
    metashape_app: Path = DEFAULT_METASHAPE
    service_name: str = field(default_factory=default_service_name)
    min_free_bytes: int = MIN_FREE_BYTES

    @property
    def metashape_available(self) -> bool:
        return self.metashape_app.is_file() and os.access(self.metashape_app, os.X_OK)
