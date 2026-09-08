"""La scheda del piano di volo: in Excel e in HTML. Una riga per tratta con tutte le grandezze
(quota, camera, velocità, sovrapposizioni, direzione, scatto, waypoint, scatti, minuti, batterie,
GSD, decollo), i totali per blocco e per piano, tutti i waypoint, e per ogni tratta la sua mappa
con la sola rotta che la riguarda. Gli stessi numeri della pagina del pianificatore, da leggere,
stampare e mandare a chi vola senza il server."""
from __future__ import annotations

import base64
import datetime
import html as html_
import io
import re
from typing import Optional

from openpyxl import Workbook
from openpyxl.drawing.image import Image as ImmagineExcel
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import mappa_tratta, piano_volo as pv

TIPI = {"griglia": "griglia", "anello": "anello", "percorso": "percorso"}
INTESTAZIONE_TRATTE = [
    "N.", "Blocco", "Tipo", "Tratta", "Quota (m)", "Camera (°)", "Velocità richiesta (m/s)", "Velocità effettiva (m/s)",
    "Sovrapp. avanti (%)", "Sovrapp. laterale (%)", "Direzione strisciate (°)", "Risoluzione (MP)", "Scatto",
    "Intervallo (s)", "Passo fra gli scatti (m)", "Waypoint", "Scatti", "Lunghezza (km)", "Minuti di volo", "Batterie",
    "GSD (cm/px)", "Impronta a terra (m)", "Punto di mira", "Decollo (lat)", "Decollo (lon)",
    "Primo punto (lat)", "Primo punto (lon)", "Ultimo punto (lat)", "Ultimo punto (lon)", "File",
    "Missione DJI Fly", "Cartella DJI Fly",
]


def missione_dji(piano: dict, t: pv.TrattaDelPiano) -> tuple[Optional[str], Optional[str]]:
    """Il nome (l'ora di creazione, come lo mostra DJI Fly) e la cartella della missione fittizia
    assegnata alla tratta nel pannello «Copia in DJI Fly», se il piano la ricorda."""
    voce = (piano.get("djiFly") or {}).get(t.chiave) or {}
    return voce.get("nomeDji") or None, voce.get("cartella") or None


def _megapixel(cam: pv.Camera, alta: bool) -> int:
    larghi = cam.pixel_per(alta)
    alti = larghi * cam.altezza_mm / cam.larghezza_mm
    return round(larghi * alti / 1e6)


def _intestazione(ws, riga: int, titoli: list[str]) -> None:
    riempi = PatternFill("solid", fgColor="DDEBF7")
    for k, titolo in enumerate(titoli, 1):
        c = ws.cell(row=riga, column=k, value=titolo)
        c.font = Font(bold=True); c.fill = riempi; c.alignment = Alignment(wrap_text=True, vertical="center")


def _larghezze(ws, larghezze: list[int]) -> None:
    for k, w in enumerate(larghezze, 1):
        ws.column_dimensions[get_column_letter(k)].width = w


def riga_tratta(piano: dict, n: int, t: pv.TrattaDelPiano) -> list:
    """I valori della tratta, nell'ordine di INTESTAZIONE_TRATTE."""
    cam = pv.camera(piano.get("camera", "mini4pro"))
    minuti_batteria = float(piano.get("minutiBatteria", 18))
    b = piano["blocchi"][t.indice_blocco]
    p = t.percorso
    alta = bool(b.get("alta", piano.get("alta", False)))
    griglia = b.get("tipo", "griglia") == "griglia"
    primo, ultimo = p.punti[0], p.punti[-1]
    return [
        n, b.get("nome", ""), TIPI.get(b.get("tipo", "percorso"), b.get("tipo")), f"{t.numero} di {t.totale}",
        round(p.quota, 1), round(p.inclinazione, 1), round(p.velocita, 2), round(p.velocita_effettiva, 2),
        b.get("avanti"), b.get("lato") if griglia else None, b.get("orientamento") if griglia else None,
        _megapixel(cam, alta), "a intervallo" if p.modo == "intervallo" else "uno per punto",
        p.intervallo, round(p.passo_effettivo, 1), len(p.punti), p.scatti(), round(p.lunghezza / 1000, 2),
        round(p.minuti(), 1), round(p.minuti() / max(minuti_batteria, 1), 2),
        round(cam.gsd_cm(p.quota, alta), 2), f"{cam.impronta(p.quota):.0f} × {cam.impronta_corta(p.quota):.0f}",
        f"{p.poi[0]:.6f}, {p.poi[1]:.6f}" if p.poi else None,
        round(t.decollo[0], 6) if t.decollo else None, round(t.decollo[1], 6) if t.decollo else None,
        round(primo[0], 6), round(primo[1], 6), round(ultimo[0], 6), round(ultimo[1], 6), f"{t.nome_file}.kmz",
        *missione_dji(piano, t),
    ]


