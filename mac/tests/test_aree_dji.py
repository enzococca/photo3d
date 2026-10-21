"""SPERIMENTALE: l'area delle griglie in KML per DJI Pilot (Mavic 2 Enterprise Advanced) e GS Pro
(Phantom 4 Multispectral), che le strisciate le calcolano da sé."""
import copy
import io
import xml.etree.ElementTree as ET
import zipfile

import pytest
from fastapi.testclient import TestClient

from photo3d_server import piano_volo as pv
from photo3d_server.api import create_app

NS = {"k": pv.NS_KML}


def _anello(testo: str) -> list[tuple[float, float]]:
    radice = ET.fromstring(testo)
    coord = radice.find(".//k:Polygon/k:outerBoundaryIs/k:LinearRing/k:coordinates", NS).text.split()
    return [(float(c.split(",")[0]), float(c.split(",")[1])) for c in coord]


def test_l_area_e_un_poligono_chiuso_antiorario_coi_valori_da_rimettere(piano_di_prova):
    piano = dict(piano_di_prova, camera="m2ea", alta=False)
    file = pv.aree_kml(piano)
    assert [n for n, _ in file] == ["a-nadirale-area.kml"], "l'anello non ha un'area: resta fuori"
    testo = file[0][1]
    anello = _anello(testo)
    assert len(anello) == 5 and anello[0] == anello[-1]
    doppia = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(anello, anello[1:]))
    assert doppia > 0, "il bordo esterno va in senso antiorario"
    lati = {(round(lat, 7), round(lon, 7)) for lat, lon in piano["blocchi"][0]["area"]}
    assert {(round(lat, 7), round(lon, 7)) for lon, lat in anello} == lati
    descrizione = ET.fromstring(testo).find(".//k:Placemark/k:description", NS).text
    assert "Quota 110 m" in descrizione and "frontale 80%" in descrizione and "laterale 70%" in descrizione
    assert "Mavic 2 Enterprise Advanced" in descrizione and "SPERIMENTALE" in descrizione


def test_senza_griglie_accese_non_c_e_area(piano_di_prova):
    piano = copy.deepcopy(piano_di_prova)
    piano["blocchi"][0]["attivo"] = False
    with pytest.raises(ValueError, match="griglia"):
        pv.aree_kml(piano)


def test_api_un_kml_per_un_area_uno_zip_per_piu_aree(storage, settings, piano_di_prova):
    client = TestClient(create_app(storage, type("Q", (), {"enqueue": lambda self, s: None})(), settings))
    r = client.post("/api/piano/esporta/aree", json=piano_di_prova)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/vnd.google-earth.kml")
    assert 'filename="a-nadirale-area.kml"' in r.headers["content-disposition"]
    due = copy.deepcopy(piano_di_prova)
    due["blocchi"].append(dict(due["blocchi"][0]))          # stesso nome: il secondo file non lo copre
    r = client.post("/api/piano/esporta/aree", json=due)
    assert r.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        assert sorted(z.namelist()) == ["a-nadirale-2-area.kml", "a-nadirale-area.kml"]
    solo_anello = copy.deepcopy(piano_di_prova)
    solo_anello["blocchi"] = solo_anello["blocchi"][1:]
    r = client.post("/api/piano/esporta/aree", json=solo_anello)
    assert r.status_code == 400 and "griglia" in r.json()["detail"]
