"""Le rotte del progettista: obiettivi, terreno, piano calcolato e consiglio dell'AI."""
import json

import pytest
from fastapi.testclient import TestClient

from photo3d_server import consiglio, terreno
from photo3d_server.api import create_app
from tests.test_piano_api import FakeQueue
from tests.test_terreno import tegola_finta

AREA = [[35.8240, 36.9540], [35.8240, 36.9600], [35.8300, 36.9600], [35.8300, 36.9540]]


@pytest.fixture
def app(storage, settings, tmp_path, monkeypatch):
    monkeypatch.setenv("PHOTO3D_CASA", str(tmp_path))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    terreno._cache.clear()
    yield TestClient(create_app(storage, FakeQueue(), settings))
    terreno._cache.clear()


def test_gli_obiettivi_stanno_nel_menu(app):
    r = app.get("/api/piano/obiettivi")
    assert r.status_code == 200
    assert [o["id"] for o in r.json()] == ["orto", "dem", "modello3d", "ispezione", "ricognizione", "gsd"]


def test_il_terreno_dell_area(app, monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_finta(250.0 + (y % 3) * 12))
    r = app.post("/api/piano/terreno", json={"area": AREA, "passo": 60})
    assert r.status_code == 200
    d = r.json()
    assert d["campioni"] > 5 and d["massima"] >= d["minima"] and d["ettari"] > 0


def test_senza_rete_il_terreno_risponde_che_non_ci_sono_quote(app, monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: None)
    assert app.post("/api/piano/terreno", json={"area": AREA}).status_code == 503
    assert app.post("/api/piano/terreno", json={"area": AREA[:2]}).status_code == 400


def test_il_piano_progettato_torna_coi_suoi_motivi(app, monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_finta(250.0))
    r = app.post("/api/piano/progetta", json={"area": AREA, "obiettivo": "dem", "valore": 4,
                                              "nome": "Tell di prova", "minutiBatteria": 18})
    assert r.status_code == 200
    d = r.json()
    assert d["piano"]["nome"] == "Tell di prova"
    assert d["conti"]["totale"]["scatti"] > 0 and d["motivi"]
    assert app.post("/api/piano/progetta", json={"area": AREA[:1]}).status_code == 400


def test_il_terreno_si_accende_e_si_spegne_su_un_piano_gia_fatto(app, monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_finta(250.0 + (y % 4) * 9))
    piano = app.post("/api/piano/progetta", json={"area": AREA, "obiettivo": "orto", "valore": 3}).json()["piano"]
    acceso = app.post("/api/piano/terreno/applica", json={"piano": piano})
    assert acceso.status_code == 200
    d = acceso.json()
    assert d["seguiTerreno"] and d["piano"]["blocchi"][0]["quote"]
    assert d["terreno"]["punti"] == len(d["piano"]["blocchi"][0]["quote"])
    spento = app.post("/api/piano/terreno/applica", json={"piano": d["piano"], "attivo": False}).json()
    assert spento["seguiTerreno"] is False and "quote" not in spento["piano"]["blocchi"][0]


def test_la_chiave_dell_ai_si_registra_e_si_dimentica(app):
    assert app.get("/api/piano/ai").json()["pronta"] is False
    assert app.post("/api/piano/ai/chiave", json={"chiave": "non-valida"}).status_code == 400
    r = app.post("/api/piano/ai/chiave", json={"chiave": "sk-ant-api03-DEMO-1234567890abcdef"})
    assert r.status_code == 200 and r.json()["pronta"] and r.json()["coda"] == "cdef"
    assert app.get("/api/piano/ai").json()["pronta"] is True
    assert "1234567890" not in app.get("/api/piano/ai").text          # la chiave non torna mai indietro
    assert app.delete("/api/piano/ai/chiave").json()["pronta"] is False


