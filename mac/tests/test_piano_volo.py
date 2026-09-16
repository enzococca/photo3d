"""Il banco di prova è Tell Tuqan: il piano scritto a mano dice 18 strisciate a passo 47 m e
648 scatti a 110 m col Mini 4 Pro. Se il modulo ritrova quei numeri, i conti tornano."""
import io
import json
import math
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from photo3d_server import piano_volo as pv

DATI = Path(__file__).parent / "data"
MINI4 = pv.camera("mini4pro")
CENTRO = (35.8277, 36.9588)


def rettangolo(larghezza_m, altezza_m):
    d_lat = altezza_m / 2 / pv.METRI_PER_GRADO
    d_lon = larghezza_m / 2 / pv.metri_per_grado_lon(CENTRO[0])
    return [(CENTRO[0] - d_lat, CENTRO[1] - d_lon), (CENTRO[0] - d_lat, CENTRO[1] + d_lon),
            (CENTRO[0] + d_lat, CENTRO[1] + d_lon), (CENTRO[0] + d_lat, CENTRO[1] - d_lon)]


def blocco_a(modo="intervallo", alta=True):
    return {"tipo": "griglia", "nome": "A nadirale", "area": rettangolo(846, 822), "quota": 110,
            "inclinazione": -90, "avanti": 80, "lato": 70, "orientamento": 0, "velocita": 5, "modo": modo, "alta": alta}


def piano_tuqan():
    return {"nome": "Tell Tuqan", "camera": "mini4pro", "alta": True, "minutiBatteria": 18,
            "blocchi": [blocco_a(), {"tipo": "anello", "nome": "D anello alto", "centro": CENTRO, "raggio": 200,
                                     "quota": 75, "inclinazione": -35, "avanti": 80, "velocita": 4, "alta": False}]}


def locale(el):
    return el.tag.rsplit("}", 1)[-1]


def valori(radice, nome):
    return [e.text.strip() for e in radice.iter() if locale(e) == nome and e.text]


def test_la_griglia_del_tell_ritrova_le_18_strisciate():
    scatti = pv.griglia(rettangolo(846, 822), 110, 0.80, 0.70, MINI4)
    assert 620 <= len(scatti) <= 660
    assert MINI4.impronta(110) * 0.30 == pytest.approx(47.3, abs=0.5)
    assert MINI4.impronta_corta(110) * 0.20 == pytest.approx(23.6, abs=0.5)
    assert MINI4.gsd_cm(110, True) == pytest.approx(1.95, abs=0.02)
    assert MINI4.gsd_cm(110, False) == pytest.approx(3.91, abs=0.03)
    svolte = pv.semplifica(scatti, 1.0)
    assert len(svolte) == 36
    assert pv.lunghezza(svolte) / 1000 == pytest.approx(15.6, abs=0.6)


def test_scatto_a_intervallo_5_secondi_a_48_mp():
    p, perimetro = pv.percorso_da_blocco(blocco_a(), {"camera": "mini4pro"})
    assert len(perimetro) == 4
    assert p.intervallo == 5.0
    assert p.velocita_effettiva == pytest.approx(4.72, abs=0.05)
    assert 600 <= p.scatti() <= 700
    assert 48 <= p.minuti() <= 65
    avvisi = p.avvisi(18)
    assert "velocita_ridotta" in avvisi and "piu_tratte" in avvisi and "quota_oltre_120" not in avvisi
    anello = pv.Percorso("anello", p.punti, 75, passo_foto=11.0, velocita=4.0, intervallo_minimo=2.0)
    assert anello.intervallo == 3.0
    assert anello.velocita_effettiva == pytest.approx(3.67, abs=0.05)


def test_le_tratte_stanno_in_una_batteria():
    p, _ = pv.percorso_da_blocco(blocco_a(), {"camera": "mini4pro"})
    tratte = p.tratte(15)
    assert 3 <= len(tratte) <= 6
    for t in tratte:
        assert t.percorso.minuti() <= 15.5
        assert len(t.percorso.punti) <= pv.MAX_PUNTI_PER_TRATTA
        assert t.percorso.punti == p.punti[t.da:t.a + 1]
    assert tratte[0].da == 0 and tratte[-1].a == len(p.punti) - 1
    for a, b in zip(tratte, tratte[1:]):
        assert a.a == b.da
    per_punto, _ = pv.percorso_da_blocco(blocco_a("per_punto", False), {"camera": "mini4pro"})
    t2 = per_punto.tratte(15)
    assert all(len(t.percorso.punti) <= pv.MAX_PUNTI_PER_TRATTA for t in t2)
    for a, b in zip(t2, t2[1:]):
        assert a.a + 1 == b.da
    assert sum(len(t.percorso.punti) for t in t2) == len(per_punto.punti)


