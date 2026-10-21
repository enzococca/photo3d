"""Il motore PyArchInit Photogrammetry (ppg), installato a parte come il motore open e SAM2.

Il motore ha già il contratto dei motori di Photo3D (`pyarchinit_photogrammetry.integrations.
photo3d`: PHOTO3D_SESSION_DIR, righe PROGRESS, prodotti e result.json in metashape/). Qui si
decide solo dove sta e come lanciarlo, in quest'ordine:

1. PHOTO3D_PPG: un eseguibile scelto a mano (l'app o un interprete Python che ha il pacchetto);
2. quello installato da qui: sul Mac e su Linux il pacchetto di PyPI in un venv 3.12 fatto con uv,
   su Windows lo zip dell'app pubblicato su GitHub (c'è anche per ARM64, dove PyPI non ha
   pycolmap né Open3D);
3. sul Mac, l'app già messa in Applicazioni dal DMG.

L'app impacchettata esegue uno script senza finestra con `--run script.py argomenti` (dalla 1.1.0),
come Metashape con `-r`; l'interprete del venv lo esegue direttamente. Lo script è `ppg_job.py`,
in `lavoro_ppg/`. Il manifest si scrive PER ULTIMO, come per gli altri motori.
"""
from __future__ import annotations

import datetime
import json
import os
import platform
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable, Optional

from . import install, registry

REPO = "enzococca/pyarchinit-photogrammetry"
ULTIMA = "https://api.github.com/repos/%s/releases/latest" % REPO
# mesh: Open3D per il modello; fast: il nucleo nativo (PatchMatch), che le app portano già
PACCHETTO = "pyarchinit-photogrammetry[mesh,fast]"
NOME_APP = "PyArchInit Photogrammetry"
VERSIONE_MINIMA = (1, 1)      # la prima con `--run` nell'app impacchettata
# quanto scarica, circa: le wheel (pycolmap, Open3D, OpenCV, rasterio…) o lo zip dell'app
PESO_MB = {"darwin": 400, "win32": 480, "linux": 450}

Log = Callable[[str], None]


def cartella() -> Path:
    return registry.radice() / "ppg"


def python_ppg() -> Path:
    venv = cartella() / "py" / ".venv"
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def script_lavoro() -> Path:
    """Lo script che il motore esegue: un file, perché l'app impacchettata vuole un percorso.
    Sta in una cartella da solo: chi esegue un file mette la sua cartella in testa a sys.path, e
    accanto ai moduli del server `queue.py` coprirebbe il `queue` della libreria standard."""
    return Path(__file__).resolve().parent.parent / "lavoro_ppg" / "ppg_job.py"


def manifest() -> Optional[dict]:
    p = cartella() / "manifest.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text())
    except ValueError:
        return None


def _app_del_mac() -> Optional[Path]:
    for radice in (Path("/Applications"), Path.home() / "Applications"):
        exe = radice / (NOME_APP + ".app") / "Contents" / "MacOS" / NOME_APP
        if exe.is_file():
            return exe
    return None


def _e_app(exe: Path) -> bool:
    """L'app impacchettata (vuole --run), oppure un interprete Python."""
    return not exe.name.lower().startswith("python")


def eseguibile() -> Optional[tuple[Path, bool]]:
    """(eseguibile, è l'app) del motore da usare, o None se non c'è."""
    scelto = os.environ.get("PHOTO3D_PPG")
    if scelto:
        p = Path(scelto).expanduser()
        if p.suffix == ".app":
            p = p / "Contents" / "MacOS" / NOME_APP
        return (p, _e_app(p)) if p.is_file() else None
    m = manifest()
    if m is not None:
        if m.get("modo") == "zip":
            exe = cartella() / "app" / m.get("eseguibile", "")
            if exe.is_file():
                return exe, True
        elif python_ppg().is_file():
            return python_ppg(), False
    if sys.platform == "darwin":
        app = _app_del_mac()
        if app is not None:
            return app, True
    return None


def available() -> bool:
    return eseguibile() is not None


def comando(sessione: str, preset: str) -> list[str]:
    trovato = eseguibile()
    if trovato is None:
        raise RuntimeError("Motore PyArchInit non installato sul server")
    exe, app = trovato
    return [str(exe)] + (["--run"] if app else []) + [str(script_lavoro()), sessione, preset]


def descrizione() -> str:
    """Per l'intestazione del registro: che cosa ha fatto davvero il lavoro."""
    trovato = eseguibile()
    if trovato is None:
        return "non installato"
    m = manifest() or {}
    versione = m.get("versione")
    return "%s%s" % (trovato[0], " (%s)" % versione if versione else "")


def modo_installazione(chiave: Optional[str] = None, macchina: Optional[str] = None) -> Optional[str]:
    """«pypi», «zip», o None dove non si può: pycolmap pubblica solo le wheel Apple Silicon sul
    Mac, e per Linux ARM le wheel stanno solo nei rilasci del motore."""
    chiave = chiave or install.chiave_piattaforma()
    macchina = (macchina or platform.machine()).lower()
    if chiave == "win32":
        return "zip"
    if chiave == "darwin":
        return "pypi" if macchina == "arm64" else None
    return "pypi" if macchina in ("x86_64", "amd64") else None


def installabile() -> tuple[bool, str]:
    if modo_installazione() is not None:
        return True, ""
    if sys.platform == "darwin":
        return False, "Su questo Mac non è disponibile: il motore esiste solo per Apple Silicon."
    return False, ("Su questo Linux (%s) non si installa da qui: le wheel di pycolmap e Open3D per ARM "
                   "stanno nei rilasci di %s." % (platform.machine(), REPO))


