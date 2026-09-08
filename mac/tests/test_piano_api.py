"""Le rotte del pianificatore di volo: pagina, calcolo, import, export e piani salvati."""
import io
import json
import zipfile
from pathlib import Path
from urllib.parse import urlencode

from fastapi.testclient import TestClient

from photo3d_server import piano_volo
from photo3d_server.api import create_app

DATI = Path(__file__).parent / "data"
CENTRO = (35.8277, 36.9588)


class FakeQueue:
    def enqueue(self, session_id):
        pass


def client(storage, settings):
    return TestClient(create_app(storage, FakeQueue(), settings))


def rettangolo(larghezza_m, altezza_m):
    import math
    d_lat = altezza_m / 2 / 111_320.0
    d_lon = larghezza_m / 2 / (111_320.0 * math.cos(math.radians(CENTRO[0])))
    return [[CENTRO[0] - d_lat, CENTRO[1] - d_lon], [CENTRO[0] - d_lat, CENTRO[1] + d_lon],
            [CENTRO[0] + d_lat, CENTRO[1] + d_lon], [CENTRO[0] + d_lat, CENTRO[1] - d_lon]]


def piano_tuqan():
    return {"nome": "Tell Tuqan", "camera": "mini4pro", "alta": True, "minutiBatteria": 18,
            "blocchi": [{"tipo": "griglia", "nome": "A nadirale", "area": rettangolo(846, 822), "quota": 110,
                         "inclinazione": -90, "avanti": 80, "lato": 70, "orientamento": 0, "velocita": 5, "modo": "intervallo"},
                        {"tipo": "anello", "nome": "D anello alto", "centro": list(CENTRO), "raggio": 200, "quota": 75,
                         "inclinazione": -35, "avanti": 80, "velocita": 4, "alta": False}]}


def test_la_pagina_e_i_suoi_file_si_servono(storage, settings):
    c = client(storage, settings)
    r = c.get("/piano")
    assert r.status_code == 200 and "piano.js?v=" in r.text and "piano.css?v=" in r.text and "leaflet" in r.text
    js = c.get("/piano/static/piano.js")
    assert js.status_code == 200 and js.headers["cache-control"] == "no-cache"
    assert c.get("/piano/static/piano.js?v=123").status_code == 200
    assert c.get("/piano/static/leaflet/leaflet.js").status_code == 200
    assert c.get("/piano/static/leaflet/images/marker-icon.png").status_code == 200
    assert c.get("/piano/static/../api.py").status_code in (404, 400)
    assert c.get("/piano/static/non-esiste.js").status_code == 404


def test_camere_e_calcolo(storage, settings):
    c = client(storage, settings)
    camere = c.get("/api/piano/camere").json()
    assert camere[0]["id"] == "mini4pro" and camere[0]["altaRisoluzione"] is True
    r = c.post("/api/piano/calcola", json=piano_tuqan())
    assert r.status_code == 200
    d = r.json()
    a = d["blocchi"][0]
    assert a["waypoint"] == 36 and 600 <= a["scatti"] <= 700 and a["intervallo"] == 5.0
    assert d["blocchi"][1]["poi"] == list(CENTRO)
    assert d["totale"]["scatti"] == a["scatti"] + d["blocchi"][1]["scatti"]
    assert c.post("/api/piano/calcola", json={"blocchi": [{"tipo": "griglia", "quota": "alta"}]}).status_code == 400


def test_import_del_kml_del_tell(storage, settings):
    c = client(storage, settings)
    r = c.post("/api/piano/importa", params={"nome": "piano_volo_mini4pro.kml", "camera": "mini4pro", "alta": "true"},
               content=(DATI / "piano_volo_mini4pro.kml").read_bytes(), headers={"Content-Type": "application/octet-stream"})
    assert r.status_code == 200
    d = r.json()
    assert len(d["percorsi"]) == 5 and d["aree"] == []
    assert d["percorsi"][0]["nome"] == "A  nadirale" and len(d["percorsi"][0]["punti"]) == 36
    assert d["percorsi"][4]["poi"] is not None and d["percorsi"][0]["scattiDichiarati"] == 648
    assert c.post("/api/piano/importa", params={"nome": "x.kml"}, content=b"<questo non e' xml").status_code == 400


