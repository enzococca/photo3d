"""Il visore del modello: la pagina 3D che il server offre e che l'app Android apre."""
import pytest
from fastapi.testclient import TestClient

from photo3d_server.api import create_app
from photo3d_server.config import Settings
from tests.test_piano_api import FakeQueue


@pytest.fixture
def app(storage, settings):
    return TestClient(create_app(storage, FakeQueue(), settings))


def test_la_pagina_del_visore_si_apre(app):
    r = app.get("/modello?sessione=X&nome=Prova")
    assert r.status_code == 200
    assert "Photo3D" in r.text and "visore/three.min.js" in r.text
    assert "visore/modello.js?v=" in r.text          # la versione nell'indirizzo: niente copia vecchia in cache


def test_le_librerie_3d_stanno_nel_pacchetto(app):
    """three.js viaggia col server: sul campo non c'è Internet, e il telefono le prende dal Mac."""
    for nome in ("three.min.js", "OBJLoader.js", "MTLLoader.js", "PLYLoader.js", "OrbitControls.js"):
        r = app.get(f"/visore/{nome}")
        assert r.status_code == 200, nome
        assert len(r.content) > 5000, nome
    assert app.get("/visore/modello.js").status_code == 200
    assert app.get("/visore/inventato.js").status_code == 404
    assert app.get("/visore/../config.py").status_code in (403, 404)


def test_col_token_il_visore_passa_dall_indirizzo(storage, tmp_path):
    """I caricatori 3D non sanno mettere intestazioni: il token viaggia nell'indirizzo, come per
    la pagina del pianificatore."""
    settings = Settings(root=tmp_path / "root", metashape_app=tmp_path / "M", service_name="T", token="segreto")
    c = TestClient(create_app(storage, FakeQueue(), settings))
    assert c.get("/api/health").status_code == 401
    assert c.get("/api/health?token=sbagliato").status_code == 401
    assert c.get("/api/health?token=segreto").status_code == 200
    assert c.get("/api/health", headers={"Authorization": "Bearer segreto"}).status_code == 200


def test_il_registro_scrive_le_richieste(storage, settings):
    """Sul campo «l'invio resta a zero» e non si sa se la richiesta sia arrivata: ora resta scritto."""
    c = TestClient(create_app(storage, FakeQueue(), settings))
    c.get("/api/health")
    c.get("/api/sessions/inesistente")
    registro = settings.root / "photo3d-richieste.log"
    assert registro.is_file()
    righe = registro.read_text(encoding="utf-8").strip().splitlines()
    assert any("GET /api/health 200" in r for r in righe)
    assert any("GET /api/sessions/inesistente 404" in r for r in righe)
    assert all(r.startswith("20") and " s" in r for r in righe)
    # la pagina del visore non sporca il registro: si segnano solo le chiamate dell'API
    prima = len(righe)
    c.get("/modello")
    assert len(registro.read_text(encoding="utf-8").strip().splitlines()) == prima


def test_i_raster_del_rilievo_si_scaricano(storage, settings):
    """DEM e ortofoto: ci sono solo per i voli, e il 404 spiega perché."""
    c = TestClient(create_app(storage, FakeQueue(), settings))
    sessione = "S-RASTER"
    storage.create(sessione, name="Volo", created_at="2026-09-18T08:00:00Z", preset="medium", device="test")
    assert c.get(f"/api/sessions/{sessione}/raster/dem.tif").status_code == 404
    assert "coordinate" in c.get(f"/api/sessions/{sessione}/raster/dem.tif").json()["detail"]
    assert c.get(f"/api/sessions/{sessione}/raster/inventato.tif").status_code == 400
    cartella = storage.metashape_dir(sessione)
    cartella.mkdir(parents=True, exist_ok=True)
    (cartella / "dem.tif").write_bytes(b"II*\x00finto")
    (cartella / "orthophoto.tif").write_bytes(b"II*\x00finto pure")
    r = c.get(f"/api/sessions/{sessione}/raster/dem.tif")
    assert r.status_code == 200 and r.content == b"II*\x00finto"
    assert r.headers["content-type"] == "image/tiff"
    assert c.get(f"/api/sessions/{sessione}/raster/orthophoto.tif").status_code == 200
    assert c.get("/api/sessions/inesistente/raster/dem.tif").status_code == 404