def test_il_consiglio_dell_ai_torna_un_piano(app, monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_finta(250.0 + (y % 5) * 7))
    monkeypatch.setattr(consiglio, "_chiedi_a_claude", lambda s, d, **k: json.dumps(
        {"obiettivo": "modello3d", "valore": 2, "alta": True, "seguiTerreno": True, "avanti": 85,
         "lato": 75, "velocita": 4, "spiegazione": "Il tell ha pareti ripide.", "avvertenze": []}))
    r = app.post("/api/piano/ai/consiglia", json={"area": AREA, "richiesta": "modello 3D del tell",
                                                  "nome": "Consigliato"})
    assert r.status_code == 200
    d = r.json()
    assert len(d["piano"]["blocchi"]) == 3 and d["ai"]["spiegazione"].startswith("Il tell")
    assert d["piano"]["seguiTerreno"] is True
    assert d["conti"]["totale"]["batterie"] > 0


def test_senza_chiave_il_consiglio_lo_dice_in_italiano(app, monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_finta(250.0))
    r = app.post("/api/piano/ai/consiglia", json={"area": AREA, "richiesta": "ortofoto"})
    assert r.status_code == 400 and "chiave" in r.json()["detail"].lower()


def test_il_rilievo_torna_immagine_e_isoipse(app, monkeypatch):
    """Il DEM si deve poter vedere: senza, nessuno sa se le quote sono vere."""
    from tests.test_terreno import tegola_a_gradini
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_a_gradini(240.0, passo=5.0))
    r = app.post("/api/piano/terreno/rilievo", json={"area": AREA, "lato": 64})
    assert r.status_code == 200
    d = r.json()
    import base64
    import io as _io
    from PIL import Image
    assert d["png"].startswith("data:image/png;base64,")
    img = Image.open(_io.BytesIO(base64.b64decode(d["png"].split(",", 1)[1])))
    assert img.mode == "RGBA" and img.width > 10 and img.height > 10
    (sud, ovest), (nord, est) = d["bordi"]
    assert sud < nord and ovest < est
    assert d["passo"] > 0 and d["curve"] and d["massima"] >= d["minima"]
    assert d["fonte"].startswith("Quote:")
    assert app.post("/api/piano/terreno/rilievo", json={"area": AREA[:2]}).status_code == 400


def test_senza_quote_il_rilievo_lo_dice(app, monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: None)
    assert app.post("/api/piano/terreno/rilievo", json={"area": AREA}).status_code == 503


def test_il_terreno_si_accende_su_un_blocco_solo(app, monkeypatch):
    """In un piano capita di volerlo sulla griglia che sale sul tell e non sull'anello a quota fissa."""
    from tests.test_terreno import tegola_a_gradini
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_a_gradini(240.0, passo=5.0))
    piano = {"nome": "misto", "camera": "mini4pro", "alta": False, "minutiBatteria": 18, "blocchi": [
        {"tipo": "griglia", "nome": "A", "area": AREA, "quota": 60, "inclinazione": -90,
         "avanti": 80, "lato": 70, "orientamento": 0, "velocita": 5, "modo": "per_punto"},
        {"tipo": "anello", "nome": "B", "centro": [35.827, 36.957], "raggio": 120, "quota": 75,
         "inclinazione": -35, "avanti": 80, "velocita": 4},
    ]}
    r = app.post("/api/piano/terreno/applica", json={"piano": piano, "blocco": 0})
    assert r.status_code == 200
    d = r.json()
    assert d["piano"]["blocchi"][0]["seguiTerreno"] is True and d["piano"]["blocchi"][0]["quote"]
    assert "quote" not in d["piano"]["blocchi"][1]          # l'anello resta a quota fissa
    assert d["terreno"]["blocchi"] == 1
    # e si spegne da solo, senza toccare l'altro
    spento = app.post("/api/piano/terreno/applica", json={"piano": d["piano"], "blocco": 0, "attivo": False}).json()
    assert "quote" not in spento["piano"]["blocchi"][0]
    assert spento["seguiTerreno"] is False


def test_col_blocco_spuntato_si_rifa_solo_quello(app, monkeypatch):
    from tests.test_terreno import tegola_a_gradini
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_a_gradini(240.0, passo=5.0))
    piano = app.post("/api/piano/progetta", json={"area": AREA, "obiettivo": "modello3d", "valore": 3}).json()["piano"]
    piano["blocchi"][1]["seguiTerreno"] = True
    d = app.post("/api/piano/terreno/applica", json={"piano": piano}).json()
    assert "quote" in d["piano"]["blocchi"][1]
    assert "quote" not in d["piano"]["blocchi"][0] and "quote" not in d["piano"]["blocchi"][2]


