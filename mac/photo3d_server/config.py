from __future__ import annotations

import os
import socket
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Optional

PRESET_NAMES = ("preview", "medium", "high")
ENGINE_NAMES = ("metashape", "odm", "open", "ppg")
DEFAULT_ODM_NODE = "http://127.0.0.1:3000"
DEFAULT_PORT = 8765
# Metashape: percorso da PHOTO3D_METASHAPE, altrimenti il default della piattaforma.
_METASHAPE_CANDIDATES = (
    Path("/Applications/MetashapePro.app/Contents/MacOS/MetashapePro"),          # macOS
    Path("C:/Program Files/Agisoft/Metashape Pro/metashape.exe"),                # Windows
    Path("C:/Program Files/Agisoft/Metashape/metashape.exe"),
    Path("/opt/metashape-pro/metashape.sh"),                                     # Linux
    Path("/usr/local/metashape-pro/metashape.sh"),
    Path.home() / "metashape-pro" / "metashape.sh",
)
DEFAULT_METASHAPE = (Path(os.environ["PHOTO3D_METASHAPE"]).expanduser()
                     if os.environ.get("PHOTO3D_METASHAPE")
                     else next((p for p in _METASHAPE_CANDIDATES if p.is_file()),
                               _METASHAPE_CANDIDATES[0]))
DEFAULT_SAM_WEIGHTS = Path("/Volumes/extesione4T/lagoi/Lagoi2026/scripts/maschere/sam2.1_s.pt")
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
    if os.name == "nt":
        # Windows: le unita' D:..Z: scrivibili fanno da "volumi esterni"
        import string
        return [Path(f"{letter}:/") for letter in string.ascii_uppercase[3:]
                if Path(f"{letter}:/").is_dir() and os.access(f"{letter}:/", os.W_OK)]
    if sys.platform.startswith("linux") and volumes_dir == Path("/Volumes"):
        # Linux: i dischi montati stanno in /media/<utente>, /run/media/<utente> o /mnt
        import getpass

        utente = getpass.getuser()
        trovati: list[Path] = []
        for radice in (Path("/media") / utente, Path(f"/run/media/{utente}"), Path("/media"), Path("/mnt")):
            if not radice.is_dir():
                continue
            for voce in sorted(radice.iterdir()):
                if voce.is_dir() and not voce.is_symlink() and os.access(voce, os.W_OK):
                    if voce not in trovati:
                        trovati.append(voce)
        return trovati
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


def destinations(current_root: Path, volumes_dir: Path = Path("/Volumes"), system_dev: Optional[int] = None) -> list[dict]:
    """Cartelle candidate per salvare: root corrente, volumi esterni, ~/Pictures/Photo3D."""
    import shutil

    seen: set[str] = set()
    out: list[dict] = []

    def add(path: Path, label: str, kind: str) -> None:
        rp = str(path)
        if rp in seen:
            return
        seen.add(rp)
        writable = _is_writable(path)
        free = shutil.disk_usage(_existing_ancestor(path)).free if writable else 0
        out.append({"path": rp, "label": label, "kind": kind, "freeBytes": free, "writable": writable})

    add(current_root, "Cartella attuale", "current")
    for vol in external_volumes(volumes_dir, system_dev):
        add(vol / "Photo3D", vol.name, "volume")
    add(FALLBACK_ROOT, "Foto del Mac", "home")
    return out


def _existing_ancestor(path: Path) -> Path:
    p = path
    while not p.exists() and p != p.parent:
        p = p.parent
    return p


def _is_writable(path: Path) -> bool:
    anc = _existing_ancestor(path)
    return anc.is_dir() and os.access(anc, os.W_OK)


def default_service_name() -> str:
    return socket.gethostname().split(".")[0] or "Mac"


def _token_da_ambiente() -> Optional[str]:
    """Token di accesso: env PHOTO3D_TOKEN, oppure il file ~/.photo3d_token.
    Se c'è, OGNI chiamata /api richiede Authorization: Bearer <token> — obbligatorio
    quando il server è esposto su Internet (tunnel HTTPS); in LAN si può non usarlo."""
    t = os.environ.get("PHOTO3D_TOKEN", "").strip()
    if t:
        return t
    percorso = Path.home() / ".photo3d_token"
    if percorso.is_file():
        t = percorso.read_text().strip()
        if t:
            return t
    return None


@dataclass
class Settings:
    root: Path
    port: int = DEFAULT_PORT
    metashape_app: Path = DEFAULT_METASHAPE
    service_name: str = field(default_factory=default_service_name)
    min_free_bytes: int = MIN_FREE_BYTES
    sam_weights: Path = DEFAULT_SAM_WEIGHTS
    odm_node: str = field(default_factory=lambda: os.environ.get("PHOTO3D_ODM_NODE", DEFAULT_ODM_NODE))
    token: Optional[str] = field(default_factory=lambda: _token_da_ambiente())

    @property
    def metashape_available(self) -> bool:
        return self.metashape_app.is_file() and os.access(self.metashape_app, os.X_OK)

    @property
    def masks_available(self) -> bool:
        if not self.sam_weights.is_file():
            return False
        import importlib.util

        return all(importlib.util.find_spec(m) is not None for m in ("torch", "ultralytics"))