def _nome_foglio(n: int, blocco: dict) -> str:
    nome = re.sub(r"[\[\]:*?/\\]", " ", f"T{n} {blocco.get('nome', '')}").strip()
    return nome[:31]


def excel(piano: dict, adesso: Optional[datetime.datetime] = None, immagini: bool = True) -> bytes:
    """Il file Excel: «Tratte», «Blocchi», «Piano», «Waypoint» e, con `immagini`, un foglio per
    tratta con i suoi valori e la mappa della sola rotta che la riguarda."""
    cam = pv.camera(piano.get("camera", "mini4pro"))
    alta_piano = bool(piano.get("alta", False))
    minuti_batteria = float(piano.get("minutiBatteria", 18))
    nome = piano.get("nome", "piano")
    conti = pv.calcola(piano)
    tratte = pv.tratte_del_piano(piano)
    blocchi = piano.get("blocchi", [])
    quando = (adesso or datetime.datetime.now()).strftime("%d/%m/%Y %H:%M")

    wb = Workbook()

    # ---- una riga per tratta
    ws = wb.active
    ws.title = "Tratte"
    ws.cell(row=1, column=1, value=f"Photo3D · {nome} · tratte del piano ({quando})").font = Font(bold=True, size=13)
    _intestazione(ws, 3, INTESTAZIONE_TRATTE)
    for n, t in enumerate(tratte, 1):
        ws.append(riga_tratta(piano, n, t))
    ultima = 3 + len(tratte)
    tot = conti["totale"]
    ws.cell(row=ultima + 1, column=2, value="Totale").font = Font(bold=True)
    for col, valore in ((16, sum(len(t.percorso.punti) for t in tratte)), (17, tot["scatti"]), (18, tot["km"]),
                        (19, tot["minuti"]), (20, tot["batterie"])):
        ws.cell(row=ultima + 1, column=col, value=valore).font = Font(bold=True)
    ws.freeze_panes = "C4"
    _larghezze(ws, [5, 22, 10, 9, 9, 9, 11, 11, 10, 10, 11, 10, 13, 10, 11, 9, 8, 10, 10, 9, 9, 14, 22, 12, 12, 12, 12, 12, 12, 36, 20, 38])
    for riga in ws.iter_rows(min_row=4, max_row=ultima):
        for c in riga:
            c.alignment = Alignment(vertical="top")

    # ---- i blocchi
    wb2 = wb.create_sheet("Blocchi")
    _intestazione(wb2, 1, ["N.", "Blocco", "Tipo", "Acceso", "Quota (m)", "Camera (°)", "Velocità effettiva (m/s)",
                           "Sovrapp. avanti (%)", "Sovrapp. laterale (%)", "Direzione strisciate (°)", "Risoluzione (MP)",
                           "Scatto", "Intervallo (s)", "Passo (m)", "Svolte", "Waypoint", "Scatti", "Lunghezza (km)",
                           "Minuti", "Batterie", "Tratte", "GSD (cm/px)", "Avvisi"])
    for i, (b, r) in enumerate(zip(blocchi, conti["blocchi"]), 1):
        griglia = b.get("tipo", "griglia") == "griglia"
        alta = bool(b.get("alta", alta_piano))
        p, _ = pv.percorso_da_blocco(b, piano)
        wb2.append([
            i, b.get("nome", ""), TIPI.get(b.get("tipo", "percorso"), b.get("tipo")), "sì" if r["attivo"] else "no",
            r["quota"], r["inclinazione"], r["velocitaEffettiva"], b.get("avanti"), b.get("lato") if griglia else None,
            b.get("orientamento") if griglia else None, _megapixel(cam, alta),
            "a intervallo" if r["modo"] == "intervallo" else "uno per punto", r["intervallo"], r["passo"], p.svolte,
            r["waypoint"], r["scatti"], round(r["lunghezzaM"] / 1000, 2), r["minuti"], r["batterie"], len(r["tratte"]),
            r["gsdCm"], "; ".join(r.get("avvisi") or []),
        ])
    wb2.freeze_panes = "C2"
    _larghezze(wb2, [5, 22, 10, 8, 9, 9, 11, 10, 10, 11, 10, 13, 10, 9, 8, 9, 8, 10, 8, 9, 8, 9, 40])

    # ---- il piano
    wb3 = wb.create_sheet("Piano")
    righe = [
        ("Nome", nome), ("Esportato il", quando), ("Drone / camera", cam.nome),
        ("Sensore (mm)", f"{cam.larghezza_mm} × {cam.altezza_mm}, focale {cam.focale_mm}"),
        ("Risoluzione di default", f"{_megapixel(cam, alta_piano)} MP"), ("Minuti per batteria", minuti_batteria),
        ("Blocchi accesi", tot["blocchi"]), ("Tratte", tot["tratte"]), ("Scatti", tot["scatti"]),
        ("Minuti di volo", tot["minuti"]), ("Batterie", tot["batterie"]), ("Chilometri", tot["km"]),
        ("Decollo generale", ", ".join(f"{x:.6f}" for x in pv.decollo_del_piano(piano)) if pv.decollo_del_piano(piano) else "—"),
        ("Decolli per tratta", len(piano.get("decolli") or {})),
    ]
    _intestazione(wb3, 1, ["Voce", "Valore"])
    for voce, valore in righe:
        wb3.append([voce, valore])
    _larghezze(wb3, [26, 60])

    # ---- i waypoint
    wb4 = wb.create_sheet("Waypoint")
    _intestazione(wb4, 1, ["Tratta", "Blocco", "Indice", "Latitudine", "Longitudine", "Quota (m)"])
    for n, t in enumerate(tratte, 1):
        b = blocchi[t.indice_blocco]
        for k, (lat, lon) in enumerate(t.percorso.punti):
            wb4.append([n, b.get("nome", ""), k, round(lat, 7), round(lon, 7), round(t.percorso.quota, 1)])
    wb4.freeze_panes = "A2"
    _larghezze(wb4, [8, 22, 8, 13, 13, 10])

    # ---- un foglio per tratta: i suoi valori e la mappa con la sola rotta che la riguarda
    if immagini:
        for n, t in enumerate(tratte, 1):
            b = blocchi[t.indice_blocco]
            wsx = wb.create_sheet(_nome_foglio(n, b))
            riga1, riga2 = mappa_tratta.didascalia(piano, t)
            wsx.cell(row=1, column=1, value=riga1).font = Font(bold=True, size=13)
            wsx.cell(row=2, column=1, value=riga2).font = Font(italic=True, color="555555")
            _intestazione(wsx, 4, ["Voce", "Valore"])
            for voce, valore in zip(INTESTAZIONE_TRATTE, riga_tratta(piano, n, t)):
                wsx.append([voce, valore])
            _larghezze(wsx, [26, 22, 2])
            immagine = ImmagineExcel(io.BytesIO(mappa_tratta.immagine_tratta(piano, n - 1)))
            immagine.width, immagine.height = 840, 600
            wsx.add_image(immagine, "D4")

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