def test_il_dettaglio_delle_quote_si_sceglie(app, monkeypatch):
    r = app.get("/api/piano/terreno/dettagli")
    assert r.status_code == 200
    d = r.json()
    assert [x["id"] for x in d] == ["normale", "fine", "finissimo"]
    assert d[0]["magliaM"] > d[1]["magliaM"] > d[2]["magliaM"]

    chieste = []
    from tests.test_terreno import tegola_a_gradini
    monkeypatch.setattr(terreno, "scarica_tegola",
                        lambda z, x, y: chieste.append(z) or tegola_a_gradini(240.0, passo=5.0))
    piano = app.post("/api/piano/progetta", json={"area": AREA, "obiettivo": "orto", "valore": 3}).json()["piano"]
    esito = app.post("/api/piano/terreno/applica", json={"piano": piano, "dettaglio": "finissimo"}).json()
    assert esito["terreno"]["zoom"] == 15
    assert esito["piano"]["dettaglioTerreno"] == "finissimo"      # resta nel piano, anche salvandolo
    assert 15 in chieste


def test_i_dem_dei_voli_si_elencano_e_si_usano(app, storage, monkeypatch, tmp_path):
    """Il DEM di un volo già elaborato diventa la sorgente delle quote per il volo dopo."""
    from tests.test_dem_locale import scrivi_dem
    from tests.test_terreno import tegola_finta
    assert app.get("/api/piano/terreno/dem").json() == []          # niente voli elaborati: niente DEM
    storage.create("S-DEM", name="Tell", created_at="2026-09-18T08:00:00Z", preset="medium", device="t")
    cartella = storage.metashape_dir("S-DEM")
    cartella.mkdir(parents=True, exist_ok=True)
    scrivi_dem(cartella / "dem.tif", [[250.0 + r for _ in range(30)] for r in range(30)],
               x0=36.9530, y0=35.8320, passo=0.0002)
    elenco = app.get("/api/piano/terreno/dem").json()
    assert len(elenco) == 1 and elenco[0]["id"] == "S-DEM" and elenco[0]["nome"] == "Tell"
    assert elenco[0]["inGradi"] is True and elenco[0]["magliaM"] > 0

    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_finta(200.0))
    piano = app.post("/api/piano/progetta", json={"area": AREA, "obiettivo": "orto", "valore": 3}).json()["piano"]
    r = app.post("/api/piano/terreno/applica", json={"piano": piano, "demSessione": "S-DEM"})
    assert r.status_code == 200
    d = r.json()
    assert d["terreno"]["dem"]["file"].endswith("dem.tif")
    assert d["piano"]["demSessione"] == "S-DEM"                    # resta nel piano, anche salvandolo
    assert d["piano"]["blocchi"][0]["quote"]


def test_un_dem_che_non_ce_lo_dice_senza_far_danni(app, storage):
    storage.create("S-VUOTA", name="Vuota", created_at="2026-09-18T08:00:00Z", preset="medium", device="t")
    piano = {"nome": "x", "camera": "mini4pro", "minutiBatteria": 18, "blocchi": [
        {"tipo": "griglia", "nome": "A", "area": AREA, "quota": 50, "inclinazione": -90,
         "avanti": 80, "lato": 70, "orientamento": 0, "velocita": 5, "modo": "per_punto"}]}
    r = app.post("/api/piano/terreno/applica", json={"piano": piano, "demSessione": "S-VUOTA"})
    assert r.status_code == 400 and "non usabile" in r.json()["detail"]


