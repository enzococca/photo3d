"""I target dal pianificatore alla sessione: importati nel piano, e ritrovati da soli quando si elabora."""
import io
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from photo3d_server import piano_volo as pv
from photo3d_server import target, terreno
from photo3d_server.api import create_app
from tests.test_piano_api import FakeQueue
from tests.test_terreno import tegola_finta

SITO = (35.8277, 36.9588)
SID = "0F1B2C3D-0000-4000-8000-0000000000AA"
CSV = "T1,35.8280,36.9590,312\nT2,35.8285,36.9600,318\nT3,35.8270,36.9595,309\nT4,35.8275,36.9605,311"


@pytest.fixture
def coda():
    return FakeQueue()


@pytest.fixture
def app(storage, settings, coda, monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_finta(300.0))
    terreno._cache.clear()
    yield TestClient(create_app(storage, coda, settings))
    terreno._cache.clear()


def _piano():
    rotta = [list(pv.sposta(SITO, 90.0, 40.0 * i)) for i in range(6)]
    return {"nome": "tell coi target", "camera": "mini4pro", "minutiBatteria": 18, "decollo": list(SITO),
            "blocchi": [{"nome": "b", "tipo": "percorso", "quota": 60, "punti": rotta, "modo": "per_punto"}]}


def _foto(lat, lon) -> bytes:
    def dms(v):
        g = int(v); m = int((v - g) * 60)
        return (float(g), float(m), round(((v - g) * 60 - m) * 60, 4))
    exif = Image.Exif()
    exif[0x8825] = {1: "N", 2: dms(lat), 3: "E", 4: dms(lon)}
    buffer = io.BytesIO()
    Image.new("RGB", (32, 24)).save(buffer, "JPEG", exif=exif)
    return buffer.getvalue()


def test_il_file_dei_target_entra_nel_piano_coi_suoi_punti_speciali(app):
    r = app.post("/api/piano/target/importa", json={"piano": _piano(), "testo": CSV, "metri": 10})
    assert r.status_code == 200
    d = r.json()
    assert d["target"]["crs"] == "EPSG:4326" and len(d["piano"]["target"]["punti"]) == 4
    esiti = d["conti"]["blocchi"][0]["speciali"]
    # il terreno è stato misurato insieme: ogni discesa sa già a che quota arriva, e scende a scaletta
    assert len(esiti) == 4 and all(e["avvisi"] == [] and e["dalSuolo"] == 10.0 for e in esiti)
    assert all(e["gradini"] == [36.0, 21.6, 13.0] for e in esiti)
    via = app.post("/api/piano/target/togli", json={"piano": d["piano"]}).json()
    assert "target" not in via["piano"] and via["conti"]["blocchi"][0]["speciali"] == []


def test_un_file_che_non_si_capisce_lo_si_dice(app):
    r = app.post("/api/piano/target/importa", json={"piano": {"blocchi": []}, "testo": "T1,4000000,300000,10"})
    assert r.status_code == 400 and "EPSG" in r.json()["detail"]


def test_elaborando_le_foto_volate_sui_target_li_ritrovano_da_sole(app, storage, coda):
    piano = app.post("/api/piano/target/importa", json={"piano": _piano(), "testo": CSV}).json()["piano"]
    assert app.put("/api/piani/tell", json=piano).status_code == 200
    app.post("/api/sessions", json={"id": SID, "name": "Volo", "createdAt": "2026-09-20T08:00:00Z", "preset": "high",
                                    "device": "DJI Mini 4 Pro"})
    for k, gradi in enumerate((0, 90, 180, 270), 1):
        lat, lon = pv.sposta(SITO, gradi, 200.0)
        assert app.put(f"/api/sessions/{SID}/photos/IMG_000{k}.jpg", content=_foto(lat, lon),
                       headers={"Content-Type": "image/jpeg"}).status_code == 200
    assert app.post(f"/api/sessions/{SID}/finish", json={"expectedPhotoCount": 4}).status_code == 200
    st = storage.status(SID)
    assert st["targets"]["quanti"] == 4 and st["targets"]["piano"]
    scritto = app.get(f"/api/sessions/{SID}/targets").json()
    assert scritto["crs"] == "EPSG:4326" and [t["codice"] for t in scritto["targets"]] == [1, 2, 3, 4]
    # …e chi non li vuole li toglie, senza che tornino alla prossima elaborazione
    assert app.delete(f"/api/sessions/{SID}/targets").json() == {"quanti": 0}
    app.post(f"/api/sessions/{SID}/finish", json={"expectedPhotoCount": 4})
    assert app.get(f"/api/sessions/{SID}/targets").status_code == 404


def test_i_target_si_danno_anche_a_mano_da_un_piano(app, storage):
    piano = app.post("/api/piano/target/importa", json={"piano": _piano(), "testo": CSV}).json()["piano"]
    id_piano = app.put("/api/piani/tell", json=piano).json()["id"]
    app.post("/api/sessions", json={"id": SID, "name": "Volo", "createdAt": "2026-09-20T08:00:00Z", "preset": "high",
                                    "device": "DJI Mini 4 Pro"})
    assert app.put(f"/api/sessions/{SID}/targets", json={"piano": id_piano}).json()["quanti"] == 4
    assert app.put(f"/api/sessions/{SID}/targets", json={"piano": "non-esiste"}).status_code == 404
    pochi = {"crs": "EPSG:4326", "punti": [{"nome": "T1", "codice": 1, "est": 36.9, "nord": 35.8, "quota": 300}]}
    assert app.put(f"/api/sessions/{SID}/targets", json=pochi).status_code == 422