# ---------------------------------------------------------------------------- la scheda in HTML

STILE_HTML = """
body { font: 15px/1.45 -apple-system, "Segoe UI", Helvetica, Arial, sans-serif; color: #1c1c1c; margin: 0; background: #f4f5f7; }
main { max-width: 1160px; margin: 0 auto; padding: 24px 20px 60px; }
h1 { font-size: 26px; margin: 0 0 4px; } h2 { font-size: 20px; margin: 36px 0 10px; } h3 { font-size: 17px; margin: 0 0 6px; }
.sotto { color: #555; margin: 0 0 18px; }
.riassunto { display: flex; flex-wrap: wrap; gap: 10px; margin: 14px 0 6px; }
.riassunto div { background: #fff; border: 1px solid #dde1e6; border-radius: 8px; padding: 10px 16px; min-width: 110px; }
.riassunto b { display: block; font-size: 22px; } .riassunto span { color: #666; font-size: 13px; }
.scorri { overflow-x: auto; background: #fff; border: 1px solid #dde1e6; border-radius: 8px; }
table { border-collapse: collapse; font-size: 13px; white-space: nowrap; }
th, td { padding: 6px 9px; border-bottom: 1px solid #e6e8eb; text-align: left; vertical-align: top; }
th { background: #ddebf7; position: sticky; top: 0; } tr.totale td { font-weight: 600; background: #f7f9fb; }
.tratta { background: #fff; border: 1px solid #dde1e6; border-radius: 10px; padding: 16px 18px; margin: 18px 0; }
.tratta .numeri { color: #444; font-size: 14px; margin: 0 0 12px; }
.tratta img { width: 100%; height: auto; border-radius: 6px; display: block; }
.tratta table { margin-top: 14px; white-space: normal; width: 100%; } .tratta td:first-child { color: #555; width: 34%; }
.piede { color: #777; font-size: 12px; margin-top: 30px; }
@media print { body { background: #fff; } .tratta { page-break-before: always; border: 0; padding: 0; } .scorri { border: 0; } th { position: static; } }
"""