def test_un_piano_salvato_che_segue_il_terreno_lo_segue_davvero(app, storage, monkeypatch):
    """Il difetto del campo (test6): quote calcolate su 20 punti, poi il blocco passa a «uno per
    punto» e diventa di 96. Le quote vecchie venivano scartate in silenzio e il KML che scarica il
    telefono volava piatto, mentre la pagina diceva «segue il terreno»."""
    import re
    from tests.test_terreno import tegola_a_gradini
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_a_gradini(240.0, passo=6.0))
    blocco = {"tipo": "griglia", "nome": "Griglia 2", "area": AREA, "quota": 60, "inclinazione": -90,
              "avanti": 80, "lato": 70, "orientamento": 0, "velocita": 5, "modo": "intervallo"}
    piano = {"nome": "test6", "camera": "mini4pro", "alta": False, "minutiBatteria": 18, "blocchi": [blocco]}
    acceso = app.post("/api/piano/terreno/applica", json={"piano": piano, "blocco": 0}).json()["piano"]
    pochi = len(acceso["blocchi"][0]["quote"])
    # l'utente cambia modo di scatto: i punti diventano molti di più, le quote restano quelle di prima
    acceso["blocchi"][0]["modo"] = "per_punto"
    r = app.put("/api/piani/test6", json=acceso)
    assert r.status_code == 200
    d = r.json()
    assert d["terreno"]["rifatti"] == [0]
    assert len(d["piano"]["blocchi"][0]["quote"]) > pochi
    # il KML che scarica il telefono ha una quota per punto, e lo dichiara
    kml = app.get("/api/piani/test6/piano.kml").text
    coord = re.search(r"<coordinates>(.*?)</coordinates>", kml, re.S).group(1).split()
    quote = [float(c.split(",")[2]) for c in coord]
    assert len(quote) == len(d["piano"]["blocchi"][0]["quote"])
    assert max(quote) - min(quote) > 2.0
    assert "segue il terreno" in kml


def test_senza_rete_il_salvataggio_avvisa_invece_di_tacere(app, monkeypatch):
    from tests.test_terreno import tegola_a_gradini
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_a_gradini(240.0, passo=6.0))
    blocco = {"tipo": "griglia", "nome": "G", "area": AREA, "quota": 60, "inclinazione": -90,
              "avanti": 80, "lato": 70, "orientamento": 0, "velocita": 5, "modo": "intervallo"}
    piano = app.post("/api/piano/terreno/applica",
                     json={"piano": {"nome": "p", "camera": "mini4pro", "blocchi": [blocco]}, "blocco": 0}).json()["piano"]
    piano["blocchi"][0]["modo"] = "per_punto"
    terreno._cache.clear()
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: None)      # la rete non c'è più
    d = app.put("/api/piani/senza-rete", json=piano).json()
    assert d["terreno"]["rifatti"] == [] and d["terreno"]["falliti"][0]["blocco"] == 0


def test_le_quote_in_ordine_non_si_toccano(app, monkeypatch):
    from tests.test_terreno import tegola_a_gradini
    chieste = []
    monkeypatch.setattr(terreno, "scarica_tegola",
                        lambda z, x, y: chieste.append(1) or tegola_a_gradini(240.0, passo=6.0))
    blocco = {"tipo": "griglia", "nome": "G", "area": AREA, "quota": 60, "inclinazione": -90,
              "avanti": 80, "lato": 70, "orientamento": 0, "velocita": 5, "modo": "per_punto"}
    piano = app.post("/api/piano/terreno/applica",
                     json={"piano": {"nome": "ok", "camera": "mini4pro", "blocchi": [blocco]}, "blocco": 0}).json()["piano"]
    prima = list(piano["blocchi"][0]["quote"])
    d = app.put("/api/piani/ok", json=piano).json()
    assert d == {"id": "ok"}                       # niente da rifare: la risposta di sempre
    assert app.get("/api/piani/ok").json()["blocchi"][0]["quote"] == prima


def test_un_piano_vecchio_si_sistema_quando_il_telefono_lo_scarica(app, storage, monkeypatch):
    """Un piano che segue il terreno, salvato prima che il terreno viaggiasse col piano: il telefono
    lo chiede, e il server glielo dà già sistemato — senza dover riaprire e risalvare a mano."""
    import json
    from tests.test_terreno import tegola_a_gradini
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_a_gradini(240.0, passo=6.0))
    blocco = {"tipo": "griglia", "nome": "G", "area": AREA, "quota": 60, "inclinazione": -90,
              "avanti": 80, "lato": 70, "orientamento": 0, "velocita": 5, "modo": "per_punto"}
    piano = app.post("/api/piano/terreno/applica",
                     json={"piano": {"nome": "vecchio", "camera": "mini4pro", "blocchi": [blocco]}, "blocco": 0}).json()["piano"]
    app.put("/api/piani/vecchio", json=piano)
    # lo si riporta a com'era un piano della versione prima: quote sì, griglia no
    cartella = storage.root / "piani" / "vecchio"
    salvato = json.loads((cartella / "piano.json").read_text())
    for chiave in ("terreno", "puntoDecollo", "suoloDecolli"):
        salvato.pop(chiave, None)
    (cartella / "piano.json").write_text(json.dumps(salvato))
    (cartella / "piano.kml").write_text("<kml/>")
    kml = app.get("/api/piani/vecchio/piano.kml").text
    assert "photo3d:terreno" in kml and "segue il terreno" in kml
    assert "terreno" in json.loads((cartella / "piano.json").read_text())     # e resta sistemato