def test_export_nei_tre_formati(storage, settings):
    c = client(storage, settings)
    kml = c.post("/api/piano/esporta/kml", json=piano_tuqan())
    assert kml.status_code == 200 and 'filename="tell-tuqan.kml"' in kml.headers["content-disposition"]
    assert b"<LineString>" in kml.content and b"towardPOI" not in kml.content
    geo = c.post("/api/piano/esporta/geojson", json=piano_tuqan()).json()
    assert geo["type"] == "FeatureCollection"
    assert [f["properties"].get("blocco") for f in geo["features"]][:2] == ["A nadirale", "D anello alto"]
    assert any(f["geometry"]["type"] == "Polygon" for f in geo["features"])
    kmz = c.post("/api/piano/esporta/kmz", json=piano_tuqan())
    assert kmz.status_code == 200 and kmz.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(kmz.content)) as z:
        nomi = z.namelist()
        assert "tell-tuqan.kml" in nomi and any(n.endswith(".kmz") for n in nomi)
        primo = next(n for n in nomi if n.endswith(".kmz"))
        with zipfile.ZipFile(io.BytesIO(z.read(primo))) as k:
            assert sorted(k.namelist()) == ["wpmz/template.kml", "wpmz/waylines.wpml"]
    assert c.post("/api/piano/esporta/pdf", json=piano_tuqan()).status_code == 404


def test_i_piani_si_salvano_e_il_telefono_li_scarica(storage, settings):
    c = client(storage, settings)
    assert c.get("/api/piani").json() == []
    r = c.put("/api/piani/Tell%20Tuqan", json=piano_tuqan())
    assert r.status_code == 200 and r.json() == {"id": "tell-tuqan"}
    voci = c.get("/api/piani").json()
    assert len(voci) == 1 and voci[0]["id"] == "tell-tuqan" and voci[0]["blocchi"] == 2 and voci[0]["scatti"] > 600
    piano = c.get("/api/piani/tell-tuqan").json()
    assert piano["nome"] == "Tell Tuqan" and piano["riassunto"]["tratte"] >= 4
    kml = c.get("/api/piani/tell-tuqan/piano.kml")
    assert kml.status_code == 200 and b"A nadirale" in kml.content
    assert c.get("/api/piani/tell-tuqan/piano-kmz.zip").status_code == 200
    assert c.get("/api/piani/tell-tuqan/piano.json").status_code == 200
    assert c.get("/api/piani/tell-tuqan/altro.txt").status_code == 404
    assert c.get("/api/piani/non-c-e").status_code == 404
    assert c.delete("/api/piani/tell-tuqan").status_code == 200
    assert c.get("/api/piani").json() == [] and c.delete("/api/piani/tell-tuqan").status_code == 404


def test_con_il_token_la_pagina_e_libera_ma_le_api_no(storage, settings):
    from dataclasses import replace
    c = client(storage, replace(settings, token="segreto"))
    assert c.get("/piano").status_code == 200
    assert c.get("/piano/static/piano.css").status_code == 200
    assert c.get("/api/piano/camere").status_code == 401
    assert c.get("/api/piano/camere", headers={"X-Photo3D-Token": "segreto"}).status_code == 200


