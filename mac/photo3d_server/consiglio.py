"""Il consiglio di Claude sul piano di volo.

L'AI legge l'area disegnata, le quote del terreno e la camera, e propone le scelte: che obiettivo
puntare, a che risoluzione, se conviene seguire il terreno, quanto sovrapporre. I numeri però non
li inventa: le sue scelte passano da `progetta`, che calcola quota, scatti, batterie e file. Così
il piano è sempre volabile anche se l'AI sbaglia, e senza AI il progettista funziona lo stesso.

La chiamata usa solo la libreria standard (`urllib`): niente da installare, uguale su Mac, Windows
e Linux. La chiave si registra una volta e resta in `~/.photo3d/anthropic_key`, fuori dal repo.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional

from . import piano_volo as pv
from . import progetta, terreno

INDIRIZZO = "https://api.anthropic.com/v1/messages"
VERSIONE_API = "2023-06-01"
MODELLO = os.environ.get("PHOTO3D_MODELLO_AI", "claude-sonnet-5")
ATTESA = 60.0


class ErroreAI(Exception):
    """Qualcosa non è andato nel consiglio: il messaggio è già in italiano, da mostrare così com'è."""


def cartella_chiave() -> Path:
    """`~/.photo3d`: la stessa cartella del keystore, fuori dal repo, su tutti e tre i sistemi."""
    return Path(os.environ.get("PHOTO3D_CASA", str(Path.home()))) / ".photo3d"


def file_chiave() -> Path:
    return cartella_chiave() / "anthropic_key"


def chiave() -> Optional[str]:
    """La chiave: prima quella dell'ambiente (utile sui server), poi quella registrata."""
    k = (os.environ.get("ANTHROPIC_API_KEY") or "").strip()
    if k:
        return k
    f = file_chiave()
    try:
        k = f.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return k or None


def salva_chiave(k: str) -> dict:
    """Registra la chiave una volta sola, leggibile solo dall'utente."""
    k = (k or "").strip()
    if not k.startswith("sk-ant-") or len(k) < 20:
        raise ErroreAI("La chiave non sembra una chiave Anthropic: deve cominciare con «sk-ant-».")
    f = file_chiave()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(k + "\n", encoding="utf-8")
    try:                      # su Windows non vuol dire niente, ma non fa danno
        os.chmod(f, 0o600)
    except OSError:
        pass
    return stato()


def dimentica_chiave() -> dict:
    file_chiave().unlink(missing_ok=True)
    return stato()


def stato() -> dict:
    """Se l'AI è pronta, e da dove viene la chiave: la chiave in sé non esce mai di qui."""
    k = chiave()
    dall_ambiente = bool((os.environ.get("ANTHROPIC_API_KEY") or "").strip())
    return {"pronta": bool(k), "origine": ("ambiente" if dall_ambiente else "registrata") if k else None,
            "coda": k[-4:] if k else None, "file": str(file_chiave()), "modello": MODELLO}


def _chiedi_a_claude(sistema: str, domanda: str, max_token: int = 1600) -> str:
    """Una domanda all'API, con un solo tentativo in più se la rete o il servizio fa i capricci."""
    k = chiave()
    if not k:
        raise ErroreAI("Manca la chiave Anthropic: registrala una volta nel riquadro dell'AI.")
    corpo = json.dumps({"model": MODELLO, "max_tokens": max_token,
                        "system": sistema, "messages": [{"role": "user", "content": domanda}]}).encode()
    richiesta = urllib.request.Request(INDIRIZZO, data=corpo, headers={
        "content-type": "application/json", "x-api-key": k, "anthropic-version": VERSIONE_API})
    ultimo: Optional[Exception] = None
    for tentativo in range(2):
        try:
            with urllib.request.urlopen(richiesta, timeout=ATTESA) as r:
                dati = json.loads(r.read().decode("utf-8"))
            return "".join(p.get("text", "") for p in dati.get("content", []) if p.get("type") == "text")
        except urllib.error.HTTPError as e:
            testo = e.read().decode("utf-8", "replace")[:300]
            if e.code in (401, 403):
                raise ErroreAI("Chiave rifiutata da Anthropic: controlla di averla copiata intera.") from e
            if e.code == 400:
                raise ErroreAI(f"Richiesta non accettata: {testo}") from e
            if e.code not in (429, 500, 502, 503, 529):
                raise ErroreAI(f"Errore dal servizio ({e.code}): {testo}") from e
            ultimo = e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            ultimo = e
        if tentativo == 0:
            time.sleep(2.0)
    raise ErroreAI(f"Il servizio non risponde ({ultimo}): riprova, oppure fai senza AI — "
                   f"il progettista calcola il volo da solo.")


