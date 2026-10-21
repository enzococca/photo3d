"""Il motore PyArchInit Photogrammetry: dove sta, come si installa (PyPI o zip dell'app), come si
lancia, e la texture rinominata come la cercano server e app."""
import io
import json
import os
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from photo3d_server.api import create_app
from photo3d_server.engines import ppg, registry
from photo3d_server.queue import ProcessingQueue

SID = "0F1B2C3D-0000-4000-8000-000000000001"
BODY = {"id": SID, "name": "Vaso", "createdAt": "2026-08-28T14:30:12Z", "preset": "high",
        "device": "iPhone 17 Pro", "engine": "ppg"}


@pytest.fixture(autouse=True)
def motori(tmp_path, monkeypatch):
    """Cartella dei motori vuota, e nessuna app in Applicazioni: il Mac di chi lancia i test non conta."""
    monkeypatch.setenv("PHOTO3D_ENGINES", str(tmp_path / "engines"))
    monkeypatch.delenv("PHOTO3D_PPG", raising=False)
    monkeypatch.setattr(ppg, "_app_del_mac", lambda: None)
    return tmp_path / "engines"


def _manifest(**dati):
    ppg.cartella().mkdir(parents=True, exist_ok=True)
    (ppg.cartella() / "manifest.json").write_text(json.dumps(dati))


def test_dove_si_installa_e_come():
    assert ppg.modo_installazione("darwin", "arm64") == "pypi"
    assert ppg.modo_installazione("darwin", "x86_64") is None        # pycolmap solo Apple Silicon
    assert ppg.modo_installazione("win32", "AMD64") == "zip"
    assert ppg.modo_installazione("win32", "ARM64") == "zip"         # PyPI non ha pycolmap per ARM
    assert ppg.modo_installazione("linux", "x86_64") == "pypi"
    assert ppg.modo_installazione("linux", "aarch64") is None
    assert ppg.nome_zip("ARM64") == "PyArchInit-Photogrammetry-windows-arm64.zip"
    assert ppg.nome_zip("AMD64") == "PyArchInit-Photogrammetry-windows-x64.zip"


def test_senza_niente_il_motore_non_c_e():
    assert ppg.eseguibile() is None and not ppg.available() and not registry.available("ppg")
    with pytest.raises(RuntimeError, match="non installato"):
        ppg.comando("/s", "high")


def test_il_venv_esegue_lo_script_e_l_app_lo_vuole_con_run():
    py = ppg.python_ppg()
    py.parent.mkdir(parents=True)
    py.write_text("")
    _manifest(modo="pypi", versione="1.2.0")
    assert ppg.comando("/s", "high") == [str(py), str(ppg.script_lavoro()), "/s", "high"]

    exe = ppg.cartella() / "app" / "PyArchInit Photogrammetry" / "PyArchInit Photogrammetry.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    _manifest(modo="zip", eseguibile="PyArchInit Photogrammetry/PyArchInit Photogrammetry.exe")
    assert ppg.comando("/s", "preview") == [str(exe), "--run", str(ppg.script_lavoro()), "/s", "preview"]


def test_l_app_del_mac_in_applicazioni_basta(monkeypatch, tmp_path):
    app = tmp_path / "PyArchInit Photogrammetry"
    app.write_text("")
    monkeypatch.setattr(ppg.sys, "platform", "darwin")
    monkeypatch.setattr(ppg, "_app_del_mac", lambda: app)
    assert ppg.comando("/s", "high")[:2] == [str(app), "--run"]


def test_photo3d_ppg_sceglie_a_mano(monkeypatch, tmp_path):
    py = tmp_path / "python3"
    py.write_text("")
    monkeypatch.setenv("PHOTO3D_PPG", str(py))
    assert ppg.comando("/s", "high")[:2] == [str(py), str(ppg.script_lavoro())]
    monkeypatch.setenv("PHOTO3D_PPG", str(tmp_path / "manca"))
    assert not ppg.available()


def test_lo_script_sta_in_una_cartella_da_solo():
    """Eseguito come file, la sua cartella va in testa a sys.path: accanto ai moduli del server
    `queue.py` coprirebbe il queue della libreria standard."""
    script = ppg.script_lavoro()
    assert script.is_file()
    assert sorted(p.name for p in script.parent.iterdir() if p.suffix == ".py") == ["ppg_job.py"]
    testo = script.read_text()
    assert "photo3d_server" not in testo.split('"""')[-1], "gira nel motore: non può importare il server"


def test_installa_da_pypi(monkeypatch):
    comandi = []

    def esegui(argv, log):
        comandi.append(argv)
        if "venv" in argv:
            ppg.python_ppg().parent.mkdir(parents=True, exist_ok=True)
            ppg.python_ppg().write_text("")

    monkeypatch.setattr(ppg, "versione_installata", lambda: "1.2.0")
    monkeypatch.setattr(ppg.install, "trova_uv", lambda log: "uv")
    righe = []
    dati = ppg.installa(righe.append, esegui=esegui, piattaforma="darwin", macchina="arm64")
    assert dati["modo"] == "pypi" and dati["versione"] == "1.2.0"
    assert ["uv", "pip", "install", "--python", str(ppg.python_ppg()), ppg.PACCHETTO] in comandi
    assert ppg.manifest()["modo"] == "pypi"
    assert ppg.comando("/s", "high")[0] == str(ppg.python_ppg())
    assert righe[-1] == "PROGRESS install 100"


def _zip_dell_app() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("PyArchInit Photogrammetry/PyArchInit Photogrammetry.exe", b"MZ")
        z.writestr("PyArchInit Photogrammetry/_internal/base_library.zip", b"")
    return buf.getvalue()


