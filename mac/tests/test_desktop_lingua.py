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


def test_le_righe_del_registro_prendono_il_colore_da_quel_che_dicono():
    c = desktop.classifica_riga
    assert c("PROGRESS install 45") == "avanzamento"
    assert c("COMANDO uv venv --python 3.12") == "comando"
    assert c("ERRORE sha256 diverso da quello atteso") == "errore"
    assert c("Traceback (most recent call last):") == "errore"
    assert c("Installazione non avviata: timeout") == "errore"
    assert c("Metashape: non trovato (percorso atteso x)") == "avviso"
    assert c("Motore open: non installato") == "avviso"
    assert c("INFO motore open installato in /x") == "ok"
    assert c("Server avviato sulla porta 8765, cartella V:\\Photo3D") == "ok"
    assert c("I20260901 undistorters.cc:205] Undistorting image [251/322]") == ""


def test_il_riassunto_dell_installazione_dice_lo_stato_col_suo_colore():
    r = desktop.riassunto_installazione
    assert r(None, False) == ("Non installato", "avviso")
    assert r(None, True) == ("Installato", "ok")
    assert r({"stato": "fermo"}, True) == ("Installato", "ok")
    testo, tag = r({"stato": "in corso", "percentuale": 45.0, "messaggio": "COMANDO uv pip install torch"}, False)
    assert tag == "corso" and testo.startswith("Installazione in corso · 45%") and "uv pip install torch" in testo
    testo, tag = r({"stato": "fallito", "messaggio": "uv non trovato e non scaricabile"}, False)
    assert tag == "errore" and testo == "Problema: uv non trovato e non scaricabile"
    # fallita una volta ma poi installata (o a mano): conta quel che c'è su disco
    assert r({"stato": "fallito", "messaggio": "x"}, True) == ("Installato", "ok")
    # in inglese
    assert r(None, False, lambda x: desktop.traduci(x, "en")) == ("Not installed", "avviso")


def test_cloudflared_si_scarica_da_solo_fra_gli_strumenti(tmp_path, monkeypatch):
    """«Manca cloudflared: scaricalo da GitHub» era un muro: ora lo prende la finestra."""
    monkeypatch.setenv("PHOTO3D_ENGINES", str(tmp_path / "Photo3D" / "engines"))
    assert desktop.nome_cloudflared("Windows", "AMD64") == "cloudflared-windows-amd64.exe"
    # Windows ARM (Parallels su Mac): non esiste un arm64, si usa amd64 in emulazione
    assert desktop.nome_cloudflared("Windows", "ARM64") == "cloudflared-windows-amd64.exe"
    assert desktop.nome_cloudflared("Linux", "aarch64") == "cloudflared-linux-arm64"
    assert desktop.nome_cloudflared("Darwin", "arm64") == "cloudflared-darwin-arm64.tgz"
    chieste = []

    def finto(url, dest):
        chieste.append(url)
        dest.write_bytes(b"x" * 1_500_000)

    monkeypatch.setattr(desktop.platform, "system", lambda: "Linux")
    monkeypatch.setattr(desktop.platform, "machine", lambda: "x86_64")
    percorso = desktop.scarica_cloudflared(scarica=finto)
    assert chieste == [desktop.CLOUDFLARED_RELEASE + "cloudflared-linux-amd64"]
    assert Path(percorso) == tmp_path / "Photo3D" / "strumenti" / "cloudflared"
    assert Path(percorso).stat().st_mode & 0o111
    # e da lì in poi eseguibile() lo trova anche se non sta nel PATH
    monkeypatch.setattr(desktop.shutil, "which", lambda nome: None)
    assert desktop.eseguibile(["cloudflared", "cloudflared.exe"]) == percorso
    # un file monco non resta in giro
    import pytest
    with pytest.raises(RuntimeError):
        desktop.scarica_cloudflared(scarica=lambda url, dest: dest.write_bytes(b"corto"))
    assert not Path(percorso).exists()