def nome_zip(macchina: Optional[str] = None) -> str:
    """L'asset senza versione nel nome: è sempre quello dell'ultimo rilascio."""
    arm = (macchina or platform.machine()).lower() in ("arm64", "aarch64")
    return "PyArchInit-Photogrammetry-windows-%s.zip" % ("arm64" if arm else "x64")


def _rilascio() -> dict:
    richiesta = urllib.request.Request(ULTIMA, headers={"User-Agent": "Photo3D",
                                                       "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(richiesta, timeout=60) as r:
        return json.load(r)


def _versione(tag: str) -> tuple[int, ...]:
    numeri = []
    for parte in tag.lstrip("v").split("."):
        cifre = "".join(c for c in parte if c.isdigit())
        numeri.append(int(cifre or 0))
    return tuple(numeri)


def _installa_pypi(log: Log, esegui) -> dict:
    uv = install.trova_uv(log)
    esegui([uv, "python", "install", "3.12"], log)
    log("PROGRESS install 10")
    venv = cartella() / "py" / ".venv"
    shutil.rmtree(venv, ignore_errors=True)       # un tentativo a metà non deve bloccare il seguente
    esegui([uv, "venv", "--python", "3.12", str(venv)], log)
    log("PROGRESS install 20")
    esegui([uv, "pip", "install", "--python", str(python_ppg()), PACCHETTO], log)
    log("PROGRESS install 90")
    return {"modo": "pypi", "versione": versione_installata()}


def versione_installata() -> str:
    """Chiesta all'interprete del venv: se il motore non si importa, l'installazione non vale."""
    esito = subprocess.run(
        [str(python_ppg()), "-c", "import pyarchinit_photogrammetry as p; print(p.__version__)"],
        capture_output=True, text=True, timeout=300)
    if esito.returncode != 0:
        raise RuntimeError("il motore installato non si importa: " + (esito.stderr or "").strip()[-400:])
    return esito.stdout.strip()


def _installa_zip(log: Log, scaricatore, rilascio: Callable[[], dict], macchina: Optional[str]) -> dict:
    info = rilascio()
    tag = str(info.get("tag_name", ""))
    if _versione(tag)[:2] < VERSIONE_MINIMA:
        raise RuntimeError("l'ultimo rilascio del motore (%s) non sa ancora lavorare senza finestra" % tag)
    nome = nome_zip(macchina)
    asset = next((a for a in info.get("assets", []) if a.get("name") == nome), None)
    if asset is None:
        raise RuntimeError("nel rilascio %s manca %s" % (tag, nome))
    digest = str(asset.get("digest") or "")
    if not digest.startswith("sha256:"):
        raise RuntimeError("GitHub non dà lo sha256 di %s: non lo installo senza poterlo verificare" % nome)
    log("PROGRESS install 5")
    cache = cartella() / "_cache"
    cache.mkdir(parents=True, exist_ok=True)
    archivio = cache / nome
    archivio.unlink(missing_ok=True)
    scaricatore(asset["browser_download_url"], archivio, digest.split(":", 1)[1], log)
    log("PROGRESS install 70")
    dove = cartella() / "app"
    shutil.rmtree(dove, ignore_errors=True)
    dove.mkdir(parents=True)
    with zipfile.ZipFile(archivio) as z:
        z.extractall(dove)
    archivio.unlink(missing_ok=True)
    exe = next((p for p in dove.rglob(NOME_APP + ".exe") if p.is_file()), None)
    if exe is None:
        raise RuntimeError("nello zip non c'è «%s.exe»" % NOME_APP)
    log("PROGRESS install 95")
    return {"modo": "zip", "versione": tag.lstrip("v"), "eseguibile": exe.relative_to(dove).as_posix(),
            "asset": nome, "sha256": digest.split(":", 1)[1]}


def installa(log: Log, esegui: Optional[Callable[[list[str], Log], None]] = None,
             scaricatore: Optional[Callable[[str, Path, str, Log], None]] = None,
             rilascio: Optional[Callable[[], dict]] = None,
             piattaforma: Optional[str] = None, macchina: Optional[str] = None) -> dict:
    modo = modo_installazione(piattaforma, macchina)
    if modo is None:
        raise RuntimeError(installabile()[1])
    esegui = esegui or install._esegui
    scaricatore = scaricatore or install.scarica
    cartella().mkdir(parents=True, exist_ok=True)
    # da qui in poi l'installazione è «a metà»: il manifest torna solo alla fine
    (cartella() / "manifest.json").unlink(missing_ok=True)
    if modo == "zip":
        dati = _installa_zip(log, scaricatore, rilascio or _rilascio, macchina)
    else:
        dati = _installa_pypi(log, esegui)
    dati.update(piattaforma=piattaforma or install.chiave_piattaforma(),
                data=datetime.datetime.now().astimezone().isoformat(timespec="seconds"))
    (cartella() / "manifest.json").write_text(json.dumps(dati, indent=2))
    log("INFO motore PyArchInit %s installato in %s" % (dati.get("versione", "?"), cartella()))
    log("PROGRESS install 100")
    return dati


def rimuovi() -> None:
    shutil.rmtree(cartella(), ignore_errors=True)


def sistema_prodotti(cartella_ms: Path) -> None:
    """Il motore chiama la texture `model_texture.jpg`; il server e le app la cercano come
    `model.jpg`, accanto a model.obj e model.mtl. Si rinomina e si corregge il .mtl."""
    texture = cartella_ms / "model_texture.jpg"
    mtl = cartella_ms / "model.mtl"
    if not texture.is_file():
        return
    texture.replace(cartella_ms / "model.jpg")
    if mtl.is_file():
        testo = mtl.read_text(encoding="utf-8", errors="replace")
        mtl.write_text(testo.replace("model_texture.jpg", "model.jpg"), encoding="utf-8")