def test_senza_rete_il_piano_vecchio_si_serve_com_e(app, storage, monkeypatch):
    import json
    from tests.test_terreno import tegola_a_gradini
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_a_gradini(240.0, passo=6.0))
    blocco = {"tipo": "griglia", "nome": "G", "area": AREA, "quota": 60, "inclinazione": -90,
              "avanti": 80, "lato": 70, "orientamento": 0, "velocita": 5, "modo": "per_punto"}
    piano = app.post("/api/piano/terreno/applica",
                     json={"piano": {"nome": "offline", "camera": "mini4pro", "blocchi": [blocco]}, "blocco": 0}).json()["piano"]
    app.put("/api/piani/offline", json=piano)
    cartella = storage.root / "piani" / "offline"
    salvato = json.loads((cartella / "piano.json").read_text())
    salvato.pop("terreno", None)
    (cartella / "piano.json").write_text(json.dumps(salvato))
    terreno._cache.clear()
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: None)
    r = app.get("/api/piani/offline/piano.kml")
    assert r.status_code == 200 and "<kml" in r.text


# ---- i punti speciali

def _piano_con_un_punto_speciale(discesa):
    return {"nome": "speciali", "camera": "mini4pro", "minutiBatteria": 18, "decollo": [35.8240, 36.9570],
            "blocchi": [{"tipo": "griglia", "nome": "A", "area": AREA, "quota": 60, "inclinazione": -90,
                         "avanti": 80, "lato": 70, "orientamento": 0, "velocita": 5, "modo": "per_punto",
                         "speciali": [{"id": "s1", "nome": "Target", "tipo": "foto", "punto": [35.8290, 36.9570],
                                       "aggancio": False, "discesa": discesa}]}]}


def test_la_pagina_chiede_il_suolo_per_i_punti_speciali(app, monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_finta(300.0))
    piano = _piano_con_un_punto_speciale({"modo": "suolo", "metri": 12})
    prima = app.post("/api/piano/calcola", json=piano).json()["blocchi"][0]["speciali"][0]
    assert prima["avvisi"] == ["senza_terreno"]
    r = app.post("/api/piano/terreno/suolo", json={"piano": piano})
    assert r.status_code == 200
    d = r.json()
    assert d["piano"]["terreno"]["righe"] > 2 and not d["piano"]["blocchi"][0].get("seguiTerreno")
    dopo = d["conti"]["blocchi"][0]["speciali"][0]
    assert dopo["avvisi"] == [] and dopo["quotaBassa"] == 12.0 and dopo["dalSuolo"] == 12.0


def test_salvando_un_piano_con_una_discesa_dal_suolo_il_terreno_si_misura_da_solo(app, monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_finta(300.0))
    r = app.put("/api/piani/speciali", json=_piano_con_un_punto_speciale({"modo": "suolo", "metri": 12}))
    assert r.status_code == 200 and r.json()["piano"]["terreno"]
    kml = app.get("/api/piani/speciali/piano.kml")
    assert kml.status_code == 200 and "photo3d:soste" in kml.text and "photo3d:terreno" in kml.text
    assert "segue il terreno" not in kml.text


def test_senza_rete_il_suolo_non_si_inventa(app, monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: None)
    r = app.post("/api/piano/terreno/suolo", json={"piano": _piano_con_un_punto_speciale({"modo": "suolo", "metri": 12})})
    assert r.status_code == 503
