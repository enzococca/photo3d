"""Un piano disegnato sull'app Android arriva al server nel formato del pianificatore: si salva,
si elenca, il KML porta anello e percorso, e le quote fatte dal telefono non si rifanno."""
import math

from fastapi.testclient import TestClient

from photo3d_server import piano_volo, progetta, terreno
from photo3d_server.api import create_app
from tests.test_piano_api import FakeQueue
from tests.test_terreno import tegola_finta

CENTRO = (35.8277, 36.9588)


def _griglia_del_telefono(punti, suolo=250.0):
    """La griglia del suolo come la scrive TerrenoDelPiano.json() sul telefono."""
    m_lat, m_lon = 111_320.0, 111_320.0 * math.cos(math.radians(CENTRO[0]))
    sud = min(p[0] for p in punti) - 150 / m_lat
    ovest = min(p[1] for p in punti) - 150 / m_lon
    righe = int((max(p[0] for p in punti) + 150 / m_lat - sud) * m_lat / 20) + 2
    colonne = int((max(p[1] for p in punti) + 150 / m_lon - ovest) * m_lon / 20) + 2
    return {"sud": sud, "ovest": ovest, "passoLat": 20 / m_lat, "passoLon": 20 / m_lon, "righe": righe,
            "colonne": colonne, "passoM": 20.0, "quote": [suolo] * (righe * colonne),
            "suoloRiferimento": suolo, "riferimento": list(CENTRO)}


def piano_del_telefono(con_terreno=True):
    percorso = [list(CENTRO), [CENTRO[0] + 0.0004, CENTRO[1]], [CENTRO[0] + 0.0004, CENTRO[1] + 0.0005]]
    piano = {"nome": "Tell Tuqan · telefono", "camera": "mini4pro", "alta": False, "minutiBatteria": 18.0,
             "origine": "telefono", "centro": list(CENTRO),
             "blocchi": [
                 {"tipo": "griglia", "nome": "Griglia 1", "attivo": True, "quota": 40.0, "avanti": 80.0, "lato": 65.0,
                  "velocita": 5.0, "inclinazione": -90.0, "modo": "intervallo", "seguiTerreno": False,
                  "area": [[CENTRO[0] - 0.0003, CENTRO[1] - 0.0004], [CENTRO[0] - 0.0003, CENTRO[1] + 0.0004],
                           [CENTRO[0] + 0.0003, CENTRO[1] + 0.0004], [CENTRO[0] + 0.0003, CENTRO[1] - 0.0004]],
                  "orientamento": 0.0, "latoMetri": 60.0},
                 {"tipo": "anello", "nome": "Anello 1", "attivo": True, "quota": 30.0, "avanti": 80.0, "lato": 65.0,
                  "velocita": 4.0, "inclinazione": -45.0, "modo": "intervallo", "seguiTerreno": False,
                  "centro": list(CENTRO), "raggio": 40.0, "vertici": 36},
                 {"tipo": "percorso", "nome": "Percorso 1", "attivo": True, "quota": 35.0, "avanti": 80.0, "lato": 65.0,
                  "velocita": 3.0, "inclinazione": -60.0, "modo": "intervallo", "seguiTerreno": con_terreno,
                  "punti": percorso, "chiuso": True, "versoCentro": True},
             ]}
    if con_terreno:
        # il telefono manda le quote che ha già fatto (quattro punti: il percorso chiuso) e la sua griglia
        piano["blocchi"][2]["quote"] = [35.0, 35.0, 35.0, 35.0]
        piano["terreno"] = _griglia_del_telefono(percorso)
        piano["decollo"] = list(CENTRO)
        piano["puntoDecollo"] = list(CENTRO)
        piano["seguiTerreno"] = True
    return piano


def test_il_piano_del_telefono_si_salva_e_il_kml_porta_anello_e_percorso(storage, settings, monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: (_ for _ in ()).throw(AssertionError("niente rete")))
    c = TestClient(create_app(storage, FakeQueue(), settings))
    r = c.put("/api/piani/Tell%20Tuqan%20%C2%B7%20telefono", json=piano_del_telefono())
    assert r.status_code == 200, r.text
    assert r.json()["id"] == "tell-tuqan-telefono"
    assert "terreno" not in r.json()                       # niente da rifare: le quote del telefono valgono
    voci = c.get("/api/piani").json()
    assert voci[0]["id"] == "tell-tuqan-telefono" and voci[0]["blocchi"] == 3 and voci[0]["scatti"] > 0
    kml = c.get("/api/piani/tell-tuqan-telefono/piano.kml").text
    assert kml.count("<Placemark>") >= 3
    assert "Anello 1" in kml and "Percorso 1" in kml and "Griglia 1" in kml
    salvato = c.get("/api/piani/tell-tuqan-telefono").json()
    assert salvato["origine"] == "telefono" and salvato["riassunto"]["blocchi"] == 3
    # l'anello è un giro chiuso attorno al centro, il percorso chiuso guarda il centro
    anello, _ = piano_volo.percorso_da_blocco(salvato["blocchi"][1], salvato)
    assert anello.punti[0] == anello.punti[-1] and anello.poi == CENTRO
    assert all(abs(piano_volo.distanza(p, CENTRO) - 40) < 0.5 for p in anello.punti)
    strada, _ = piano_volo.percorso_da_blocco(salvato["blocchi"][2], salvato)
    assert len(strada.punti) == 4 and strada.poi is not None
    assert strada.quote == [35.0] * 4


def test_senza_quote_dal_telefono_il_server_le_fa_lui(storage, settings, monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_finta(250.0))
    c = TestClient(create_app(storage, FakeQueue(), settings))
    piano = piano_del_telefono(con_terreno=False)
    piano["blocchi"][2]["seguiTerreno"] = True            # la spunta c'è ma il telefono non aveva rete
    r = c.put("/api/piani/x", json=piano)
    assert r.status_code == 200, r.text
    assert r.json()["terreno"]["rifatti"] == [2]
    salvato = c.get("/api/piani/tell-tuqan-telefono").json()
    assert len(salvato["blocchi"][2]["quote"]) == 4 and salvato.get("terreno")
    assert progetta.blocchi_con_quote_vecchie(salvato) == []
