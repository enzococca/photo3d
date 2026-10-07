"""Il riconoscimento oggetto installato a parte: come il motore open, ma con torch e i pesi di SAM2,
e con le maschere che girano in quell'interprete quando il server non ha torch."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from photo3d_server.api import create_app
from photo3d_server.engines import install as inst
from photo3d_server.engines import sam2
from photo3d_server.queue import ProcessingQueue, radice_sorgenti


@pytest.fixture
def dove(tmp_path, monkeypatch):
    monkeypatch.setenv("PHOTO3D_ENGINES", str(tmp_path / "engines"))
    return tmp_path / "engines" / "sam2"


class FintoUv:
    def __init__(self):
        self.comandi = []

    def __call__(self, argv, log):
        self.comandi.append(argv)
        if "venv" in argv:
            py = sam2.python_sam2()
            py.parent.mkdir(parents=True, exist_ok=True)
            py.write_text("#!/bin/sh\n")


def pesi_finti(url, dest, sha, log):
    assert url == sam2.PESI_URL and sha == sam2.PESI_SHA
    dest.write_bytes(b"pesi finti")


def _installato(monkeypatch):
    """Un SAM2 «installato» a mano: interprete, pesi e manifest."""
    sam2.python_sam2().parent.mkdir(parents=True, exist_ok=True)
    sam2.python_sam2().write_text("#!/bin/sh\n")
    sam2.pesi().parent.mkdir(parents=True, exist_ok=True)
    sam2.pesi().write_bytes(b"pesi")
    (sam2.cartella() / "manifest.json").write_text(json.dumps({"modello": sam2.MODELLO}))


def test_su_linux_torch_viene_dall_indice_cpu_e_il_manifest_arriva_per_ultimo(dove, monkeypatch):
    monkeypatch.setattr(inst, "trova_uv", lambda log: "uv")
    righe = []
    uv = FintoUv()
    assert sam2.available() is False
    dati = sam2.installa(righe.append, esegui=uv, scaricatore=pesi_finti, piattaforma="linux")
    assert sam2.available() is True and dati["cpu"] is True and dati["sha256"] == sam2.PESI_SHA
    torch = next(c for c in uv.comandi if "torch>=2.2" in c)
    assert "--index-url" in torch and sam2.INDICE_CPU in torch and "ultralytics>=8.3" not in torch
    resto = next(c for c in uv.comandi if "ultralytics>=8.3" in c)
    assert sam2.INDICE_CPU not in resto                       # da PyPI, senza toccare il torch già messo
    assert righe[-1] == "PROGRESS install 100"
    assert sam2.manifest()["modello"] == sam2.MODELLO


def test_sul_mac_torch_viene_da_pypi_per_usare_metal(dove, monkeypatch):
    monkeypatch.setattr(inst, "trova_uv", lambda log: "uv")
    uv = FintoUv()
    dati = sam2.installa(lambda r: None, esegui=uv, scaricatore=pesi_finti, piattaforma="darwin")
    assert dati["cpu"] is False
    assert all(sam2.INDICE_CPU not in c for c in uv.comandi)


def test_senza_i_pesi_resta_non_installato(dove, monkeypatch):
    monkeypatch.setattr(inst, "trova_uv", lambda log: "uv")

    def niente_rete(url, dest, sha, log):
        raise RuntimeError("senza rete")

    with pytest.raises(RuntimeError):
        sam2.installa(lambda r: None, esegui=FintoUv(), scaricatore=niente_rete, piattaforma="win32")
    assert sam2.available() is False and sam2.manifest() is None


def test_i_pesi_gia_buoni_non_si_riscaricano_e_rimuovi_toglie_tutto(dove, monkeypatch):
    monkeypatch.setattr(inst, "trova_uv", lambda log: "uv")
    sam2.pesi().parent.mkdir(parents=True, exist_ok=True)
    sam2.pesi().write_bytes(b"pesi buoni")
    monkeypatch.setattr(inst, "_sha256", lambda p: sam2.PESI_SHA)
    chiamate = []
    sam2.installa(lambda r: None, esegui=FintoUv(), scaricatore=lambda *a: chiamate.append(a), piattaforma="linux")
    assert chiamate == []
    sam2.rimuovi()
    assert sam2.available() is False and not sam2.cartella().exists()


def test_la_coda_fa_le_maschere_nell_interprete_di_sam2_se_il_server_non_ha_torch(dove, storage, settings, tmp_path, monkeypatch):
    _installato(monkeypatch)
    assert settings.masks_available is False                 # i pesi del server non ci sono
    storage.create("S1", "vaso", "2026-10-07T08:00:00Z", "high")
    cartella = storage.status("S1")["directory"]
    visti = {}

    def runner(argv, env, on_line):
        visti["argv"], visti["env"] = argv, env
        on_line("PROGRESS masks 50")
        (tmp_path / "root").mkdir(exist_ok=True)
        from pathlib import Path
        (Path(cartella) / "metashape").mkdir(exist_ok=True)
        (Path(cartella) / "metashape" / "masks-result.json").write_text(json.dumps({"count": 3, "covered": 41.5, "failed": [], "masks": {}}))
        return 0

    coda = ProcessingQueue(storage, settings, runner=runner)
    assert coda.masks_available() is True
    righe = []
    esito = coda._default_mask_runner(cartella, {"x": 0.5, "y": 0.4}, "IMG_0002.jpg", righe.append)
    assert esito["covered"] == 41.5
    assert visti["argv"] == [str(sam2.python_sam2()), "-m", "photo3d_server.masks_job"]
    assert visti["env"]["PYTHONPATH"] == str(radice_sorgenti())
    assert visti["env"]["PHOTO3D_SAM_WEIGHTS"] == str(sam2.pesi())
    assert json.loads(visti["env"]["PHOTO3D_OBJECT_POINT"]) == {"x": 0.5, "y": 0.4}
    assert visti["env"]["PHOTO3D_OBJECT_PHOTO"] == "IMG_0002.jpg"
    assert righe[0].startswith("COMANDO ")
    # se l'interprete fallisce, lo si dice invece di proseguire senza maschere in silenzio
    coda_rotta = ProcessingQueue(storage, settings, runner=lambda a, e, o: 1)
    with pytest.raises(RuntimeError):
        coda_rotta._default_mask_runner(cartella, {"x": 0.5, "y": 0.4}, None, righe.append)


def test_health_dice_le_maschere_disponibili_e_le_rotte_installano(dove, storage, settings, monkeypatch):
    from tests.test_piano_api import FakeQueue

    c = TestClient(create_app(storage, FakeQueue(), settings))
    salute = c.get("/api/health").json()
    assert salute["masksAvailable"] is False and salute["sam2DownloadMB"] > 0
    assert c.get("/api/engines/sam2/install").json()["stato"] == "fermo"

    def installa_finta(log):
        log("PROGRESS install 50")
        _installato(monkeypatch)
        log("PROGRESS install 100")

    monkeypatch.setattr(sam2, "installa", installa_finta)
    r = c.post("/api/engines/sam2/install")
    assert r.status_code == 202 and r.json()["stato"] == "in corso"
    for _ in range(50):
        stato = c.get("/api/engines/sam2/install").json()
        if stato["stato"] == "fatto":
            break
        time.sleep(0.05)
    assert stato["stato"] == "fatto" and stato["percentuale"] == 100.0
    assert c.get("/api/health").json()["masksAvailable"] is True
    # il motore open ha il suo stato, separato
    assert c.get("/api/engines/open/install").json()["stato"] == "fermo"
    assert c.delete("/api/engines/sam2").json()["masksAvailable"] is False


def test_cli_installa_sam2(monkeypatch):
    from photo3d_server import __main__ as principale

    chiamate = []
    monkeypatch.setattr(sam2, "installa", lambda log: chiamate.append("sam2"))
    assert principale.main(["--installa-motore", "sam2"]) == 0
    assert chiamate == ["sam2"]


def test_il_nome_di_uv_segue_la_macchina(monkeypatch):
    monkeypatch.setattr(inst.sys, "platform", "win32")
    monkeypatch.setattr(inst.os, "name", "nt")
    monkeypatch.setattr(inst.platform, "machine", lambda: "AMD64")
    assert inst.nome_uv() == "uv-x86_64-pc-windows-msvc.zip"
    monkeypatch.setattr(inst.sys, "platform", "linux")
    monkeypatch.setattr(inst.os, "name", "posix")
    monkeypatch.setattr(inst.platform, "machine", lambda: "aarch64")
    assert inst.nome_uv() == "uv-aarch64-unknown-linux-gnu.tar.gz"


def test_una_installazione_alla_volta(dove, storage, settings, monkeypatch):
    """Due insieme si contendono uv e la cartella dei motori: la seconda aspetta (409)."""
    from tests.test_piano_api import FakeQueue
    from photo3d_server.engines import install as inst

    c = TestClient(create_app(storage, FakeQueue(), settings))
    monkeypatch.setattr(sam2, "installa", lambda log: time.sleep(0.4))
    monkeypatch.setattr(inst, "installa", lambda log, solo_scarica=False: None)
    assert c.post("/api/engines/sam2/install").status_code == 202
    r = c.post("/api/engines/open/install", json={"soloScarica": False})
    assert r.status_code == 409 and "altra installazione" in r.json()["detail"]
    for _ in range(30):
        if c.get("/api/engines/sam2/install").json()["stato"] != "in corso":
            break
        time.sleep(0.05)
    assert c.post("/api/engines/open/install", json={"soloScarica": False}).status_code == 202


def test_un_venv_rimasto_a_meta_non_ferma_sam2(dove, monkeypatch):
    monkeypatch.setattr(inst, "trova_uv", lambda log: "uv")
    vecchio = sam2.cartella() / "py" / ".venv" / "lib"
    vecchio.mkdir(parents=True)
    (vecchio / "avanzo.txt").write_text("di prima")
    sam2.installa(lambda r: None, esegui=FintoUv(), scaricatore=pesi_finti, piattaforma="win32")
    assert not (vecchio / "avanzo.txt").exists() and sam2.available()