SISTEMA = """Sei il copilota di Photo3D, un programma per pianificare voli fotogrammetrici con droni
leggeri (DJI Mini 4 Pro e simili) su siti archeologici. Conosci fotogrammetria, GSD, sovrapposizioni
e limiti di volo europei (120 m dal suolo).

Ti do l'area disegnata dall'utente, le quote del terreno e la camera. Tu scegli, e rispondi SOLO con
un oggetto JSON, senza testo attorno e senza blocchi di codice, con queste chiavi:
- "obiettivo": uno fra "orto", "dem", "modello3d", "ispezione", "ricognizione", "gsd"
- "valore": numero, nell'unità di quell'obiettivo (cm/px per orto/ispezione/ricognizione/gsd, cm per dem/modello3d)
- "alta": true se conviene la foto da 48 MP (più dettaglio, scatti più lenti), false per i 12 MP
- "seguiTerreno": true se il dislivello dell'area lo rende utile (di regola oltre 15-20 m)
- "avanti" e "lato": sovrapposizioni in percento (interi, 60-90)
- "velocita": m/s, fra 2 e 8
- "spiegazione": due o tre frasi in italiano, semplici, che dicono perché queste scelte
- "avvertenze": lista di frasi brevi in italiano su rischi o limiti (può essere vuota)

Regole: non superare 120 m di quota; se la richiesta dell'utente è impossibile a quella quota, scegli
il meglio possibile e dillo nelle avvertenze. Su terreno mosso preferisci seguire il terreno. Per i
modelli 3D servono passate oblique (le aggiunge il programma). Scrivi sempre in italiano."""


def _json_dalla_risposta(testo: str) -> dict:
    """Il JSON della risposta, anche se è arrivato dentro un blocco di codice o con due righe attorno."""
    t = testo.strip()
    t = re.sub(r"^```(?:json)?|```$", "", t, flags=re.MULTILINE).strip()
    inizio, fine = t.find("{"), t.rfind("}")
    if inizio < 0 or fine <= inizio:
        raise ErroreAI("L'AI non ha risposto con un piano leggibile.")
    try:
        return json.loads(t[inizio:fine + 1])
    except json.JSONDecodeError as e:
        raise ErroreAI(f"L'AI non ha risposto con un piano leggibile: {e}") from e


def _tra(x, minimo: float, massimo: float, se_manca: float) -> float:
    try:
        return min(massimo, max(minimo, float(x)))
    except (TypeError, ValueError):
        return se_manca


def _megapixel(cam: pv.Camera, alta: bool) -> float:
    """I megapixel dello scatto: dai pixel del lato lungo e dalla forma del sensore."""
    larghi = cam.pixel_per(alta)
    return larghi * larghi * (cam.altezza_mm / cam.larghezza_mm) / 1e6


def descrizione_area(area: list[pv.Punto], cam: pv.Camera, stat: Optional[dict]) -> str:
    """Quel che l'AI ha bisogno di sapere per scegliere: area, terreno, camera e quote possibili."""
    centro = progetta._centro(area)
    lato = max(pv.distanza(a, b) for a, b in zip(area, area[1:] + area[:1]))
    righe = [f"Area disegnata: {len(area)} vertici, centro {centro[0]:.5f}, {centro[1]:.5f}, "
             f"lato più lungo {lato:.0f} m."]
    if stat:
        righe.append(f"Terreno (quote SRTM): da {stat['minima']:.0f} a {stat['massima']:.0f} m sul mare, "
                     f"dislivello {stat['dislivello']:.0f} m, pendenza media {stat['pendenzaGradi']:.0f}°, "
                     f"superficie {stat['ettari']:.1f} ettari, riquadro {stat['riquadroM'][0]:.0f}x"
                     f"{stat['riquadroM'][1]:.0f} m.")
    else:
        righe.append("Quote del terreno non disponibili (manca la rete): valuta senza.")
    alta_disponibile = cam.pixel_alta is not None
    righe.append(f"Camera: {cam.nome}, {_megapixel(cam, False):.0f} MP normale" +
                 (f" e {_megapixel(cam, True):.0f} MP in alta risoluzione (scatti più lenti: "
                  f"uno ogni {cam.intervallo_minimo(True):.0f} s)" if alta_disponibile else
                  " (nessuna alta risoluzione: usa alta=false)") +
                 f", focale {cam.focale_mm:.1f} mm su sensore largo {cam.larghezza_mm:.1f} mm.")
    righe.append(f"GSD della camera: a 50 m {cam.gsd_cm(50, True):.2f} cm/px in alta risoluzione e "
                 f"{cam.gsd_cm(50, False):.2f} cm/px normale; a 120 m {cam.gsd_cm(120, True):.2f} e "
                 f"{cam.gsd_cm(120, False):.2f} cm/px.")
    return "\n".join(righe)


