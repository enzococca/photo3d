"""I piani per i droni non DJI: QGroundControl, Parrot e Litchi, scritti tratta per tratta, e le
tratte del piano col decollo per tratta."""
import csv
import io
import json
import zipfile

import pytest

from photo3d_server import formati_volo as fv, piano_volo as pv


def percorso(modo="intervallo", poi=None):
    punti = [(35.8277, 36.9588), (35.8287, 36.9588), (35.8287, 36.9598), (35.8277, 36.9598)]
    return pv.Percorso(nome="prova", punti=punti, quota=60.0, velocita=5.0, inclinazione=-90.0, modo=modo,
                       passo_foto=12.0, intervallo_minimo=2.0, poi=poi)


def test_la_rotta_in_gradi():
    assert fv.rotta_gradi((35.0, 36.0), (36.0, 36.0)) == pytest.approx(0.0)
    assert fv.rotta_gradi((35.0, 36.0), (35.0, 37.0)) == pytest.approx(90.0, abs=0.5)
    assert fv.rotta_gradi((35.0, 36.0), (34.0, 36.0)) == pytest.approx(180.0)


def test_il_plan_di_qgroundcontrol_ha_decollo_scatto_a_distanza_waypoint_e_rientro():
    d = json.loads(fv.qgc_plan(percorso(), decollo=(35.8270, 36.9580), nome="prova"))
    assert d["fileType"] == "Plan" and d["mission"]["plannedHomePosition"][:2] == [35.827, 36.958]
    comandi = [v["command"] for v in d["mission"]["items"]]
    assert comandi[:3] == [22, 178, 205]                    # decollo, velocità, camera
    assert comandi.count(16) == 4 and comandi[-1] == 20     # i quattro waypoint e il rientro
    assert comandi.count(206) == 2                          # scatto a distanza: parte al primo punto, si ferma alla fine
    trigger = [v for v in d["mission"]["items"] if v["command"] == 206]
    assert trigger[0]["params"][0] == pytest.approx(12.0, abs=0.5) and trigger[1]["params"][0] == 0
    wp = [v for v in d["mission"]["items"] if v["command"] == 16][0]
    assert wp["frame"] == 3 and wp["Altitude"] == 60 and wp["params"][4:] == [35.8277, 36.9588, 60.0]
    assert [v["doJumpId"] for v in d["mission"]["items"]] == list(range(1, len(comandi) + 1))
    # per punto: una foto a ogni waypoint, niente scatto a distanza; con la mira c'è il ROI
    d2 = json.loads(fv.qgc_plan(percorso("per_punto", poi=(35.8282, 36.9593))))
    c2 = [v["command"] for v in d2["mission"]["items"]]
    assert c2.count(2000) == 4 and 206 not in c2 and 195 in c2
    assert d2["mission"]["plannedHomePosition"][:2] == [35.8277, 36.9588]   # senza decollo: il primo punto


def test_il_mavlink_di_parrot_e_nel_dialetto_di_groundsdk():
    testo = fv.parrot_mavlink(percorso())
    righe = testo.splitlines()
    assert righe[0] == "QGC WPL 120"
    campi = [r.split("\t") for r in righe[1:]]
    assert [c[0] for c in campi] == [str(i) for i in range(len(campi))]     # indici in fila
    assert all(c[1] == "0" and c[2] == "3" and c[-1] == "1" for c in campi)  # corrente, frame, autocontinue
    comandi = [int(c[3]) for c in campi]
    assert comandi[:3] == [22, 178, 205] and comandi[-2:] == [2001, 20]
    assert comandi.count(16) == 4 and 50001 in comandi and comandi.count(2000) == 1
    gpslapse = campi[comandi.index(50001)]
    assert float(gpslapse[4]) == 1.0 and float(gpslapse[5]) == pytest.approx(12.0, abs=0.5)
    wp = campi[comandi.index(16)]
    assert float(wp[8]) == pytest.approx(35.8277) and float(wp[9]) == pytest.approx(36.9588) and float(wp[10]) == 60.0
    assert float(wp[7]) == pytest.approx(0.0, abs=0.5)      # muso lungo la rotta: verso nord
    # con la mira: ROI e muso verso il centro; per punto: una foto a ogni waypoint
    c2 = [int(r.split("\t")[3]) for r in fv.parrot_mavlink(percorso("per_punto", poi=(35.8282, 36.9593))).splitlines()[1:]]
    assert 201 in c2 and c2.count(2000) == 4 and 50001 not in c2


