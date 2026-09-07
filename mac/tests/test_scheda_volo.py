"""La scheda Excel del piano: una riga per tratta, i blocchi, il piano, i waypoint, con gli
stessi numeri del calcolo."""
import io

from openpyxl import load_workbook

from photo3d_server import piano_volo as pv, scheda_volo


def test_la_scheda_ha_una_riga_per_tratta_con_i_numeri_del_calcolo(piano_di_prova):
    piano = dict(piano_di_prova, decollo=[35.82, 36.95])
    wb = load_workbook(io.BytesIO(scheda_volo.excel(piano)))
    assert wb.sheetnames == ["Tratte", "Blocchi", "Piano", "Waypoint"]
    ws = wb["Tratte"]
    titoli = [c.value for c in ws[3]]
    assert titoli[:6] == ["N.", "Blocco", "Tipo", "Tratta", "Quota (m)", "Camera (°)"]
    assert "Batterie" in titoli and "GSD (cm/px)" in titoli and "Decollo (lat)" in titoli
    tratte = pv.tratte_del_piano(piano)
    righe = [r for r in ws.iter_rows(min_row=4, max_row=3 + len(tratte), values_only=True)]
    assert len(righe) == len(tratte) >= 2
    col = {t: i for i, t in enumerate(titoli)}
    prima = righe[0]
    assert prima[col["Blocco"]] == "A nadirale" and prima[col["Tipo"]] == "griglia" and prima[col["Tratta"]].startswith("1 di ")
    assert prima[col["Quota (m)"]] == 110 and prima[col["Camera (°)"]] == -90 and prima[col["Sovrapp. avanti (%)"]] == 80
    assert prima[col["Sovrapp. laterale (%)"]] == 70 and prima[col["Direzione strisciate (°)"]] == 0
    assert prima[col["Risoluzione (MP)"]] == 49 and prima[col["Scatto"]] == "a intervallo"
    assert prima[col["GSD (cm/px)"]] == round(pv.camera("mini4pro").gsd_cm(110, True), 2)
    assert prima[col["Decollo (lat)"]] == 35.82 and prima[col["File"]].endswith(".kmz")
    # l'anello: niente sovrapposizione laterale né direzione, ma il punto di mira
    anello = next(r for r in righe if r[col["Tipo"]] == "anello")
    assert anello[col["Sovrapp. laterale (%)"]] is None and anello[col["Punto di mira"]] is not None
    assert anello[col["Risoluzione (MP)"]] == 12
    # i totali tornano col calcolo
    conti = pv.calcola(piano)["totale"]
    totale = [c.value for c in ws[4 + len(tratte)]]
    assert totale[1] == "Totale" and totale[col["Scatti"]] == conti["scatti"] and totale[col["Batterie"]] == conti["batterie"]
    assert sum(r[col["Scatti"]] for r in righe) >= conti["scatti"] - len(tratte)   # le tratte spezzano le strisciate
    # blocchi e piano
    b = list(wb["Blocchi"].iter_rows(min_row=2, values_only=True))
    assert len(b) == 2 and b[0][1] == "A nadirale" and b[0][3] == "sì"
    voci = {r[0]: r[1] for r in wb["Piano"].iter_rows(min_row=2, values_only=True)}
    assert voci["Scatti"] == conti["scatti"] and voci["Tratte"] == len(tratte) and voci["Drone / camera"] == "DJI Mini 4 Pro"
    # i waypoint: tutti quelli delle tratte
    wp = list(wb["Waypoint"].iter_rows(min_row=2, values_only=True))
    assert len(wp) == sum(len(t.percorso.punti) for t in tratte) and wp[0][0] == 1 and wp[0][2] == 0
