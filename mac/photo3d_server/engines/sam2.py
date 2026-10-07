"""Il riconoscimento oggetto (SAM2) installato a parte, come il motore gratuito.

L'eseguibile di Windows e Linux non porta torch (centinaia di MB, e su Linux la versione di PyPI
vuole CUDA): le maschere si scaricano su richiesta in una cartella con interprete proprio, come
fa l'app del Mac col suo ambiente. Stessi passi del motore open: uv, venv 3.12, le wheel (torch
CPU su Windows e Linux, quello di PyPI sul Mac che usa Metal), i pesi verificati con lo sha256,
e il manifest scritto PER ULTIMO. Il server poi fa girare le maschere in quell'interprete
(`photo3d_server.masks_job`), non nel suo.
"""
from __future__ import annotations

import datetime
import json
import os
import shutil
from pathlib import Path
from typing import Callable

from . import install, registry

MODELLO = "sam2.1_s.pt"
PESI_URL = "https://github.com/ultralytics/assets/releases/download/v8.3.0/" + MODELLO
# sha256 del file pubblicato da Ultralytics (verificato il 2026-10-07, 92.319.866 byte)
PESI_SHA = "60f9e43f1307be192eef341437e02c40f32cd61cf36a97a203a0998a2952873a"
# l'indice delle wheel di PyTorch senza CUDA: su Windows e Linux quelle di PyPI pesano fino a
# 2,5 GB e senza una NVIDIA non servono a niente
INDICE_CPU = "https://download.pytorch.org/whl/cpu"
TORCH = ["torch>=2.2", "torchvision>=0.17"]
RESTO = ["ultralytics>=8.3", "numpy>=1.26", "pillow>=10"]
# quanto scarica, circa: torch CPU, ultralytics con le sue dipendenze, i pesi
PESO_MB = {"darwin": 400, "win32": 500, "linux": 500}

Log = Callable[[str], None]


def cartella() -> Path:
    return registry.radice() / "sam2"


def python_sam2() -> Path:
    venv = cartella() / "py" / ".venv"
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def pesi() -> Path:
    return cartella() / "weights" / MODELLO


def manifest() -> dict | None:
    p = cartella() / "manifest.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text())
    except ValueError:
        return None


def available() -> bool:
    """Installato davvero: manifest, interprete e pesi. Il manifest da solo non basta."""
    return manifest() is not None and python_sam2().is_file() and pesi().is_file()


def installa(log: Log, esegui: Callable[[list[str], Log], None] | None = None,
             scaricatore: Callable[[str, Path, str, Log], None] | None = None,
             piattaforma: str | None = None) -> dict:
    esegui = esegui or install._esegui
    scaricatore = scaricatore or install.scarica
    chiave = piattaforma or install.chiave_piattaforma()
    dove = cartella()
    dove.mkdir(parents=True, exist_ok=True)
    # da qui in poi l'installazione è «a metà»: il manifest torna solo alla fine
    (dove / "manifest.json").unlink(missing_ok=True)

    uv = install.trova_uv(log)
    esegui([uv, "python", "install", "3.12"], log)
    log("PROGRESS install 10")
    venv = dove / "py" / ".venv"
    shutil.rmtree(venv, ignore_errors=True)          # un tentativo a metà non deve bloccare il seguente
    esegui([uv, "venv", "--python", "3.12", str(venv)], log)
    log("PROGRESS install 20")
    pip = [uv, "pip", "install", "--python", str(python_sam2())]
    # due passi: prima torch dal suo indice (CPU dove serve), poi il resto da PyPI, che non
    # tocca il torch già installato. Con un indice solo uv preferirebbe PyPI, e su Linux arriverebbe CUDA.
    esegui(pip + (["--index-url", INDICE_CPU] if chiave != "darwin" else []) + TORCH, log)
    log("PROGRESS install 60")
    esegui(pip + RESTO, log)
    log("PROGRESS install 85")

    pesi().parent.mkdir(parents=True, exist_ok=True)
    if not pesi().is_file() or install._sha256(pesi()) != PESI_SHA:
        pesi().unlink(missing_ok=True)
        scaricatore(PESI_URL, pesi(), PESI_SHA, log)
    log("PROGRESS install 95")

    dati = {
        "modello": MODELLO,
        "sha256": PESI_SHA,
        "piattaforma": chiave,
        "cpu": chiave != "darwin",
        "data": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    (dove / "manifest.json").write_text(json.dumps(dati, indent=2))
    log("INFO riconoscimento oggetto (SAM2) installato in %s" % dove)
    log("PROGRESS install 100")
    return dati


def rimuovi() -> None:
    shutil.rmtree(cartella(), ignore_errors=True)
