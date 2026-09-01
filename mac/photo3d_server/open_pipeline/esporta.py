"""Ultimo passo: applica la scala e scrive i file che le app già sanno aprire."""
from __future__ import annotations

from pathlib import Path

import numpy as np


def nomi_uscita(ms_dir: Path) -> dict[str, Path]:
    return {"model": Path(ms_dir) / "model.obj", "pointCloud": Path(ms_dir) / "nuvola.ply"}


def applica_fattore_ai_punti(punti: np.ndarray, fattore: float | None) -> np.ndarray:
    """Il fattore è un numero puro: si applica alla fine, dopo che la scala è stata misurata
    sulla nuvola grezza (vedi scala.py)."""
    if not fattore:
        return punti
    return np.asarray(punti) * float(fattore)


def applica_fattore(geometria, fattore: float | None) -> None:
    """Scala in loco una geometria Open3D (nuvola o mesh) attorno all'origine."""
    if not fattore:
        return
    geometria.scale(float(fattore), center=(0.0, 0.0, 0.0))