def test_il_kmz_finisce_dentro_dji_fly(storage, settings, tmp_path, dispositivo_dji):
    from photo3d_server.dji_fly import SOTTOCARTELLA
    c = client(storage, settings)
    radice, UUID1, UUID2 = dispositivo_dji["radice"], dispositivo_dji["uuid1"], dispositivo_dji["uuid2"]
    # le tratte del piano, con i loro punti
    tratte = c.post("/api/piano/dji-fly/tratte", json=piano_tuqan()).json()
    assert len(tratte) >= 2 and tratte[0]["nome"].endswith(".kmz") and tratte[0]["punti"] > 2
    # la cartella si guarda dalla radice del dispositivo
    r = c.get("/api/piano/dji-fly/cartelle", params={"percorso": str(radice)})
    assert r.status_code == 200
    voci = r.json()["cartelle"]
    assert len(voci) == 1 and voci[0]["percorso"] == str(radice / SOTTOCARTELLA)
    assert [m["cartella"] for m in voci[0]["missioni"]] == [UUID1, UUID2]   # in ordine di creazione
    assert c.get("/api/piano/dji-fly/cartelle", params={"percorso": str(tmp_path / "no")}).status_code == 400
    assert c.get("/api/piano/dji-fly/cartelle").status_code == 200
    # la copia: un piano con un solo blocco acceso, così una tratta sola
    p = piano_tuqan()
    p["blocchi"][0]["attivo"] = False
    una = c.post("/api/piano/dji-fly/tratte", json=p).json()
    assert len(una) == 1
    r = c.post("/api/piano/dji-fly/copia", json={"piano": p, "percorso": str(radice), "contenitori": [UUID1]})
    assert r.status_code == 200, r.text
    assert r.json()["copiati"][0]["contenitore"] == UUID1
    scritto = (radice / SOTTOCARTELLA / UUID1 / f"{UUID1}.kmz").read_bytes()
    assert len(scritto) == r.json()["copiati"][0]["byte"]
    assert c.post("/api/piano/dji-fly/copia", json={"piano": p, "percorso": str(radice), "contenitori": []}).status_code == 400
    assert c.post("/api/piano/dji-fly/copia", json={"piano": p, "percorso": "", "contenitori": [UUID1]}).status_code == 400
    # le cartelle pronte
    r = c.post("/api/piano/dji-fly/zip", json={"piano": p, "contenitori": [UUID2]})
    assert r.status_code == 200 and r.headers["content-disposition"].endswith('-dji-fly.zip"')
    assert f"{UUID2}/{UUID2}.kmz" in zipfile.ZipFile(io.BytesIO(r.content)).namelist()


def test_i_formati_per_gli_altri_droni_e_la_singola_tratta(storage, settings):
    c = client(storage, settings)
    p = piano_tuqan()
    p["decollo"] = [35.82, 36.95]
    n = len(c.post("/api/piano/dji-fly/tratte", json=p).json())
    assert n >= 2
    for formato, estensione in (("plan", "plan"), ("mavlink", "mavlink"), ("litchi", "csv")):
        r = c.post(f"/api/piano/esporta/{formato}", json=p)
        assert r.status_code == 200 and r.headers["content-disposition"].endswith(f'-{formato}.zip"')
        nomi = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
        assert sum(1 for x in nomi if x.endswith("." + estensione)) == n and "LEGGIMI.txt" in nomi
        # una tratta sola: il file nudo, come lo vuole il telefono
        r1 = c.post(f"/api/piano/esporta/{formato}", params={"tratta": 0}, json=p)
        assert r1.status_code == 200 and r1.headers["content-disposition"].endswith(f'.{estensione}"')
        assert c.post(f"/api/piano/esporta/{formato}", params={"tratta": n}, json=p).status_code == 404
    r = c.post("/api/piano/esporta/kmz", params={"tratta": 1}, json=p)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/vnd.google-earth.kmz")
    assert zipfile.ZipFile(io.BytesIO(r.content)).namelist() == ["wpmz/template.kml", "wpmz/waylines.wpml"]
    plan = json.loads(c.post("/api/piano/esporta/plan", params={"tratta": 0}, json=p).content)
    assert plan["mission"]["plannedHomePosition"][:2] == [35.82, 36.95]
    # il KML porta il decollo, e le tratte dicono la loro chiave
    assert "<description>decollo</description>" in c.post("/api/piano/esporta/kml", json=p).text
    tratte = c.post("/api/piano/dji-fly/tratte", json=p).json()
    assert tratte[0]["chiave"] == "0-1" and tratte[0]["decollo"] == [35.82, 36.95] and tratte[0]["nome"].endswith(".kmz")
    assert c.post("/api/piano/esporta/docx", json=p).status_code == 404