def html(piano: dict, adesso: Optional[datetime.datetime] = None, immagini: bool = True) -> str:
    """La scheda in una sola pagina HTML, con le mappe delle tratte dentro (base64): si apre
    ovunque, si stampa, si manda a chi vola."""
    e = html_.escape
    cam = pv.camera(piano.get("camera", "mini4pro"))
    alta_piano = bool(piano.get("alta", False))
    nome = piano.get("nome", "piano")
    conti = pv.calcola(piano)
    tot = conti["totale"]
    tratte = pv.tratte_del_piano(piano)
    blocchi = piano.get("blocchi", [])
    quando = (adesso or datetime.datetime.now()).strftime("%d/%m/%Y %H:%M")

    def cella(v) -> str:
        if v is None:
            return "—"
        if isinstance(v, float):
            return f"{v:g}"
        return e(str(v))

    parti = [f"<!doctype html><html lang=\"it\"><head><meta charset=\"utf-8\">"
             f"<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
             f"<title>{e(nome)} · scheda delle tratte</title><style>{STILE_HTML}</style></head><body><main>",
             f"<h1>{e(nome)}</h1><p class=\"sotto\">Scheda delle tratte · Photo3D · {quando} · {e(cam.nome)}"
             f" · {_megapixel(cam, alta_piano)} MP · {float(piano.get('minutiBatteria', 18)):g} minuti per batteria</p>",
             "<div class=\"riassunto\">"
             + "".join(f"<div><b>{cella(v)}</b><span>{k}</span></div>" for k, v in (
                 ("blocchi accesi", tot["blocchi"]), ("tratte", tot["tratte"]), ("scatti", tot["scatti"]),
                 ("minuti di volo", tot["minuti"]), ("batterie", tot["batterie"]), ("chilometri", tot["km"])))
             + "</div>"]

    # ---- la tabella delle tratte
    parti.append("<h2>Le tratte</h2><div class=\"scorri\"><table><thead><tr>"
                 + "".join(f"<th>{e(h)}</th>" for h in INTESTAZIONE_TRATTE) + "</tr></thead><tbody>")
    for n, t in enumerate(tratte, 1):
        parti.append("<tr>" + "".join(f"<td>{cella(v)}</td>" for v in riga_tratta(piano, n, t)) + "</tr>")
    totali = {15: sum(len(t.percorso.punti) for t in tratte), 16: tot["scatti"], 17: tot["km"], 18: tot["minuti"], 19: tot["batterie"]}
    parti.append("<tr class=\"totale\">" + "".join(
        f"<td>{'Totale' if k == 1 else cella(totali.get(k, ''))}</td>" for k in range(len(INTESTAZIONE_TRATTE))) + "</tr>")
    parti.append("</tbody></table></div>")

    # ---- i blocchi
    parti.append("<h2>I blocchi</h2><div class=\"scorri\"><table><thead><tr>" + "".join(
        f"<th>{h}</th>" for h in ("N.", "Blocco", "Tipo", "Acceso", "Quota (m)", "Camera (°)", "Velocità effettiva (m/s)",
                                  "Sovrapp. avanti (%)", "Sovrapp. laterale (%)", "Direzione strisciate (°)",
                                  "Risoluzione (MP)", "Scatto", "Intervallo (s)", "Passo (m)", "Waypoint", "Scatti",
                                  "Lunghezza (km)", "Minuti", "Batterie", "Tratte", "GSD (cm/px)", "Avvisi")) + "</tr></thead><tbody>")
    for i, (b, r) in enumerate(zip(blocchi, conti["blocchi"]), 1):
        griglia = b.get("tipo", "griglia") == "griglia"
        alta = bool(b.get("alta", alta_piano))
        valori = [i, b.get("nome", ""), TIPI.get(b.get("tipo", "percorso"), b.get("tipo")), "sì" if r["attivo"] else "no",
                  r["quota"], r["inclinazione"], r["velocitaEffettiva"], b.get("avanti"), b.get("lato") if griglia else None,
                  b.get("orientamento") if griglia else None, _megapixel(cam, alta),
                  "a intervallo" if r["modo"] == "intervallo" else "uno per punto", r["intervallo"], r["passo"],
                  r["waypoint"], r["scatti"], round(r["lunghezzaM"] / 1000, 2), r["minuti"], r["batterie"], len(r["tratte"]),
                  r["gsdCm"], "; ".join(r.get("avvisi") or [])]
        parti.append("<tr>" + "".join(f"<td>{cella(v)}</td>" for v in valori) + "</tr>")
    parti.append("</tbody></table></div>")

    # ---- una sezione per tratta, con la sua mappa
    parti.append("<h2>Tratta per tratta</h2>")
    for n, t in enumerate(tratte, 1):
        riga1, riga2 = mappa_tratta.didascalia(piano, t)
        parti.append(f"<section class=\"tratta\" id=\"tratta-{n}\"><h3>{n}. {e(riga1)}</h3><p class=\"numeri\">{e(riga2)}</p>")
        if immagini:
            dati = base64.b64encode(mappa_tratta.immagine_tratta(piano, n - 1)).decode("ascii")
            parti.append(f"<img src=\"data:image/jpeg;base64,{dati}\" alt=\"{e(riga1)}\">")
        parti.append("<table><tbody>" + "".join(
            f"<tr><td>{e(voce)}</td><td>{cella(valore)}</td></tr>"
            for voce, valore in zip(INTESTAZIONE_TRATTE, riga_tratta(piano, n, t))) + "</tbody></table></section>")

    parti.append(f"<p class=\"piede\">Mappe: {e(mappa_tratta.ATTRIBUZIONE)}. Quote relative al punto di decollo di ogni tratta. "
                 "Generato da Photo3D.</p></main></body></html>")
    return "".join(parti)
