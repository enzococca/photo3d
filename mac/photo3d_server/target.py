"""I target a terra: dal file del GNSS ai punti speciali del volo, e ai GCP dell'elaborazione.

Un GCP è un punto di cui si conoscono le coordinate, misurate sul campo. Quindi dove stanno i
target si sa già prima di volare: il drone non li deve cercare, ci deve andare. Da qui:

1. il file dei target (nome, coordinate, quota) entra nel piano;
2. su ogni target nasce un punto speciale: discesa a scaletta e foto a picco;
3. elaborando, Metashape riconosce i target codificati nelle foto e li abbina a queste coordinate
   per numero: i GCP si fanno da soli, senza cliccare foto per foto.

Niente dipendenze: il CSV si legge a mano, e da UTM a gradi ci si va con le formule di sempre.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Optional

from . import dem_locale
from . import piano_volo as pv

FILE_DELLA_SESSIONE = "target_list.json"
METRI_DAL_SUOLO = 10.0          # da dieci metri un target A4 si legge; più è grande, meglio è
MARGINE_DEL_SITO_M = 80.0

_A = 6378137.0
_F = 1 / 298.257223563
_K0 = 0.9996


class ErroreTarget(ValueError):
    pass


def latlon_da_utm(est: float, nord: float, zona: int, emisfero_nord: bool = True) -> tuple[float, float]:
    """Da metri UTM (WGS84) a gradi: l'inverso di `dem_locale.utm_da_latlon`."""
    e2 = _F * (2 - _F)
    ep2 = e2 / (1 - e2)
    x = est - 500000.0
    y = nord if emisfero_nord else nord - 10000000.0
    m = y / _K0
    mu = m / (_A * (1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256))
    e1 = (1 - math.sqrt(1 - e2)) / (1 + math.sqrt(1 - e2))
    fi1 = (mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * math.sin(2 * mu)
           + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * math.sin(4 * mu)
           + (151 * e1 ** 3 / 96) * math.sin(6 * mu) + (1097 * e1 ** 4 / 512) * math.sin(8 * mu))
    n1 = _A / math.sqrt(1 - e2 * math.sin(fi1) ** 2)
    t1 = math.tan(fi1) ** 2
    c1 = ep2 * math.cos(fi1) ** 2
    r1 = _A * (1 - e2) / (1 - e2 * math.sin(fi1) ** 2) ** 1.5
    d = x / (n1 * _K0)
    fi = fi1 - (n1 * math.tan(fi1) / r1) * (
        d ** 2 / 2 - (5 + 3 * t1 + 10 * c1 - 4 * c1 ** 2 - 9 * ep2) * d ** 4 / 24
        + (61 + 90 * t1 + 298 * c1 + 45 * t1 ** 2 - 252 * ep2 - 3 * c1 ** 2) * d ** 6 / 720)
    lam = (d - (1 + 2 * t1 + c1) * d ** 3 / 6
           + (5 - 2 * c1 + 28 * t1 - 3 * c1 ** 2 + 8 * ep2 + 24 * t1 ** 2) * d ** 5 / 120) / math.cos(fi1)
    return math.degrees(fi), (zona - 1) * 6 - 180 + 3 + math.degrees(lam)


def codice_del_nome(nome: str) -> Optional[int]:
    """Il numero del target codificato, dal nome del punto: «T12», «target 3», «GCP_07», «5»."""
    numeri = re.findall(r"\d+", nome or "")
    return int(numeri[-1]) if numeri else None


_NOMI = {
    "nome": ("nome", "name", "id", "punto", "point", "label", "etichetta", "target", "gcp", "pt"),
    "codice": ("codice", "code", "numero", "number", "n"),
    "lat": ("lat", "latitude", "latitudine"),
    "lon": ("lon", "lng", "long", "longitude", "longitudine"),
    "est": ("est", "east", "easting", "e", "x"),
    "nord": ("nord", "north", "northing", "y"),
    "quota": ("quota", "alt", "altitude", "altitudine", "z", "h", "elev", "elevation", "height", "ele"),
}


def _numero(testo: str, virgola_decimale: bool) -> Optional[float]:
    t = testo.strip().replace(" ", "")
    if virgola_decimale:
        t = t.replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def _righe(testo: str) -> tuple[list[list[str]], bool]:
    """Le righe del file spezzate in campi, e se la virgola è il segno dei decimali."""
    righe = [r.strip() for r in testo.replace("\r", "\n").split("\n") if r.strip() and not r.lstrip().startswith("#")]
    if not righe:
        raise ErroreTarget("il file è vuoto")
    prova = righe[min(1, len(righe) - 1)]
    if ";" in prova:
        return [r.split(";") for r in righe], True
    if "\t" in prova:
        return [r.split("\t") for r in righe], True
    if "," in prova:
        return [r.split(",") for r in righe], False
    return [r.split() for r in righe], False