def _rilascio(tag="v1.2.0", digest="sha256:abc"):
    nome = ppg.nome_zip("ARM64")
    return {"tag_name": tag, "assets": [
        {"name": "PyArchInit-Photogrammetry-1.2.0-windows-arm64.zip", "browser_download_url": "https://x/v.zip",
         "digest": "sha256:zzz"},
        {"name": nome, "browser_download_url": "https://github.com/x/" + nome, "digest": digest}]}


def test_installa_lo_zip_dell_app_verificato():
    scaricati = []

    def scarica(url, dest, sha, log):
        scaricati.append((url, sha))
        dest.write_bytes(_zip_dell_app())

    dati = ppg.installa(lambda r: None, scaricatore=scarica, rilascio=_rilascio,
                        piattaforma="win32", macchina="ARM64")
    assert scaricati == [("https://github.com/x/PyArchInit-Photogrammetry-windows-arm64.zip", "abc")]
    assert dati["modo"] == "zip" and dati["versione"] == "1.2.0"
    assert dati["eseguibile"] == "PyArchInit Photogrammetry/PyArchInit Photogrammetry.exe"
    assert ppg.comando("/s", "high")[1] == "--run"
    assert not (ppg.cartella() / "_cache" / ppg.nome_zip("ARM64")).exists(), "lo zip non resta sul disco"


def test_lo_zip_senza_sha256_o_troppo_vecchio_non_si_installa():
    def scarica(url, dest, sha, log):
        raise AssertionError("non doveva scaricare")

    with pytest.raises(RuntimeError, match="sha256"):
        ppg.installa(lambda r: None, scaricatore=scarica, rilascio=lambda: _rilascio(digest=""),
                     piattaforma="win32", macchina="ARM64")
    with pytest.raises(RuntimeError, match="senza finestra"):
        ppg.installa(lambda r: None, scaricatore=scarica, rilascio=lambda: _rilascio(tag="v0.6.1"),
                     piattaforma="win32", macchina="ARM64")
    assert ppg.manifest() is None, "a metà il manifest non c'è"


def test_la_texture_prende_il_nome_che_cercano_server_e_app(tmp_path):
    (tmp_path / "model_texture.jpg").write_bytes(b"jpg")
    (tmp_path / "model.mtl").write_text("newmtl material0\nmap_Kd model_texture.jpg\n")
    ppg.sistema_prodotti(tmp_path)
    assert (tmp_path / "model.jpg").read_bytes() == b"jpg"
    assert "map_Kd model.jpg" in (tmp_path / "model.mtl").read_text()
    ppg.sistema_prodotti(tmp_path)             # una seconda volta non fa danni
    assert (tmp_path / "model.jpg").is_file()


def test_la_coda_lancia_il_motore_e_sistema_la_texture(storage, settings):
    py = ppg.python_ppg()
    py.parent.mkdir(parents=True)
    py.write_text("")
    _manifest(modo="pypi", versione="1.2.0")
    storage.create(SID, "Vaso", "2026-08-28T14:30:12Z", "high", use_masks=False)
    storage.save_photo(SID, "IMG_0001.jpg", [b"x"])
    storage.update(SID, status="queued", engine="ppg")
    chiamate = []

    def runner(argv, env, on_line):
        chiamate.append((argv, env))
        ms = Path(env["PHOTO3D_SESSION_DIR"]) / "metashape"
        (ms / "model_texture.jpg").write_bytes(b"jpg")
        (ms / "model.mtl").write_text("map_Kd model_texture.jpg\n")
        (ms / "result.json").write_text(json.dumps({"outputs": {"model": str(ms / "model.obj")}, "stats": {}}))
        on_line("PROGRESS buildModel 50.0")
        return 0

    q = ProcessingQueue(storage, settings, runner=runner)
    q.process(SID)
    argv, env = chiamate[0]
    assert argv[:2] == [str(py), str(ppg.script_lavoro())] and argv[-1] == "high"
    assert "PYTHONPATH" not in env
    st = storage.status(SID)
    assert st["status"] == "done"
    ms = storage.metashape_dir(SID)
    assert (ms / "model.jpg").is_file() and "model.jpg" in (ms / "model.mtl").read_text()
    assert "PyArchInit Photogrammetry" in (ms / "log.txt").read_text()


def test_api_motore_ppg(storage, settings, monkeypatch):
    client = TestClient(create_app(storage, type("Q", (), {"enqueue": lambda self, s: None})(), settings))
    salute = client.get("/api/health").json()
    assert salute["ppgAvailable"] is False and salute["ppgDownloadMB"] > 0 and "ppgInstallable" in salute
    r = client.post("/api/sessions", json=BODY)
    assert r.status_code == 409 and "non installato" in r.json()["detail"], "le app riconoscono il 409 da qui"

    fatto = []
    monkeypatch.setattr(ppg, "installabile", lambda: (True, ""))
    monkeypatch.setattr(ppg, "installa", lambda log: (fatto.append(1), log("PROGRESS install 100")))
    assert client.post("/api/engines/ppg/install").status_code == 202
    for _ in range(100):
        stato = client.get("/api/engines/ppg/install").json()
        if stato["stato"] != "in corso":
            break
    assert stato["stato"] == "fatto" and fatto == [1]

    monkeypatch.setattr(ppg, "installabile", lambda: (False, "Su questo Mac non è disponibile"))
    r = client.post("/api/engines/ppg/install")
    assert r.status_code == 422 and "non è disponibile" in r.json()["detail"]
    assert client.delete("/api/engines/ppg").json() == {"ppgAvailable": False}
