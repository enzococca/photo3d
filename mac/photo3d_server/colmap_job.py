"""Elaborazione con COLMAP + OpenMVS + Open3D — il motore gratuito per gli oggetti.

Gira nell'interprete del motore (`engines/open/py/.venv`), non in quello del server, perché
Open3D non pubblica la wheel per Python 3.13. Parla lo stesso protocollo degli altri motori:
righe "PROGRESS <fase> <pct>" su stdout e metashape/result.json alla fine, così server e app
non distinguono i tre motori.

La percentuale è PER FASE, da 0 a 100 dentro ogni passo: è il nome della fase a dire a che punto
siamo, come fa Metashape.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

ESTENSIONI = (".jpg", ".jpeg", ".png", ".tif", ".tiff")
# la densificazione scrive mappe di profondità e nuvole intermedie: circa 40 MB per foto,
# misurato su sessioni da 12 MP, più 2 GB di margine per mesh e texture.
MB_PER_FOTO = 40
MARGINE_BYTE = 2 * 1024**3


def progress(fase: str, pct: float) -> None:
    print("PROGRESS %s %.1f" % (fase, pct), flush=True)


def info(msg: str) -> None:
    print("INFO " + msg, flush=True)


def comando(argv: list[str]) -> None:
    """Ogni comando esterno si stampa prima di eseguirlo: è ciò che rende il registro leggibile."""
    print("COMANDO " + " ".join(str(a) for a in argv), flush=True)


def trova_foto(session_dir: Path) -> list[Path]:
    foto = []
    for p in sorted((Path(session_dir) / "photos").iterdir()):
        if p.name.startswith("."):      # gli AppleDouble ._* degli exFAT
            continue
        if p.suffix.lower() in ESTENSIONI:
            foto.append(p)
    return foto


def usa_maschere(session_dir: Path) -> bool:
    """Come per ODM: le maschere valgono solo se l'utente ha isolato un oggetto col tocco."""
    try:
        sess = json.loads((Path(session_dir) / "session.json").read_text())
    except (OSError, ValueError):
        return False
    return bool(sess.get("useMasks")) and sess.get("objectPoint") is not None


def spazio_sufficiente(session_dir: Path, n_foto: int) -> tuple[bool, str]:
    """(basta, ragione se no). Fermarsi ora costa un secondo; scoprirlo a metà notte costa la notte."""
    servono = n_foto * MB_PER_FOTO * 1024**2 + MARGINE_BYTE
    libero = shutil.disk_usage(session_dir).free
    if libero >= servono:
        return True, ""
    return False, ("spazio insufficiente: servono circa %.1f GB, liberi %.1f GB"
                   % (servono / 1024**3, libero / 1024**3))


def scrivi_risultato(ms_dir: Path, outputs: dict, stats: dict, scala: dict | None) -> dict:
    result: dict = {"outputs": outputs, "stats": stats}
    if scala:
        result["scale"] = scala
    (Path(ms_dir) / "result.json").write_text(json.dumps(result, indent=2))
    print("RESULT " + json.dumps(result), flush=True)
    return result


def main() -> int:
    session_dir = Path(os.environ["PHOTO3D_SESSION_DIR"])
    preset = os.environ.get("PHOTO3D_PRESET", "medium")
    openmvs = Path(os.environ["PHOTO3D_OPENMVS"])
    info("motore open, preset %s, cartella %s" % (preset, session_dir))
    raise SystemExit("pipeline non ancora collegata")  # Task 16 la completa


if __name__ == "__main__":
    sys.exit(main())