def leggi_csv(testo: str, vicino_a: Optional[pv.Punto] = None, epsg: Optional[int] = None,
              ordine: Optional[str] = None) -> dict:
    """Il file dei target, in gradi o in metri UTM, con o senza intestazione.

    Senza intestazione l'ordine delle colonne si capisce dai numeri: in UTM il nord ha sette cifre e
    l'est sei; in gradi — dove a Tell Tuqan 35,8 e 36,9 potrebbero essere l'uno o l'altro — si
    sceglie l'ordine che porta i punti più vicino al sito (`vicino_a`), oppure lo dice `ordine`.
    """
    righe, virgola = _righe(testo)
    intestazione = None
    if all(_numero(c, virgola) is None for c in righe[0][1:]) and len(righe) > 1:
        intestazione = [re.sub(r"[^a-z]", "", c.strip().lower()) for c in righe[0]]
        righe = righe[1:]
    colonne: dict[str, int] = {}
    if intestazione:
        for chiave, nomi in _NOMI.items():
            for i, c in enumerate(intestazione):
                if c in nomi and chiave not in colonne and i not in colonne.values():
                    colonne[chiave] = i
    avvisi: list[str] = []
    grezzi = []
    for k, r in enumerate(righe):
        campi = [c.strip() for c in r]
        if intestazione and ("lat" in colonne and "lon" in colonne or "est" in colonne and "nord" in colonne):
            def col(chiave):
                i = colonne.get(chiave)
                return campi[i] if i is not None and i < len(campi) else ""
            nome = col("nome") or str(k + 1)
            if "lat" in colonne:
                a, b, tipo = _numero(col("lon"), virgola), _numero(col("lat"), virgola), "gradi"
            else:
                a, b, tipo = _numero(col("est"), virgola), _numero(col("nord"), virgola), "metri"
            quota = _numero(col("quota"), virgola) if "quota" in colonne else None
            codice = _numero(col("codice"), virgola) if "codice" in colonne else None
            grezzi.append((nome, a, b, quota, tipo, int(codice) if codice is not None else None))
            continue
        numeri = [(i, _numero(c, virgola)) for i, c in enumerate(campi)]
        if numeri and numeri[0][1] is None:
            nome, valori = campi[0], [v for _, v in numeri[1:] if v is not None]
        else:
            nome, valori = str(k + 1), [v for _, v in numeri if v is not None]
            if len(valori) >= 4:                       # «12, est, nord, quota»: il primo numero è il nome
                nome, valori = campi[0], valori[1:]
        if len(valori) < 2:
            continue
        grezzi.append((nome, valori[0], valori[1], valori[2] if len(valori) > 2 else None, None, None))
    grezzi = [g for g in grezzi if g[1] is not None and g[2] is not None]
    if not grezzi:
        raise ErroreTarget("nel file non ho trovato coordinate")

    in_gradi = all(abs(g[1]) <= 180 and abs(g[2]) <= 180 for g in grezzi)
    senza_nomi = any(g[4] is None for g in grezzi)
    scambia = False
    if senza_nomi:
        if in_gradi:
            # (a, b) è (lon, lat) o (lat, lon)? si parte da «lat, lon», che è come si scrive di solito
            if ordine in ("latlon", "lonlat"):
                scambia = ordine == "latlon"
            elif any(abs(g[1]) > 90 for g in grezzi):
                scambia = False                        # il primo è oltre 90: non può essere una latitudine
            elif any(abs(g[2]) > 90 for g in grezzi):
                scambia = True
            elif vicino_a:
                def lontananza(come_lonlat: bool) -> float:
                    return sum(pv.distanza(vicino_a, (g[2], g[1]) if come_lonlat else (g[1], g[2])) for g in grezzi)
                scambia = lontananza(False) < lontananza(True)
            else:
                scambia = True
                avvisi.append("ordine_incerto")
        else:
            # in UTM il nord è il più grande dei due (sopra i 9° di latitudine ha sette cifre)
            scambia = sum(1 for g in grezzi if g[1] > g[2]) > len(grezzi) / 2
    if in_gradi:
        crs, zona, a_nord = "EPSG:4326", None, True
    else:
        if epsg is None:
            if vicino_a is None:
                raise ErroreTarget("coordinate in metri: serve il sistema (EPSG) o un sito a cui riferirle")
            epsg = (32600 if vicino_a[0] >= 0 else 32700) + dem_locale.zona_utm(vicino_a[1])
            avvisi.append("zona_dedotta")
        if not (32601 <= epsg <= 32660 or 32701 <= epsg <= 32760):
            raise ErroreTarget(f"EPSG:{epsg} non è un UTM WGS84: per ora leggo solo quelli (326xx, 327xx) e i gradi")
        crs, zona, a_nord = f"EPSG:{epsg}", epsg % 100, epsg < 32700

    targets, visti = [], set()
    for nome, a, b, quota, _tipo, codice in grezzi:
        if scambia:
            a, b = b, a
        est, nord = a, b                                # in gradi: est = lon, nord = lat
        lat, lon = (nord, est) if in_gradi else latlon_da_utm(est, nord, zona, a_nord)
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ErroreTarget(f"il punto «{nome}» esce fuori dal mondo: controlla l'ordine delle colonne")
        codice = codice if codice is not None else codice_del_nome(nome)
        if codice is not None and codice in visti:
            avvisi.append("codice_doppio")
        visti.add(codice)
        targets.append({"nome": nome, "codice": codice, "lat": round(lat, 8), "lon": round(lon, 8),
                        "est": est, "nord": nord, "quota": quota})
    if any(t["quota"] is None for t in targets):
        avvisi.append("senza_quota")                    # vanno bene per volarci sopra, non come GCP
    if any(t["codice"] is None for t in targets):
        avvisi.append("senza_codice")
    if vicino_a and min(pv.distanza(vicino_a, (t["lat"], t["lon"])) for t in targets) > 5000:
        avvisi.append("lontani_dal_sito")
    return {"crs": crs, "punti": targets, "avvisi": sorted(set(avvisi))}