def test_la_singola_tratta_riparte_da_un_waypoint(storage, settings):
    c = client(storage, settings)
    p = piano_tuqan()
    intera = c.post("/api/piano/esporta/mavlink", params={"tratta": 0}, json=p).text
    ripresa = c.post("/api/piano/esporta/mavlink", params={"tratta": 0, "da": 5}, json=p)
    assert ripresa.status_code == 200 and ripresa.headers["content-disposition"].endswith('-da5.mavlink"')
    conta = lambda testo: sum(1 for r in testo.splitlines()[1:] if r.split("\t")[3] == "16")
    assert conta(ripresa.text) == conta(intera) - 5
    kmz = c.post("/api/piano/esporta/kmz", params={"tratta": 0, "da": 5}, json=p)
    assert kmz.status_code == 200 and kmz.headers["content-disposition"].endswith('-da5.kmz"')
    assert c.post("/api/piano/esporta/mavlink", params={"tratta": 40, "da": 1}, json=p).status_code == 404
    assert c.post("/api/piano/esporta/kml", params={"tratta": 0, "da": 1}, json=p).status_code == 404


def test_il_video_della_simulazione(storage, settings, monkeypatch):
    import shutil
    c = client(storage, settings)
    monkeypatch.setattr(shutil, "which", lambda nome: None)
    assert c.get("/api/piano/video").json() == {"ffmpeg": False}
    assert c.post("/api/piano/video/mp4", content=b"x", headers={"Content-Type": "video/webm"}).status_code == 400
    monkeypatch.setattr(shutil, "which", lambda nome: "/usr/bin/ffmpeg-finto")
    assert c.get("/api/piano/video").json() == {"ffmpeg": True}
    assert c.post("/api/piano/video/mp4", content=b"", headers={"Content-Type": "video/webm"}).status_code == 400


def test_la_scheda_excel_delle_tratte(storage, settings):
    c = client(storage, settings)
    r = c.post("/api/piano/esporta/xlsx", json=piano_tuqan())
    assert r.status_code == 200 and r.headers["content-disposition"].endswith('-tratte.xlsx"')
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats")
    from openpyxl import load_workbook
    assert load_workbook(io.BytesIO(r.content)).sheetnames[0] == "Tratte"


def test_la_scheda_html_e_le_mappe_delle_tratte(storage, settings):
    c = client(storage, settings)
    piano = piano_tuqan()
    n = len(piano_volo.tratte_del_piano(piano))
    r = c.post("/api/piano/esporta/xlsx", json=piano)
    from openpyxl import load_workbook
    assert len(load_workbook(io.BytesIO(r.content)).sheetnames) == 4 + n
    r = c.post("/api/piano/esporta/xlsx?immagini=false", json=piano)
    assert len(load_workbook(io.BytesIO(r.content)).sheetnames) == 4
    r = c.post("/api/piano/esporta/html", json=piano)
    assert r.status_code == 200 and r.headers["content-disposition"].endswith('-scheda.html"')
    assert r.headers["content-type"].startswith("text/html") and r.text.count('<section class="tratta"') == n
    assert r.text.count("data:image/jpeg;base64,") == n
    r = c.post("/api/piano/esporta/immagini", json=piano)
    assert r.status_code == 200 and r.headers["content-disposition"].endswith('-mappe.zip"')
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        assert len(z.namelist()) == n and all(nome.endswith(".jpg") for nome in z.namelist())
    r = c.post("/api/piano/esporta/immagini?tratta=0", json=piano)
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content[:3] == b"\xff\xd8\xff"
    assert r.headers["content-disposition"].endswith('.jpg"')
    assert c.post("/api/piano/esporta/immagini?tratta=99", json=piano).status_code == 404