def test_il_kmz_ha_i_due_file_di_dji_e_il_codice_del_mini():
    p, _ = pv.percorso_da_blocco(blocco_a(), {"camera": "mini4pro"})
    dati = pv.kmz(p, MINI4, adesso_ms=1_700_000_000_000)
    with zipfile.ZipFile(io.BytesIO(dati)) as z:
        assert sorted(z.namelist()) == ["wpmz/template.kml", "wpmz/waylines.wpml"]
        modello = ET.fromstring(z.read("wpmz/template.kml"))
        linee = ET.fromstring(z.read("wpmz/waylines.wpml"))
    assert valori(modello, "droneEnumValue") == ["68"]
    assert valori(modello, "createTime") == ["1700000000000"]
    # il template ha gli stessi punti: DJI Fly ricostruisce la missione da lì quando la risalva
    assert valori(modello, "templateType") == ["waypoint"] and valori(modello, "globalHeight") == ["110"]
    assert valori(modello, "gimbalPitchMode") == ["usePointSetting"]
    assert len(valori(modello, "index")) == 36 and valori(modello, "index") == valori(linee, "index")
    assert valori(modello, "coordinates") == valori(linee, "coordinates")
    assert valori(modello, "height") == [] and valori(modello, "globalWaypointTurnMode") == []
    assert len(valori(linee, "index")) == 36
    assert valori(linee, "executeHeight")[0] == "110"
    assert valori(linee, "waypointHeadingMode")[0] == "followWayline"
    assert valori(linee, "waypointTurnMode")[0] == "toPointAndStopWithDiscontinuityCurvature"
    assert valori(linee, "actionActuatorFunc") == ["gimbalRotate"]
    assert valori(linee, "gimbalPitchRotateAngle") == ["-90"]
    assert valori(linee, "takeOffSecurityHeight") == []
    # si rilegge e dà lo stesso percorso
    riletto = pv.leggi_file("prova.kmz", dati, MINI4).percorsi[0]
    assert len(riletto.punti) == 36 and riletto.quota == 110 and riletto.inclinazione == -90
    assert riletto.modo == "intervallo" and riletto.poi is None
    assert all(pv.distanza(a, b) < 0.01 for a, b in zip(riletto.punti, p.punti))


def test_i_droni_che_volano_solo_da_dji_fly():
    """Mini 5 Pro, Air 3/3S, Mavic 3 e 4 Pro: il Mobile SDK non li conosce, ma DJI Fly vola il KMZ
    del Mini 4 Pro (codice 68). Stesso file, cambia solo il profilo della camera."""
    solo_fly = [c for c in pv.CAMERE if c.solo_fly]
    assert [c.id for c in solo_fly] == ["mini5pro", "air3", "air3s", "mavic3", "mavic4pro"]
    assert all(c.codice_drone == 68 and not c.enterprise and c.payload is None for c in solo_fly)
    assert pv.CAMERE[0].id == "mini4pro" and not pv.CAMERE[0].solo_fly
    # stesse ottiche equivalenti (24 mm), stessa impronta a terra del Mini 4 Pro entro il 2%
    for id_ in ("mini5pro", "air3", "air3s"):
        assert abs(pv.camera(id_).impronta(110) / MINI4.impronta(110) - 1) < 0.02
    # il 1" da 50 MP dà un GSD un po' migliore del 1/1.3" a parità di modo
    mini5 = pv.camera("mini5pro")
    assert mini5.gsd_cm(110, False) < MINI4.gsd_cm(110, False) < 4.0
    assert mini5.gsd_cm(110, True) < 2.0 and mini5.intervallo_minimo(True) == 5.0
    # il Mavic 4 Pro a 28 mm vede meno terreno ma con 100 MP scende sotto i 2 cm a 110 m
    m4 = pv.camera("mavic4pro")
    assert m4.impronta(110) < pv.camera("mavic3").impronta(110) and m4.gsd_cm(110, True) < 1.5
    # il KMZ ha il codice del Mini 4 Pro e nessun elemento Enterprise
    p, _ = pv.percorso_da_blocco(blocco_a(), {"camera": "mini5pro"})
    with zipfile.ZipFile(io.BytesIO(pv.kmz(p, mini5))) as z:
        linee = ET.fromstring(z.read("wpmz/waylines.wpml"))
    assert valori(linee, "droneEnumValue") == ["68"] and valori(linee, "payloadEnumValue") == []
    assert valori(linee, "takeOffSecurityHeight") == [] and valori(linee, "actionGroupMode")[0] == "parallel"
    # la pagina web legge il gruppo e i megapixel dal JSON
    j = mini5.json()
    assert j["soloFly"] is True and j["megapixelAlta"] == 50 and j["altaRisoluzione"] is True
    assert pv.camera("mavic3").json()["altaRisoluzione"] is False