def punto_speciale(t: dict, metri: float = METRI_DAL_SUOLO) -> dict:
    """Il punto speciale che fotografa un target: libero, a picco, con la scaletta di foto."""
    return {"id": "target-" + re.sub(r"[^A-Za-z0-9]+", "-", str(t["nome"])).strip("-").lower(),
            "nome": str(t["nome"]), "tipo": "foto", "punto": [t["lat"], t["lon"]], "aggancio": False,
            "discesa": {"modo": "suolo", "metri": float(metri)}, "inclinazione": -90, "scaletta": True,
            "target": str(t["nome"])}


def metti_nel_piano(piano: dict, letti: dict, blocco: Optional[int] = None, metri: float = METRI_DAL_SUOLO) -> dict:
    """I target entrano nel piano, e su ognuno nasce un punto speciale nel blocco scelto (il primo
    acceso, se non lo si dice). Rimettendoli, quelli di prima se ne vanno: niente doppioni."""
    blocchi = piano.get("blocchi", [])
    for b in blocchi:
        if b.get("speciali"):
            b["speciali"] = [sp for sp in b["speciali"] if not sp.get("target")]
            if not b["speciali"]:
                del b["speciali"]
    piano["target"] = {"crs": letti["crs"], "punti": letti["punti"]}
    if blocco is None:
        blocco = next((i for i, b in enumerate(blocchi) if pv.attivo(b)), None)
    if blocco is None or not 0 <= blocco < len(blocchi):
        return piano                                     # senza blocchi i target restano nel piano, per dopo
    blocchi[blocco].setdefault("speciali", []).extend(punto_speciale(t, metri) for t in letti["punti"])
    return piano


def togli_dal_piano(piano: dict) -> dict:
    piano.pop("target", None)
    for b in piano.get("blocchi", []):
        if b.get("speciali"):
            b["speciali"] = [sp for sp in b["speciali"] if not sp.get("target")]
            if not b["speciali"]:
                del b["speciali"]
    return piano


# ------------------------------------------------------------------ dalla parte dell'elaborazione

def per_la_sessione(target: dict) -> dict:
    """Quel che serve a chi elabora: il sistema e, per ogni target con codice e quota, le coordinate
    COME SONO STATE MISURATE (non passate per i gradi e ritorno)."""
    buoni = [{"codice": int(t["codice"]), "nome": str(t["nome"]), "est": float(t["est"]), "nord": float(t["nord"]),
              "quota": float(t["quota"])}
             for t in target.get("punti", []) if t.get("codice") is not None and t.get("quota") is not None]
    return {"crs": target.get("crs", "EPSG:4326"), "targets": buoni}