def test_il_csv_di_litchi_ha_le_colonne_del_mission_hub():
    righe = list(csv.DictReader(io.StringIO(fv.litchi_csv(percorso()))))
    assert len(righe) == 4
    assert list(righe[0].keys())[:8] == ["latitude", "longitude", "altitude(m)", "heading(deg)", "curvesize(m)",
                                         "rotationdir", "gimbalmode", "gimbalpitchangle"]
    assert list(righe[0].keys())[-2:] == ["photo_timeinterval", "photo_distinterval"]
    assert righe[0]["altitude(m)"] == "60.0" and righe[0]["gimbalmode"] == "2" and righe[0]["gimbalpitchangle"] == "-90"
    assert righe[0]["actiontype1"] == "-1" and float(righe[0]["photo_distinterval"]) == pytest.approx(12.0, abs=0.5)
    assert righe[0]["altitudemode"] == "0" and float(righe[0]["speed(m/s)"]) > 0
    per_punto = list(csv.DictReader(io.StringIO(fv.litchi_csv(percorso("per_punto", poi=(35.8282, 36.9593))))))
    assert per_punto[0]["actiontype1"] == "1" and per_punto[0]["photo_distinterval"] == "-1"
    assert per_punto[0]["gimbalmode"] == "1" and per_punto[0]["poi_latitude"] == "35.8282000"


def test_le_tratte_del_piano_hanno_chiave_e_decollo(piano_di_prova):
    piano = dict(piano_di_prova)
    tratte = pv.tratte_del_piano(piano)
    assert len(tratte) >= 2 and all(t.decollo is None for t in tratte)
    chiavi = [t.chiave for t in tratte]
    assert chiavi[0] == "0-1" and all(c.startswith(("0-", "1-")) for c in chiavi) and len(set(chiavi)) == len(chiavi)
    assert [f"{t.nome_file}.kmz" for t in tratte] == [n for n, _ in pv.kmz_per_tratta(piano)]
    # il decollo generale vale per tutte, quello per tratta vince
    piano["decollo"] = [35.82, 36.95]
    piano["decolli"] = {chiavi[1]: [35.83, 36.96]}
    tratte = pv.tratte_del_piano(piano)
    assert tratte[0].decollo == (35.82, 36.95) and tratte[1].decollo == (35.83, 36.96)
    assert tratte[1].json()["decollo"] == [35.83, 36.96] and tratte[1].json()["chiave"] == chiavi[1]
    # e finiscono nel KML come punti
    testo = pv.kml_del_piano(piano)
    assert testo.count("<description>decollo</description>") == 2 and "Decollo " + tratte[1].nome_file in testo
    # un blocco spento non ha tratte
    piano["blocchi"][0]["attivo"] = False
    assert all(t.indice_blocco == 1 for t in pv.tratte_del_piano(piano))


def test_i_file_per_tratta_e_gli_zip(piano_di_prova):
    for formato, (estensione, _, _) in fv.FORMATI.items():
        file = fv.file_per_tratta(piano_di_prova, formato)
        assert len(file) == len(pv.tratte_del_piano(piano_di_prova))
        assert all(n.endswith("." + estensione) for n, _ in file)
        with zipfile.ZipFile(io.BytesIO(fv.zip_formato(piano_di_prova, formato))) as z:
            assert sorted(z.namelist()) == sorted([n for n, _ in file] + ["LEGGIMI.txt"])
    with pytest.raises(ValueError):
        fv.file_per_tratta(piano_di_prova, "docx")


def test_i_profili_dei_droni_non_dji():
    altri = [c for c in pv.CAMERE if c.gruppo == "altro"]
    assert [c.id for c in altri] == ["autel_evo2pro", "autel_liteplus", "anafi", "anafi_ai", "skydio2",
                                    "m2ea", "p4m"]
    assert all(c.app and not c.enterprise for c in altri)
    assert pv.camera("anafi_ai").json()["gruppo"] == "altro" and pv.camera("mini5pro").json()["gruppo"] == "fly"
    assert pv.camera("mini4pro").json()["gruppo"] == "sdk" and pv.camera("mavic3e").json()["gruppo"] == "sdk"
    # 29 mm equivalenti: impronta più stretta del Mini 4 Pro alla stessa quota
    assert pv.camera("autel_evo2pro").impronta(100) < pv.camera("mini4pro").impronta(100)
    # i GSD che DJI dichiara: H/18,9 cm/px per il P4 Multispectral, circa H/55 per la camera da 48 MP del M2EA
    assert pv.camera("p4m").gsd_cm(100, False) == pytest.approx(100 / 18.9, rel=0.01)
    assert pv.camera("m2ea").gsd_cm(100, False) == pytest.approx(100 / 55.5, rel=0.02)


def test_la_ripresa_riparte_dall_ultimo_waypoint_raggiunto():
    p = percorso()
    assert p.da_ripresa(2).punti == p.punti[2:] and p.da_ripresa(0).punti == p.punti
    assert p.da_ripresa(-3).punti == p.punti
    assert len(p.da_ripresa(99).punti) == 2 and p.da_ripresa(99).punti == p.punti[-2:]
    assert p.da_ripresa(1).quota == p.quota and p.da_ripresa(1).modo == p.modo
    righe = fv.parrot_mavlink(p.da_ripresa(2)).splitlines()
    assert sum(1 for r in righe[1:] if r.split("\t")[3] == "16") == 2
