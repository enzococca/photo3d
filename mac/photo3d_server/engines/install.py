"""Installa il motore open in una cartella con interprete proprio.

Cinque passi sempre uguali: trova uv, crea il venv 3.12, installa le wheel, scarica i binari
OpenMVS verificandone lo sha256, scrive il manifest. Il manifest si scrive PER ULTIMO: è la
bandiera di 'installato', e un'installazione a metà non deve poter esistere.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import platform
import shutil
import tarfile
import threading
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

from . import registry

PYCOLMAP = "4.1.1"
OPEN3D = "0.19.0"
OPENMVS = "2.4.0"
BASE_MVS = "https://github.com/cdcseacave/openMVS/releases/download/v%s/" % OPENMVS

# nome del file e sha256 come pubblicati da GitHub per la release v2.4.0 (verificati 2026-09-01)
BINARI = {
    "darwin": ("OpenMVS_macOS_arm64.zip",
               "3d4c616c97031b1ab6e2eecb0ddd5614fb99513c0782a32c9350602faf38799b"),
    "win32": ("OpenMVS_Windows_x64.zip",
              "0c31660c15c9ebc4c106873cf67564d9570d404aef7a6403451da1b6178b2167"),
    "linux": ("OpenMVS_Ubuntu_x64.zip",
              "7104ae1ddd6ca38fbca9e0e4a70b20af59e21e0b497eb7181c864fbf38ca8d00"),
}
PESO_MB = {"darwin": 220, "win32": 145, "linux": 670}
# Tutte le versioni sono fissate: quelle di numpy e pillow sono le collaudate il 2026-09-01.
# Le wheel arrivano da PyPI su https con versioni puntuali ma senza sha256 fissato come per lo
# zip OpenMVS: rischio accettato e documentato (PyPI non permette il ritiro-e-sostituzione di
# una versione pubblicata).
PACCHETTI = ["pycolmap==" + PYCOLMAP, "open3d==" + OPEN3D, "numpy==2.5.2", "pillow==12.3.0"]

Log = Callable[[str], None]


def chiave_piattaforma() -> str:
    if sys.platform == "darwin":
        return "darwin"
    if os.name == "nt":
        return "win32"
    return "linux"


def cuda_presente() -> bool:
    return sys.platform != "darwin" and shutil.which("nvidia-smi") is not None


def binario_supporta_cuda(openmvs: Path) -> bool:
    """La build CPU non conosce --cuda-device: passarglielo la farebbe esplodere.
    Si chiede al binario stesso, dopo lo scompattamento."""
    densify = openmvs / ("DensifyPointCloud.exe" if os.name == "nt" else "DensifyPointCloud")
    if not densify.is_file():
        return False
    try:
        esito = subprocess.run([str(densify), "--help"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return "--cuda-device" in (esito.stdout + esito.stderr)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for blocco in iter(lambda: fh.read(1 << 20), b""):
            h.update(blocco)
    return h.hexdigest()


def scarica(url: str, dest: Path, sha: str, log: Log) -> None:
    """Solo https, e il file si tiene solo se la firma corrisponde."""
    if not url.startswith("https://"):
        raise RuntimeError("scaricamento rifiutato, non è https: " + url)
    log("INFO scarico %s" % url)
    tmp = dest.with_name(dest.name + ".parziale")
    with urllib.request.urlopen(url, timeout=300) as risposta, open(tmp, "wb") as out:
        shutil.copyfileobj(risposta, out)
    trovato = _sha256(tmp)
    if trovato != sha:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("sha256 diverso da quello atteso per %s: %s" % (dest.name, trovato))
    tmp.replace(dest)
    log("INFO verificato %s" % dest.name)


UV_RELEASE = "https://github.com/astral-sh/uv/releases/latest/download/"


def nome_uv() -> str:
    """L'archivio di uv per questa macchina, com'è pubblicato su GitHub."""
    arm = platform.machine().lower() in ("arm64", "aarch64")
    chiave = chiave_piattaforma()
    if chiave == "darwin":
        return "uv-aarch64-apple-darwin.tar.gz" if arm else "uv-x86_64-apple-darwin.tar.gz"
    if chiave == "win32":
        return "uv-aarch64-pc-windows-msvc.zip" if arm else "uv-x86_64-pc-windows-msvc.zip"
    return "uv-aarch64-unknown-linux-gnu.tar.gz" if arm else "uv-x86_64-unknown-linux-gnu.tar.gz"


def uv_scaricato() -> Path:
    return registry.radice() / "uv" / ("uv.exe" if os.name == "nt" else "uv")


def scarica_uv(log: Log) -> str:
    """uv dal suo sito, nella cartella dei motori: su Windows e Linux nessuno ce l'ha, e senza
    non si installa niente. Si prende l'ultima versione, come fa l'app del Mac."""
    nome = nome_uv()
    dove = uv_scaricato().parent
    dove.mkdir(parents=True, exist_ok=True)
    archivio = dove / nome
    log("INFO scarico uv (%s)" % nome)
    richiesta = urllib.request.Request(UV_RELEASE + nome, headers={"User-Agent": "Photo3D"})
    with urllib.request.urlopen(richiesta, timeout=60) as r, open(archivio, "wb") as f:
        shutil.copyfileobj(r, f)
    if nome.endswith(".zip"):
        with zipfile.ZipFile(archivio) as z:
            z.extractall(dove)
    else:
        with tarfile.open(archivio) as t:
            t.extractall(dove)
    archivio.unlink(missing_ok=True)
    # l'archivio ha una cartella dentro (uv-x86_64-…/uv): si porta su l'eseguibile
    for trovato in dove.rglob("uv.exe" if os.name == "nt" else "uv"):
        if trovato.is_file() and trovato != uv_scaricato():
            trovato.replace(uv_scaricato())
            break
    if not uv_scaricato().is_file():
        raise RuntimeError("uv non trovato nell'archivio scaricato")
    uv_scaricato().chmod(0o755)
    return str(uv_scaricato())


_LUCCHETTO_UV = threading.Lock()


def trova_uv(log: Log) -> str:
    with _LUCCHETTO_UV:           # due installazioni insieme non devono scaricare uv due volte
        candidati = [
            uv_scaricato(),                                            # quello scaricato da qui
            Path.home() / "Library/Application Support/Photo3D/uv",   # quello che scarica l'app Mac
            Path.home() / ".local/bin/uv",
            Path("/opt/homebrew/bin/uv"),
            Path("/usr/local/bin/uv"),
        ]
        nel_path = shutil.which("uv")
        if nel_path:
            return nel_path
        for c in candidati:
            if c.is_file():
                return str(c)
        try:
            return scarica_uv(log)
        except (OSError, RuntimeError) as exc:
            raise RuntimeError("uv non trovato e non scaricabile (%s). Installalo con: curl -LsSf https://astral.sh/uv/install.sh | sh" % exc)


def _esegui(argv: list[str], log: Log) -> None:
    log("COMANDO " + " ".join(argv))
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, bufsize=1)
    assert proc.stdout is not None
    for riga in proc.stdout:
        log(riga.rstrip("\n"))
    if proc.wait() != 0:
        raise RuntimeError("%s ha risposto %d" % (Path(argv[0]).name, proc.returncode))


def _appiattisci(cartella: Path) -> None:
    """Gli zip di OpenMVS hanno una cartella sola dentro: se ne porta su il contenuto."""
    voci = list(cartella.iterdir())
    if len(voci) == 1 and voci[0].is_dir():
        interna = voci[0]
        for v in list(interna.iterdir()):
            v.rename(cartella / v.name)
        interna.rmdir()


def installa(log: Log, solo_scarica: bool = False,
             esegui: Callable[[list[str], Log], None] | None = None,
             scaricatore: Callable[[str, Path, str, Log], None] | None = None) -> dict:
    ok, ragione = registry.installabile()
    if not ok:
        raise RuntimeError(ragione)
    esegui = esegui or _esegui
    scaricatore = scaricatore or scarica

    dove = registry.cartella_open()
    cache = dove / "_cache"
    cache.mkdir(parents=True, exist_ok=True)

    uv = trova_uv(log)
    esegui([uv, "python", "install", "3.12"], log)
    log("PROGRESS install 10")

    nome, sha = BINARI[chiave_piattaforma()]
    zip_path = cache / nome
    if not zip_path.is_file():
        scaricatore(BASE_MVS + nome, zip_path, sha, log)
    else:
        # Verifica il file cache: potrebbe essere corrotto, modificato o disk corruption
        trovato = _sha256(zip_path)
        if trovato != sha:
            log("INFO file cache corrotto o modificato, scarico di nuovo")
            zip_path.unlink()
            scaricatore(BASE_MVS + nome, zip_path, sha, log)
    log("PROGRESS install 45")

    if solo_scarica:
        prep = cache / "prep"
        esegui([uv, "venv", "--seed", "--python", "3.12", str(prep)], log)
        py = prep / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        esegui([str(py), "-m", "pip", "download", "-d", str(cache / "wheels"), *PACCHETTI], log)
        shutil.rmtree(prep, ignore_errors=True)
        log("INFO cache pronta in %s: da qui l'installazione funziona senza rete" % cache)
        log("PROGRESS install 100")
        return {"soloScarica": True, "cache": str(cache)}

    # Invalida il manifest solo qui, prima della prima operazione che muta il motore.
    # Cache e download non invalidano l'installazione: il manifest sopravvive a loro.
    (dove / "manifest.json").unlink(missing_ok=True)

    venv = dove / "py" / ".venv"
    # un venv rimasto da un tentativo andato a metà fa fallire «uv venv» («already exists»,
    # Windows 2026-10-07): si riparte da pulito, i pacchetti si rimettono comunque
    shutil.rmtree(venv, ignore_errors=True)
    esegui([uv, "venv", "--relocatable", "--python", "3.12", str(venv)], log)
    log("PROGRESS install 55")
    argomenti = [uv, "pip", "install", "--python", str(registry.python_open())]
    ruota = cache / "wheels"
    if ruota.is_dir():
        argomenti += ["--no-index", "--find-links", str(ruota)]
    esegui(argomenti + PACCHETTI, log)
    log("PROGRESS install 85")

    mvs = registry.openmvs_dir()
    shutil.rmtree(mvs, ignore_errors=True)
    mvs.mkdir(parents=True)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(mvs)
    _appiattisci(mvs)
    for voce in mvs.rglob("*"):
        if voce.is_file() and voce.suffix in ("", ".sh"):
            voce.chmod(0o755)
    if sys.platform == "darwin":
        # senza questo Gatekeeper blocca i binari presi da uno zip e il motore non parte mai
        esegui(["/usr/bin/xattr", "-dr", "com.apple.quarantine", str(mvs)], log)
    log("PROGRESS install 95")

    dati = {
        "pycolmap": PYCOLMAP,
        "open3d": OPEN3D,
        "openmvs": OPENMVS,
        "piattaforma": chiave_piattaforma(),
        # nvidia-smi da solo non basta: le build auto-installate sono CPU, serve chiederlo al binario
        "cuda": cuda_presente() and binario_supporta_cuda(mvs),
        "sha256": sha,
        "data": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    (dove / "manifest.json").write_text(json.dumps(dati, indent=2))
    log("INFO motore open installato in %s" % dove)
    log("PROGRESS install 100")
    return dati


def rimuovi() -> None:
    shutil.rmtree(registry.cartella_open(), ignore_errors=True)