def test_per_punto_e_enterprise():
    p, _ = pv.percorso_da_blocco(blocco_a("per_punto", False), {"camera": "mini4pro"})
    tratta = p.tratte(15)[0]
    linee = ET.fromstring(zipfile.ZipFile(io.BytesIO(pv.kmz(tratta.percorso, MINI4))).read("wpmz/waylines.wpml"))
    funzioni = valori(linee, "actionActuatorFunc")
    assert funzioni.count("takePhoto") == len(tratta.percorso.punti)
    assert funzioni.count("gimbalRotate") == 1
    assert valori(linee, "waypointTurnMode")[0] == "toPointAndPassWithContinuityCurvature"
    m3e = pv.camera("mavic3e")
    l2 = ET.fromstring(zipfile.ZipFile(io.BytesIO(pv.kmz(tratta.percorso, m3e))).read("wpmz/waylines.wpml"))
    assert valori(l2, "takeOffSecurityHeight") == ["20"]
    assert valori(l2, "payloadEnumValue") == ["66"] and valori(l2, "droneEnumValue") == ["77"]
    assert valori(l2, "actionGroupMode")[0] == "sequence"
    assert valori(l2, "fileSuffix")
    # nel template gli Enterprise hanno anche quota e parametri globali della specifica WPML
    t2 = ET.fromstring(zipfile.ZipFile(io.BytesIO(pv.kmz(tratta.percorso, m3e))).read("wpmz/template.kml"))
    assert len(valori(t2, "height")) == len(tratta.percorso.punti) == len(valori(t2, "executeHeight"))
    assert valori(t2, "globalWaypointTurnMode") == [valori(l2, "waypointTurnMode")[0]]
    assert valori(t2, "globalUseStraightLine") == ["0"] and valori(t2, "templateType") == ["waypoint"]


def test_l_anello_guarda_il_centro():
    p, _ = pv.percorso_da_blocco(piano_tuqan()["blocchi"][1], piano_tuqan())
    assert p.poi == CENTRO
    assert len(p.punti) == 37 and p.punti[0] == p.punti[-1]
    assert p.lunghezza == pytest.approx(2 * math.pi * 200, rel=0.01)
    assert p.intervallo == 5.0                  # passo 16 m a 4 m/s -> 4 s -> 5 s DJI, 3,2 m/s
    linee = ET.fromstring(zipfile.ZipFile(io.BytesIO(pv.kmz(p, MINI4))).read("wpmz/waylines.wpml"))
    assert valori(linee, "waypointHeadingMode")[0] == "towardPOI"
    assert valori(linee, "waypointPoiPoint")[0].startswith("35.8277")
    assert valori(linee, "waypointTurnMode")[0] == "toPointAndPassWithContinuityCurvature"
    assert valori(linee, "waypointGimbalPitchAngle")[0] == "-35"


def test_il_kml_del_tell_entra_con_i_cinque_blocchi():
    letto = pv.leggi_file("piano_volo_mini4pro.kml", (DATI / "piano_volo_mini4pro.kml").read_bytes(), MINI4, alta=True)
    assert len(letto.percorsi) == 5 and letto.aree == []
    a = letto.percorsi[0]
    assert a.nome == "A  nadirale" and a.quota == 110 and a.inclinazione == -90 and a.scatti_dichiarati == 648
    assert len(a.punti) == 36 and a.poi is None
    assert a.lunghezza / 1000 == pytest.approx(15.6, abs=0.4)
    assert abs(a.scatti() - 648) <= 70
    e = letto.percorsi[4]
    assert e.quota == 55 and e.inclinazione == -25 and e.poi is not None and 12 <= len(e.punti) <= 100


