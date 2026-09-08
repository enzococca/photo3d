"""La scheda Excel del piano: una riga per tratta, i blocchi, il piano, i waypoint, con gli
stessi numeri del calcolo."""
import io

from openpyxl import load_workbook

from photo3d_server import piano_volo as pv, scheda_volo


def test_la_scheda_ha_una_riga_per_tratta_con_i_numeri_del_calcolo(piano_di_prova):
    piano = dict(piano_di_prova, decollo=[35.82, 36.95])
    wb = load_workbook(io.BytesIO(scheda_volo.excel(piano, immagini=False)))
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


def test_un_foglio_per_tratta_con_i_valori_e_la_mappa(piano_di_prova):
    tratte = pv.tratte_del_piano(piano_di_prova)
    wb = load_workbook(io.BytesIO(scheda_volo.excel(piano_di_prova)))
    assert wb.sheetnames[:4] == ["Tratte", "Blocchi", "Piano", "Waypoint"]
    fogli = wb.sheetnames[4:]
    assert len(fogli) == len(tratte) and fogli[0] == "T1 A nadirale" and all(len(n) <= 31 for n in fogli)
    ws = wb[fogli[0]]
    assert ws["A1"].value.startswith("Tell Tuqan · A nadirale · tratta 1 di")
    voci = {r[0]: r[1] for r in ws.iter_rows(min_row=5, max_col=2, values_only=True) if r[0]}
    assert voci["Quota (m)"] == 110 and voci["Tratta"].startswith("1 di") and voci["File"].endswith(".kmz")
    assert len(ws._images) == 1 and ws._images[0].anchor._from.col == 3   # la mappa in D4
    ultimo = wb[fogli[-1]]
    assert ultimo["A1"].value.startswith("Tell Tuqan · D anello alto")


def test_la_scheda_html_ha_le_tabelle_e_una_sezione_per_tratta_con_la_mappa(piano_di_prova):
    tratte = pv.tratte_del_piano(piano_di_prova)
    pagina = scheda_volo.html(piano_di_prova)
    assert pagina.startswith("<!doctype html>") and "<title>Tell Tuqan · scheda delle tratte</title>" in pagina
    assert pagina.count('<section class="tratta"') == len(tratte)
    assert pagina.count('<img src="data:image/jpeg;base64,') == len(tratte)
    assert "A nadirale · tratta 1 di" in pagina and "D anello alto" in pagina and "GSD (cm/px)" in pagina
    conti = pv.calcola(piano_di_prova)["totale"]
    assert f"<b>{conti['scatti']}</b><span>scatti</span>" in pagina
    senza = scheda_volo.html(piano_di_prova, immagini=False)
    assert "<img" not in senza and senza.count('<section class="tratta"') == len(tratte)
    # niente HTML dentro dal nome del piano
    strano = dict(piano_di_prova, nome="<b>x</b>")
    assert "<b>x</b>" not in scheda_volo.html(strano, immagini=False)


def test_la_scheda_riporta_la_missione_dji_fly_di_ogni_tratta(piano_di_prova):
    tratte = pv.tratte_del_piano(piano_di_prova)
    piano = dict(piano_di_prova, djiFly={tratte[0].chiave: {"cartella": "550E8400-E29B-41D4-A716-446655440000", "nomeDji": "08/09/2026 08:01:35"}})
    wb = load_workbook(io.BytesIO(scheda_volo.excel(piano, immagini=False)))
    ws = wb["Tratte"]
    titoli = [c.value for c in ws[3]]
    col = {t: i for i, t in enumerate(titoli)}
    righe = list(ws.iter_rows(min_row=4, max_row=3 + len(tratte), values_only=True))
    assert righe[0][col["Missione DJI Fly"]] == "08/09/2026 08:01:35" and righe[0][col["Cartella DJI Fly"]].startswith("550E8400")
    assert righe[1][col["Missione DJI Fly"]] is None
    pagina = scheda_volo.html(piano, immagini=False)
    assert "08/09/2026 08:01:35" in pagina
    from photo3d_server import mappa_tratta
    assert "DJI Fly 08/09/2026 08:01:35" in mappa_tratta.didascalia(piano, tratte[0])[0]