def consiglia(area: list[pv.Punto], richiesta: str, camera: str = "mini4pro",
              minuti_batteria: float = 18.0, nome: str = "Piano consigliato",
              decollo: Optional[pv.Punto] = None, modo: str = "per_punto",
              con_terreno: bool = True) -> dict:
    """Il piano che Claude consiglia per quello che l'utente vuole ottenere, già calcolato."""
    if len(area) < 3:
        raise ErroreAI("Disegna prima l'area: servono almeno tre vertici.")
    cam = pv.camera(camera)
    stat = None
    if con_terreno:
        try:
            stat = terreno.statistiche(area)
        except (terreno.ErroreTerreno, OSError):
            stat = None
    domanda = (f"{descrizione_area(area, cam, stat)}\n\n"
               f"Batteria: {minuti_batteria:.0f} minuti di volo utile.\n"
               f"Quello che l'utente vuole ottenere: «{richiesta.strip() or 'il meglio possibile su questa area'}».\n\n"
               f"Rispondi col JSON delle scelte.")
    scelte = _json_dalla_risposta(_chiedi_a_claude(SISTEMA, domanda))

    id_obiettivo = scelte.get("obiettivo") if scelte.get("obiettivo") in [o["id"] for o in progetta.OBIETTIVI] else "orto"
    o = progetta.obiettivo(id_obiettivo)
    valore = _tra(scelte.get("valore"), o["minimo"], o["massimo"], o["valore"])
    segui = bool(scelte.get("seguiTerreno")) and con_terreno
    fatto = progetta.progetta(area, id_obiettivo, valore, camera=camera, alta=bool(scelte.get("alta", True)),
                              minuti_batteria=minuti_batteria, segui_terreno=segui, modo=modo,
                              decollo=decollo, nome=nome)
    # le sovrapposizioni e la velocità dell'AI, ma dentro limiti che restano nostri
    avanti = round(_tra(scelte.get("avanti"), 60, 90, fatto["piano"]["blocchi"][0]["avanti"]))
    lato = round(_tra(scelte.get("lato"), 60, 90, fatto["piano"]["blocchi"][0]["lato"]))
    velocita = round(_tra(scelte.get("velocita"), 2, 8, 5.0), 1)
    for b in fatto["piano"]["blocchi"]:
        if b["inclinazione"] == -90:
            b["avanti"], b["lato"] = avanti, lato
        b["velocita"] = velocita
    fatto["conti"] = pv.calcola(fatto["piano"])
    tot = fatto["conti"]["totale"]
    spiegazione = str(scelte.get("spiegazione") or "").strip()
    avvertenze = [str(x).strip() for x in (scelte.get("avvertenze") or []) if str(x).strip()]
    fatto.update({
        "ai": {"modello": MODELLO, "spiegazione": spiegazione, "avvertenze": avvertenze, "scelte": scelte,
               "richiesta": richiesta},
        "terreno": stat,
        "motivi": ([spiegazione] if spiegazione else []) + fatto["motivi"] +
                  [f"Ricalcolato coi numeri del programma: {tot['scatti']} scatti, {tot['minuti']:.0f} minuti, "
                   f"{tot['batterie']:.1f} batterie."] + avvertenze,
    })
    return fatto