def test_il_geojson_porta_velocita_e_scatti_e_il_poligono_diventa_area():
    letto = pv.leggi_file("piano.geojson", (DATI / "piano_volo_mini4pro.geojson").read_bytes(), MINI4)
    assert len(letto.percorsi) == 5
    b = letto.percorsi[1]
    assert b.nome == "B  obliquo N-S" and b.velocita == 4.5 and b.inclinazione == -45 and b.scatti_dichiarati == 325
    assert letto.percorsi[3].poi is not None
    geo = json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"name": "tell"},
           "geometry": {"type": "Polygon", "coordinates": [[[36.95, 35.82], [36.96, 35.82], [36.96, 35.83], [36.95, 35.83], [36.95, 35.82]]]}}]})
    area = pv.leggi_file("tell.geojson", geo.encode(), MINI4)
    assert area.percorsi == [] and len(area.aree) == 1 and len(area.aree[0]) == 4
    kml_area = ('<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><name>tell</name><Polygon><outerBoundaryIs>'
                '<LinearRing><coordinates>36.95,35.82,0 36.96,35.82,0 36.96,35.83,0 36.95,35.83,0 36.95,35.82,0</coordinates>'
                '</LinearRing></outerBoundaryIs></Polygon></Placemark></Document></kml>')
    assert len(pv.leggi_file("area.kml", kml_area.encode(), MINI4).aree[0]) == 4


def test_kml_e_geojson_esportati_si_rileggono():
    piano = piano_tuqan()
    percorsi = pv.percorsi_del_piano(piano)
    rientrati = pv.leggi_file("Tuqan.kml", pv.kml(percorsi, "Tuqan").encode(), MINI4, alta=True).percorsi
    assert len(rientrati) == 2
    assert len(rientrati[0].punti) == 36 and rientrati[0].quota == 110 and rientrati[0].inclinazione == -90
    assert rientrati[0].velocita == pytest.approx(percorsi[0].velocita_effettiva, abs=0.01)
    assert rientrati[0].scatti_dichiarati == percorsi[0].scatti()
    assert rientrati[1].poi is not None and rientrati[1].quota == 75 and rientrati[1].inclinazione == -35
    geo = pv.leggi_file("Tuqan.geojson", pv.geojson(percorsi, MINI4, True, [piano["blocchi"][0]["area"]]).encode(), MINI4).percorsi
    assert len(geo) == 2 and geo[1].poi is not None and geo[0].velocita == pytest.approx(percorsi[0].velocita_effettiva, abs=0.01)


def test_calcola_e_zip_kmz_del_piano():
    piano = piano_tuqan()
    r = pv.calcola(piano)
    assert r["camera"]["id"] == "mini4pro"
    assert [b["tipo"] for b in r["blocchi"]] == ["griglia", "anello"]
    a = r["blocchi"][0]
    assert a["waypoint"] == 36 and 600 <= a["scatti"] <= 700 and len(a["perimetro"]) == 4
    assert a["intervallo"] == 5.0 and a["velocitaEffettiva"] == pytest.approx(4.72, abs=0.05)
    assert a["gsdCm"] == pytest.approx(1.95, abs=0.02) and len(a["tratte"]) >= 3
    assert "piu_tratte" in a["avvisi"]
    d = r["blocchi"][1]
    assert d["poi"] == list(CENTRO) and d["gsdCm"] == pytest.approx(2.67, abs=0.03)
    assert r["totale"]["scatti"] == a["scatti"] + d["scatti"]
    with zipfile.ZipFile(io.BytesIO(pv.zip_kmz(piano))) as z:
        nomi = z.namelist()
    assert "tell-tuqan.kml" in nomi
    assert len([n for n in nomi if n.endswith(".kmz")]) == r["totale"]["tratte"]
    assert any("tratta1" in n and "a-nadirale" in n for n in nomi)


def test_i_piani_si_salvano_e_si_rileggono(tmp_path):
    piani = pv.Piani(tmp_path)
    assert piani.elenca() == []
    id_ = piani.salva(piano_tuqan())
    assert id_ == "tell-tuqan"
    voci = piani.elenca()
    assert len(voci) == 1 and voci[0]["nome"] == "Tell Tuqan" and voci[0]["blocchi"] == 2 and voci[0]["scatti"] > 600
    assert piani.carica("tell-tuqan")["salvato"].endswith("Z")
    for nome in ("piano.json", "piano.kml", "piano.geojson", "piano-kmz.zip"):
        assert piani.file(id_, nome).is_file()
    assert piani.file(id_, "../../etc/passwd") is None
    letto = pv.leggi_file("piano.kml", piani.file(id_, "piano.kml").read_bytes(), MINI4)
    assert len(letto.percorsi) == 2
    assert piani.elimina(id_) and piani.elenca() == []


