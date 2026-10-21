"""Dove vive il motore open, e se c'è davvero.

Il motore non sta nel venv del server: ha una cartella sua con dentro il proprio interprete,
come Metashape che gira nel suo Python 3.9. Qui ci sono solo percorsi e controlli, niente lavoro.
"""
from __future__ import annotations

import json
import os
import platform
import sys
from pathlib import Path

NOMI = ("metashape", "odm", "open", "ppg")


def radice() -> Path:
    """Cartella dei motori. Sovrascrivibile con PHOTO3D_ENGINES (lo usano i test)."""
    if os.environ.get("PHOTO3D_ENGINES"):
        return Path(os.environ["PHOTO3D_ENGINES"]).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Photo3D" / "engines"
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Photo3D" / "engines"
    return Path.home() / ".photo3d" / "engines"


def cartella_open() -> Path:
    return radice() / "open"


def python_open() -> Path:
    venv = cartella_open() / "py" / ".venv"
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def openmvs_dir() -> Path:
    return cartella_open() / "openmvs"


def manifest() -> dict | None:
    """Il manifest è la bandiera di 'installato': si scrive per ultimo, e se è illeggibile
    l'installazione va rifatta invece di essere usata a metà."""
    p = cartella_open() / "manifest.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text())
    except ValueError:
        return None


def available(nome: str) -> bool:
    if nome == "ppg":
        from . import ppg

        return ppg.available()
    if nome != "open":
        return True  # metashape e odm hanno controlli propri (Settings / nodo raggiungibile)
    return manifest() is not None and python_open().is_file() and openmvs_dir().is_dir()


def installabile() -> tuple[bool, str]:
    """(si può installare qui, ragione se no)."""
    if sys.platform == "darwin" and platform.machine() != "arm64":
        return False, ("Su questo Mac non è disponibile: pycolmap pubblica solo la versione "
                       "Apple Silicon, non quella Intel.")
    if not (sys.platform == "darwin" or os.name == "nt" or sys.platform.startswith("linux")):
        return False, "Piattaforma non supportata: %s" % sys.platform
    return True, ""
