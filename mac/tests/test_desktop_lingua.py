"""La finestra Windows/Linux parla italiano o inglese secondo il sistema."""
import re
from pathlib import Path

from photo3d_server import desktop


def test_traduzioni():
    assert desktop.traduci("Avvia", "it") == "Avvia"
    assert desktop.traduci("Avvia", "en") == "Start"
    assert desktop.traduci("Server avviato sulla porta %d, cartella %s", "en") % (8765, "x") == "Server started on port 8765, folder x"
    assert desktop.traduci("testo sconosciuto", "en") == "testo sconosciuto"
    assert all(v for v in desktop.TRADUZIONI.values())


def test_lingua_del_sistema():
    assert desktop.lingua_sistema({"PHOTO3D_LINGUA": "it"}, "Linux") == "it"
    assert desktop.lingua_sistema({"PHOTO3D_LINGUA": "en"}, "Windows") == "en"
    assert desktop.lingua_sistema({"LANG": "it_IT.UTF-8"}, "Linux") == "it"
    assert desktop.lingua_sistema({"LANG": "de_DE.UTF-8"}, "Linux") == "en"
    assert desktop.lingua_sistema({"LC_ALL": "it_IT", "LANG": "en_US"}, "Linux") == "it"


def test_ogni_stringa_avvolta_ha_la_traduzione():
    """Chi aggiunge un'etichetta con _() deve aggiungere anche l'inglese."""
    sorgente = (Path(desktop.__file__)).read_text(encoding="utf-8")
    avvolte = set(re.findall(r'_\("((?:[^"\\]|\\.)*)"', sorgente))
    avvolte = {a.replace("\\n", "\n").replace("\\'", "'") for a in avvolte}
    mancanti = {a for a in avvolte if a not in desktop.TRADUZIONI and "%" not in a[:0]}
    # la stringa di cloudflared è spezzata su due righe nel sorgente: si controlla a parte
    mancanti = {m for m in mancanti if not m.startswith("Manca cloudflared")}
    assert not mancanti, mancanti
    assert "Manca cloudflared: scaricalo da\nhttps://github.com/cloudflare/cloudflared/releases" in desktop.TRADUZIONI
    # e la parte "Cloudflare" resta riconoscibile in entrambe le lingue: il codice la confronta
    assert desktop.traduci("Cloudflare (subito)", "en").startswith("Cloudflare")


def test_senza_console_il_server_parte_lo_stesso(tmp_path, monkeypatch):
    """PyInstaller senza console: sys.stdout è None e uvicorn, coi suoi log di serie, non
    partiva (sys.stdout.isatty()). I flussi diventano il file di registro e uvicorn va senza
    la sua configurazione dei log."""
    import sys
    from photo3d_server import desktop
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    registro = tmp_path / "cartella" / "photo3d-finestra.log"
    desktop.assicura_flussi(registro)
    assert sys.stdout is not None and sys.stderr is not None
    print("riga di prova")
    sys.stdout.flush()
    assert "riga di prova" in registro.read_text(encoding="utf-8")
    from fastapi import FastAPI
    conf = desktop.configurazione_uvicorn(FastAPI(), 8799)
    assert conf.port == 8799 and conf.log_config is None and conf.use_colors is False