def test_la_copia_di_una_tratta_sola_per_la_barra(storage, settings, tmp_path, dispositivo_dji):
    waypoint, u1, u2 = dispositivo_dji["waypoint"], dispositivo_dji["uuid1"], dispositivo_dji["uuid2"]
    c = client(storage, settings)
    piano = piano_tuqan()
    n = len(piano_volo.tratte_del_piano(piano))
    contenitori = [u1, u2] + [u2] * (n - 2)
    r = c.post("/api/piano/dji-fly/copia", json={"piano": piano, "percorso": str(waypoint), "contenitori": contenitori, "solo": 1})
    assert r.status_code == 200, r.text
    esiti = r.json()["copiati"]
    assert len(esiti) == 1 and esiti[0]["contenitore"] == u2 and esiti[0]["verificato"] is True
    assert (waypoint / u2 / f"{u2}.kmz").stat().st_size == esiti[0]["byte"] == esiti[0]["letti"]
    assert c.post("/api/piano/dji-fly/copia", json={"piano": piano, "percorso": str(waypoint), "contenitori": contenitori, "solo": 99}).status_code == 400


def test_lo_zip_e_la_copia_portano_le_anteprime_per_dji_fly(storage, settings, dispositivo_dji):
    waypoint, u1, u2 = dispositivo_dji["waypoint"], dispositivo_dji["uuid1"], dispositivo_dji["uuid2"]
    c = client(storage, settings)
    piano = piano_tuqan()
    n = len(piano_volo.tratte_del_piano(piano))
    contenitori = [u1, u2] + [f"AAAAAAAA-0000-0000-0000-{k:012d}" for k in range(n - 2)]   # distinti, come vuole lo zip
    r = c.post("/api/piano/dji-fly/zip", json={"piano": piano, "contenitori": contenitori[:n]})
    assert r.status_code == 200, r.text
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        assert f"map_preview/{u1}/{u1}.jpg" in z.namelist() and z.read(f"map_preview/{u1}/{u1}.jpg")[:3] == b"\xff\xd8\xff"
    r = c.post("/api/piano/dji-fly/zip", json={"piano": piano, "contenitori": contenitori[:n], "anteprime": False})
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        assert not any(nome.startswith("map_preview/") for nome in z.namelist())
    r = c.post("/api/piano/dji-fly/copia", json={"piano": piano, "percorso": str(waypoint), "contenitori": contenitori, "solo": 0})
    assert r.status_code == 200 and r.json()["copiati"][0]["anteprima"].endswith(f"{u1}.jpg")
    assert (waypoint / "map_preview" / u1 / f"{u1}.jpg").stat().st_size > 1000


def test_le_cartelle_dicono_se_sono_solo_da_leggere(storage, settings, dispositivo_dji):
    c = client(storage, settings)
    r = c.get("/api/piano/dji-fly/cartelle?" + urlencode({"percorso": str(dispositivo_dji["radice"])}))
    voce = r.json()["cartelle"][0]
    assert voce["solaLettura"] is False and voce["missioni"][0]["nomeDji"]


def test_l_ora_di_creazione_arriva_dalla_pagina_o_dal_piano(storage, settings, dispositivo_dji):
    from photo3d_server import dji_fly
    waypoint, u1, u2 = dispositivo_dji["waypoint"], dispositivo_dji["uuid1"], dispositivo_dji["uuid2"]
    c = client(storage, settings)
    piano = piano_tuqan()
    tratte = piano_volo.tratte_del_piano(piano)
    n = len(tratte)
    contenitori = [u1, u2] + [f"AAAAAAAA-0000-0000-0000-{k:012d}" for k in range(n - 2)]
    piano["djiFly"] = {tratte[1].chiave: {"cartella": u2, "nomeDji": "x", "creata": 1_600_000_000}}
    r = c.post("/api/piano/dji-fly/zip", json={"piano": piano, "contenitori": contenitori, "anteprime": False,
                                               "create": [1_700_000_000] + [None] * (n - 1)})
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        assert dji_fly.info_kmz(z.read(f"{u1}/{u1}.kmz"))[2] == 1_700_000_000.0     # dalla pagina
        assert dji_fly.info_kmz(z.read(f"{u2}/{u2}.kmz"))[2] == 1_600_000_000.0     # dal piano
        terzo = contenitori[2]
        assert dji_fly.info_kmz(z.read(f"{terzo}/{terzo}.kmz"))[2] not in (1_700_000_000.0, 1_600_000_000.0)