def scrivi_nella_sessione(cartella: Path, target: Optional[dict]) -> int:
    f = Path(cartella) / FILE_DELLA_SESSIONE
    if not target:
        f.unlink(missing_ok=True)
        return 0
    dati = per_la_sessione(target) if "punti" in target else target
    f.write_text(json.dumps(dati, indent=1))
    return len(dati["targets"])


def _gradi(valore, riferimento) -> Optional[float]:
    try:
        g, m, s = (float(x) for x in valore)
        v = g + m / 60 + s / 3600
        return -v if str(riferimento).upper() in ("S", "W") else v
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def foto_con_posizione(cartella: Path) -> list[dict]:
    """Tutte le foto della sessione, con la posizione scritta dentro (se c'è): serve alla pagina dei
    GCP per mettere in cima le foto scattate sopra il punto che si sta cercando."""
    try:
        from PIL import Image
    except ImportError:
        return []
    fuori = []
    for f in sorted(Path(cartella).glob("*.[jJ][pP]*[gG]")):
        voce = {"nome": f.name, "byte": f.stat().st_size, "lat": None, "lon": None, "quota": None}
        try:
            with Image.open(f) as img:
                gps = img.getexif().get_ifd(0x8825)
                voce["larghezza"], voce["altezza"] = img.size
            lat, lon = _gradi(gps.get(2), gps.get(1)), _gradi(gps.get(4), gps.get(3))
            if lat is not None and lon is not None and (lat or lon):
                voce["lat"], voce["lon"] = round(lat, 7), round(lon, 7)
                if gps.get(6) is not None:
                    voce["quota"] = round(float(gps.get(6)) * (-1 if gps.get(5) in (1, b"\x01") else 1), 1)
        except Exception:  # noqa: BLE001 - una foto illeggibile resta in elenco, senza posizione
            pass
        fuori.append(voce)
    return fuori


def anteprima(foto: Path, cartella: Path, lato: int) -> Path:
    """La foto rimpicciolita e RADDRIZZATA (come la mostra un browser e come la conta il server
    quando riporta i tocchi ai pixel veri), tenuta da parte per non rifarla a ogni richiesta."""
    from PIL import Image, ImageOps
    lato = int(min(4000, max(200, lato)))
    cartella.mkdir(parents=True, exist_ok=True)
    f = cartella / f"{foto.stem}_{lato}.jpg"
    if f.is_file() and f.stat().st_mtime >= foto.stat().st_mtime:
        return f
    with Image.open(foto) as img:
        dritta = ImageOps.exif_transpose(img)
        dritta.thumbnail((lato, lato))
        dritta.convert("RGB").save(f, "JPEG", quality=85)
    return f


def posizioni_delle_foto(cartella: Path, quante: int = 40) -> list[pv.Punto]:
    """Dove sono state scattate le foto, dal GPS scritto dentro: ne basta una manciata."""
    try:
        from PIL import Image
    except ImportError:
        return []
    foto = sorted(Path(cartella).glob("*.[jJ][pP]*[gG]"))
    passo = max(1, len(foto) // quante)
    fuori = []
    for f in foto[::passo]:
        try:
            with Image.open(f) as img:
                gps = img.getexif().get_ifd(0x8825)
            lat, lon = _gradi(gps.get(2), gps.get(1)), _gradi(gps.get(4), gps.get(3))
            if lat is not None and lon is not None and (lat or lon):
                fuori.append((lat, lon))
        except Exception:  # noqa: BLE001 - una foto illeggibile non decide per tutte
            continue
    return fuori


def del_sito(piani: list[dict], foto: list[pv.Punto]) -> Optional[dict]:
    """I target del piano salvato che sta sotto queste foto: almeno tre dentro l'area volata.
    Fra più piani vince il primo della lista (chi chiama li dà dal più recente)."""
    if not foto:
        return None
    sud, nord = min(p[0] for p in foto), max(p[0] for p in foto)
    ovest, est = min(p[1] for p in foto), max(p[1] for p in foto)
    m_lat = MARGINE_DEL_SITO_M / pv.METRI_PER_GRADO
    m_lon = MARGINE_DEL_SITO_M / pv.metri_per_grado_lon((sud + nord) / 2)
    for piano in piani:
        target = piano.get("target") or {}
        dentro = [t for t in target.get("punti", [])
                  if sud - m_lat <= t["lat"] <= nord + m_lat and ovest - m_lon <= t["lon"] <= est + m_lon]
        if len(dentro) >= 3:
            return target
    return None
