"""La pagina dei GCP a mano: l'elenco delle foto con la posizione, le anteprime raddrizzate, e i
segni che tornano al server nella forma di sempre."""
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from photo3d_server import piano_volo as pv
from photo3d_server.api import create_app
from tests.test_piano_api import FakeQueue

SITO = (35.8277, 36.9588)
SID = "0F1B2C3D-0000-4000-8000-0000000000BB"


@pytest.fixture
def app(storage, settings):
    return TestClient(create_app(storage, FakeQueue(), settings))


def _foto(lat=None, lon=None, lato=(400, 300), orientamento=None) -> bytes:
    exif = Image.Exif()
    if lat is not None:
        def dms(v):
            g = int(v); m = int((v - g) * 60)
            return (float(g), float(m), round(((v - g) * 60 - m) * 60, 4))
        exif[0x8825] = {1: "N", 2: dms(lat), 3: "E", 4: dms(lon), 5: 0, 6: 412.5}
    if orientamento:
        exif[0x0112] = orientamento
    buffer = io.BytesIO()
    Image.new("RGB", lato, (120, 90, 60)).save(buffer, "JPEG", exif=exif)
    return buffer.getvalue()


def _sessione(app, foto):
    app.post("/api/sessions", json={"id": SID, "name": "Volo sul tell", "createdAt": "2026-09-20T08:00:00Z",
                                    "preset": "high", "device": "DJI Mini 4 Pro"})
    for nome, dati in foto.items():
        assert app.put(f"/api/sessions/{SID}/photos/{nome}", content=dati, headers={"Content-Type": "image/jpeg"}).status_code == 200


def test_la_pagina_c_e_e_porta_il_suo_codice(app):
    r = app.get("/gcp")
    assert r.status_code == 200 and "/visore/gcp.js?v=" in r.text
    assert app.get("/visore/gcp.js").status_code == 200
    assert app.get("/visore/../api.py").status_code in (404, 400)          # dal visore non si esce


def test_aperta_dal_computer_la_pagina_chiede_prima_la_sessione(app):
    # dalla finestra del server la pagina si apre senza «?sessione=»: la prima cosa è scegliere su quale
    # lavorare, in grande, con quel che serve a riconoscerla (nome, foto, stato, da che dispositivo)
    pagina = app.get("/gcp").text
    assert 'id="scelta"' in pagina and 'id="elencoSessioni"' in pagina
    codice = app.get("/visore/gcp.js").text
    assert "mostraScelta" in codice and "senza-sessione" in codice
    _sessione(app, {"IMG_0001.jpg": _foto(*SITO)})
    riga = next(s for s in app.get("/api/sessions").json() if s["id"] == SID)
    assert riga["name"] == "Volo sul tell" and riga["photoCount"] == 1
    assert riga["device"] == "DJI Mini 4 Pro" and riga["status"]


def test_le_foto_arrivano_con_la_loro_posizione(app):
    lat, lon = pv.sposta(SITO, 90.0, 50.0)
    _sessione(app, {"IMG_0001.jpg": _foto(*SITO), "IMG_0002.jpg": _foto(lat, lon), "IMG_0003.jpg": _foto()})
    d = app.get(f"/api/sessions/{SID}/foto").json()
    assert d["nome"] == "Volo sul tell" and [f["nome"] for f in d["foto"]] == ["IMG_0001.jpg", "IMG_0002.jpg", "IMG_0003.jpg"]
    assert abs(d["foto"][0]["lat"] - SITO[0]) < 1e-5 and d["foto"][0]["quota"] == 412.5
    assert d["foto"][2]["lat"] is None and d["foto"][0]["larghezza"] == 400
    assert d["gcp"] is None and d["misurati"] is None and d["targetAutomatici"] is False


def test_l_anteprima_e_piccola_e_raddrizzata(app):
    # una foto «in piedi» scritta sdraiata con l'orientamento 6: il browser e il server la vedono in piedi
    _sessione(app, {"IMG_0001.jpg": _foto(lato=(400, 300), orientamento=6)})
    r = app.get(f"/api/sessions/{SID}/foto/IMG_0001.jpg", params={"lato": 200})
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    with Image.open(io.BytesIO(r.content)) as img:
        assert img.size == (150, 200)
    intera = app.get(f"/api/sessions/{SID}/foto/IMG_0001.jpg")
    with Image.open(io.BytesIO(intera.content)) as img:
        assert img.size == (400, 300)                                      # quella vera non si tocca
    assert app.get(f"/api/sessions/{SID}/foto/nonce.jpg").status_code == 404
    assert app.get(f"/api/sessions/{SID}/foto/..%2Fstatus.json").status_code in (400, 404)


def test_i_segni_della_pagina_diventano_il_gcp_list_di_sempre_e_si_ritrovano(app, storage):
    _sessione(app, {"IMG_0001.jpg": _foto(*SITO), "IMG_0002.jpg": _foto(*SITO)})
    corpo = {"crs": "EPSG:32637", "points": [
        {"photo": "IMG_0001.jpg", "x": 0.5, "y": 0.25, "east": 315559.817, "north": 3966797.243, "alt": 312.5, "name": "T1"},
        {"photo": "IMG_0002.jpg", "x": 0.1, "y": 0.9, "east": 315559.817, "north": 3966797.243, "alt": 312.5, "name": "T1"}]}
    assert app.put(f"/api/sessions/{SID}/gcp-points", json=corpo).json() == {"gcpLines": 2}
    righe = app.get(f"/api/sessions/{SID}/gcp").text.splitlines()
    assert righe[0] == "EPSG:32637" and righe[1].split() == ["315559.817", "3966797.243", "312.5", "200", "75", "IMG_0001.jpg"]
    salvati = app.get(f"/api/sessions/{SID}/foto").json()["gcp"]
    assert [p["name"] for p in salvati["points"]] == ["T1", "T1"]


def test_il_file_dei_punti_si_legge_anche_per_la_pagina(app):
    r = app.post("/api/gcp/leggi", json={"testo": "T1;3966797,243;315559,817;312,50", "vicino": list(SITO)})
    assert r.status_code == 200 and r.json()["crs"] == "EPSG:32637"
    assert pv.distanza((r.json()["punti"][0]["lat"], r.json()["punti"][0]["lon"]), SITO) < 200
    assert app.post("/api/gcp/leggi", json={"testo": ""}).status_code == 400
