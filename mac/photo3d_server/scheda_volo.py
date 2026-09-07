"""La scheda del piano di volo in Excel: una riga per tratta con tutte le grandezze (quota,
camera, velocità, sovrapposizioni, direzione, scatto, waypoint, scatti, minuti, batterie, GSD,
decollo), i totali per blocco e per piano, e tutti i waypoint. Gli stessi numeri della pagina
del pianificatore, da leggere e stampare senza il server."""
from __future__ import annotations

import datetime
import io
from typing import Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import piano_volo as pv

TIPI = {"griglia": "griglia", "anello": "anello", "percorso": "percorso"}
INTESTAZIONE_TRATTE = [
    "N.", "Blocco", "Tipo", "Tratta", "Quota (m)", "Camera (°)", "Velocità richiesta (m/s)", "Velocità effettiva (m/s)",
    "Sovrapp. avanti (%)", "Sovrapp. laterale (%)", "Direzione strisciate (°)", "Risoluzione (MP)", "Scatto",
    "Intervallo (s)", "Passo fra gli scatti (m)", "Waypoint", "Scatti", "Lunghezza (km)", "Minuti di volo", "Batterie",
    "GSD (cm/px)", "Impronta a terra (m)", "Punto di mira", "Decollo (lat)", "Decollo (lon)",
    "Primo punto (lat)", "Primo punto (lon)", "Ultimo punto (lat)", "Ultimo punto (lon)", "File",
]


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


def excel(piano: dict, adesso: Optional[datetime.datetime] = None) -> bytes:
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
        b = blocchi[t.indice_blocco]
        p = t.percorso
        alta = bool(b.get("alta", alta_piano))
        griglia = b.get("tipo", "griglia") == "griglia"
        primo, ultimo = p.punti[0], p.punti[-1]
        ws.append([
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
        ])
    ultima = 3 + len(tratte)
    tot = conti["totale"]
    ws.cell(row=ultima + 1, column=2, value="Totale").font = Font(bold=True)
    for col, valore in ((16, sum(len(t.percorso.punti) for t in tratte)), (17, tot["scatti"]), (18, tot["km"]),
                        (19, tot["minuti"]), (20, tot["batterie"])):
        ws.cell(row=ultima + 1, column=col, value=valore).font = Font(bold=True)
    ws.freeze_panes = "C4"
    _larghezze(ws, [5, 22, 10, 9, 9, 9, 11, 11, 10, 10, 11, 10, 13, 10, 11, 9, 8, 10, 10, 9, 9, 14, 22, 12, 12, 12, 12, 12, 12, 36])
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

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