def test_un_blocco_spento_resta_nel_piano_ma_non_conta_e_non_si_esporta(tmp_path):
    piano = piano_tuqan()
    piano["blocchi"][1]["attivo"] = False
    r = pv.calcola(piano)
    assert [b["attivo"] for b in r["blocchi"]] == [True, False]
    assert r["blocchi"][1]["scatti"] > 0                     # i numeri si vedono lo stesso
    assert r["totale"]["scatti"] == r["blocchi"][0]["scatti"] and r["totale"]["blocchi"] == 1
    assert len(pv.percorsi_del_piano(piano)) == 1 and len(pv.percorsi_del_piano(piano, solo_attivi=False)) == 2
    with zipfile.ZipFile(io.BytesIO(pv.zip_kmz(piano))) as z:
        assert not any("anello" in n for n in z.namelist())
    piani = pv.Piani(tmp_path)
    id_ = piani.salva(piano)
    voce = piani.elenca()[0]
    assert voce["blocchi"] == 1 and voce["blocchiTotali"] == 2
    assert len(piani.carica(id_)["blocchi"]) == 2            # il piano salvato tiene anche il blocco spento
    letto = pv.leggi_file("piano.kml", piani.file(id_, "piano.kml").read_bytes(), MINI4)
    assert [p.nome for p in letto.percorsi] == ["A nadirale"]


def test_un_percorso_a_mano_puo_chiudersi_ad_anello_o_mirare_a_un_punto():
    contorno = [(35.8270, 36.9575), (35.8272, 36.9600), (35.8284, 36.9603), (35.8288, 36.9580), (35.8278, 36.9570)]
    anello = {"tipo": "percorso", "nome": "Contorno del tell", "punti": contorno, "chiuso": True, "versoCentro": True,
              "quota": 60, "inclinazione": -40, "avanti": 80, "velocita": 4}
    p, _ = pv.percorso_da_blocco(anello, {"camera": "mini4pro"})
    assert p.punti[0] == p.punti[-1] and len(p.punti) == 6            # chiuso sul primo punto
    assert p.poi is not None and pv.distanza(p.poi, pv.centroide(contorno)) < 0.01
    strada = {"tipo": "percorso", "nome": "Strada", "punti": contorno[:3], "quota": 50, "inclinazione": -90,
              "poi": [35.8300, 36.9600]}
    q, _ = pv.percorso_da_blocco(strada, {"camera": "mini4pro"})
    assert q.punti == contorno[:3] and q.poi == (35.8300, 36.9600)
    # la mira sopravvive a KML e GeoJSON, anche su un percorso aperto; l'anello a mano resta un anello
    letti = pv.leggi_file("mano.kml", pv.kml([p, q], "mano").encode(), MINI4).percorsi
    assert pv.distanza(letti[0].poi, p.poi) < 0.01 and letti[1].poi == (35.83, 36.96)
    geo = pv.leggi_file("mano.geojson", pv.geojson([p, q], MINI4, False).encode(), MINI4).percorsi
    assert geo[1].poi == (35.83, 36.96) and pv.distanza(geo[0].poi, p.poi) < 0.01
    linee = ET.fromstring(zipfile.ZipFile(io.BytesIO(pv.kmz(q, MINI4))).read("wpmz/waylines.wpml"))
    assert valori(linee, "waypointHeadingMode")[0] == "towardPOI"


def test_col_volo_che_segue_il_terreno_ogni_punto_ha_la_sua_quota():
    """Le quote per punto finiscono nel KMZ: è così che il GSD resta costante in salita."""
    import io
    import re
    import zipfile
    p = pv.Percorso(nome="salita", punti=[(35.82, 36.95), (35.821, 36.95), (35.822, 36.95)],
                    quota=60.0, quote=[60.0, 72.0, 84.0], modo="per_punto")
    assert p.quota_del_punto(1) == 72.0
    assert pv.Percorso(nome="piano", punti=p.punti, quota=60.0).quota_del_punto(1) == 60.0
    dati = pv.kmz(p, pv.camera("mini4pro"))
    with zipfile.ZipFile(io.BytesIO(dati)) as z:
        linee = z.read("wpmz/waylines.wpml").decode()
    assert re.findall(r"<wpml:executeHeight>([0-9.]+)</wpml:executeHeight>", linee) == ["60", "72", "84"]
