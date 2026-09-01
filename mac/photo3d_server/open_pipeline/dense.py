"""Involucri sui binari OpenMVS e traduzione del loro stdout in PROGRESS.

I binari stampano già le loro percentuali: qui si riscrivono nel formato che la coda legge,
esattamente come odm_job.py fa con le percentuali di NodeODM.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Callable

PERCENTUALE = re.compile(r"\b(\d{1,3})%")
LIVELLI = {"preview": "3", "medium": "2", "high": "1"}


def percentuale(riga: str) -> float | None:
    m = PERCENTUALE.search(riga)
    if not m:
        return None
    valore = float(m.group(1))
    return valore if 0.0 <= valore <= 100.0 else None


def opzioni_densificazione(preset: str, cuda: bool) -> list[str]:
    opzioni = ["--resolution-level", LIVELLI.get(preset, "2")]
    if cuda:
        opzioni += ["--cuda-device", "0"]
    return opzioni


def opzioni_texture(preset: str) -> list[str]:
    """4096 in anteprima, 8192 altrove: una texture grande su un preset veloce è sprecata.

    Seam leveling SPENTO (globale e locale) e riempimento grigio scuro: verificato dal vivo
    il 2026-09-01 su una ciotola quasi nera — il livellamento di OpenMVS 2.4.0 sui valori
    vicini allo zero satura i canali (bordi psichedelici) e schiaccia le patch a nero pieno.
    Meglio qualche cucitura di tono che una texture inventata; i reperti scuri sono il nostro
    caso normale."""
    return ["--max-texture-size", "4096" if preset == "preview" else "8192",
            "--global-seam-leveling", "0", "--local-seam-leveling", "0",
            "--empty-color", "2105376"]


def esegui(binario: Path, argomenti: list[str], fase: str,
           log: Callable[[str], None], avanza: Callable[[str, float], None]) -> None:
    argv = [str(binario), *[str(a) for a in argomenti]]
    log("COMANDO " + " ".join(argv))
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, bufsize=1)
    ultima = -1.0
    for riga in proc.stdout:
        riga = riga.rstrip("\n")
        pct = percentuale(riga)
        if pct is not None and pct != ultima:
            ultima = pct
            avanza(fase, pct)
        else:
            log(riga)
    if proc.wait() != 0:
        raise RuntimeError("%s ha risposto %d" % (Path(argv[0]).name, proc.returncode))


def densifica(openmvs: Path, spazio: Path, preset: str, cuda: bool,
              log: Callable[[str], None], avanza: Callable[[str, float], None]) -> Path:
    """Da COLMAP a una nuvola densa. Ritorna il .mvs denso.

    `spazio` è lo spazio di lavoro COLMAP prodotto da `pycolmap.undistort_images`
    (il chiamante lo costruisce): contiene `images/` con le foto già raddrizzate a
    pinhole e `sparse/` col modello nello stesso sistema. InterfaceCOLMAP legge
    entrambi coi suoi valori di default — la cartella immagini è relativa a `-i` —
    quindi qui non serve mai indicargliela esplicitamente. Il chiamante legge anche
    `scene_dense.ply`, fratello del .mvs ritornato: OpenMVS lo scrive accanto, non
    lo dichiara qui.
    """
    scena = spazio / "scene.mvs"
    esegui(openmvs / "InterfaceCOLMAP",
           ["-i", spazio, "-o", scena],
           "buildDepthMaps", log, avanza)
    esegui(openmvs / "DensifyPointCloud",
           [scena, *opzioni_densificazione(preset, cuda), "-w", spazio],
           "buildDepthMaps", log, avanza)
    denso = spazio / "scene_dense.mvs"
    if not denso.is_file():
        raise RuntimeError("DensifyPointCloud non ha prodotto %s" % denso.name)
    return denso
