"""photo3d-server."""
import os
import subprocess
from pathlib import Path


def _versione() -> str:
    """La versione del RILASCIO (quella del tag), non un numero fisso nel codice.

    Era «0.1.0» dal primo giorno, e nei dettagli tecnici dell'app sembrava di avere un server
    vecchio anche appena aggiornato. Chi impacchetta (l'app del Mac, i pacchetti Windows e Linux)
    scrive `_versione.py` accanto a questo file; da un clone del repository si chiede a git.
    """
    forzata = os.environ.get("PHOTO3D_VERSION", "").strip().lstrip("v")
    if forzata:
        return forzata
    try:
        from ._versione import VERSIONE          # scritto da chi impacchetta
        if VERSIONE:
            return str(VERSIONE).lstrip("v")
    except ImportError:
        pass
    try:
        qui = Path(__file__).resolve().parent
        esito = subprocess.run(["git", "-C", str(qui), "describe", "--tags", "--always", "--dirty"],
                               capture_output=True, text=True, timeout=3)
        if esito.returncode == 0 and esito.stdout.strip():
            return esito.stdout.strip().lstrip("v")
    except (OSError, subprocess.SubprocessError):
        pass
    return "0.0.0-sviluppo"


VERSION = _versione()
