"""Una mappa per tratta: la foto satellitare sotto, la rotta di quella sola tratta sopra, col
decollo, primo e ultimo punto, gli scatti, e la riga dei numeri. Le tegole vengono dallo stesso
servizio della pagina del pianificatore (Esri World Imagery); senza rete la mappa esce grigia,
con la rotta comunque disegnata."""
from __future__ import annotations

import io
import math
import urllib.request
import zipfile
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Optional

from PIL import Image, ImageDraw, ImageFont

from . import piano_volo as pv

TEGOLE = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
ATTRIBUZIONE = "© Esri, Maxar, Earthstar Geographics"
COLORI = ["#e53935", "#1e88e5", "#43a047", "#fb8c00", "#8e24aa", "#00acc1", "#6d4c41", "#c0ca33"]
GRIGIO = (214, 220, 226)
LARGHEZZA, ALTEZZA = 1400, 1000
_cache: "OrderedDict[tuple[int, int, int], Image.Image]" = OrderedDict()


def _tegola_dalla_rete(z: int, x: int, y: int) -> Optional[Image.Image]:
    richiesta = urllib.request.Request(TEGOLE.format(z=z, x=x, y=y), headers={"User-Agent": "Photo3D/1.0"})
    try:
        with urllib.request.urlopen(richiesta, timeout=6) as r:
            return Image.open(io.BytesIO(r.read())).convert("RGB")
    except Exception:  # noqa: BLE001 - rete assente o tegola mancante: resta grigia
        return None


scarica_tegola: Callable[[int, int, int], Optional[Image.Image]] = _tegola_dalla_rete


ZOOM_MASSIMO = 19
INGRANDIMENTO_MASSIMO = 3.0


def _tegola(z: int, x: int, y: int, risalite: int = 2) -> Image.Image:
    """La tegola, dalla cache o dalla rete; se al livello più fitto manca (le foto satellitari non
    arrivano dappertutto al 19), si ritaglia e ingrandisce il quarto giusto di quella sopra."""
    chiave = (z, x, y)
    if chiave in _cache:
        _cache.move_to_end(chiave)
        return _cache[chiave]
    img = scarica_tegola(z, x, y)
    if img is None and risalite > 0 and z > 0:
        sopra = _tegola(z - 1, x // 2, y // 2, risalite - 1)
        qx, qy = (x % 2) * 128, (y % 2) * 128
        img = sopra.crop((qx, qy, qx + 128, qy + 128)).resize((256, 256), Image.BILINEAR)
    if img is None:
        img = Image.new("RGB", (256, 256), GRIGIO)
    _cache[chiave] = img
    while len(_cache) > 800:
        _cache.popitem(last=False)
    return img


def _xy(lat: float, lon: float, z: int) -> tuple[float, float]:
    """Coordinate in pixel del mondo a questo zoom (tegole da 256)."""
    n = 2 ** z * 256
    x = (lon + 180.0) / 360.0 * n
    rad = math.radians(max(-85.0, min(85.0, lat)))
    y = (1.0 - math.log(math.tan(rad) + 1 / math.cos(rad)) / math.pi) / 2.0 * n
    return x, y


def _zoom(punti: list[pv.Punto], larghezza: int, altezza: int, margine: float = 0.84) -> tuple[int, float]:
    """Lo zoom delle tegole e il fattore con cui scalarle perché i punti riempiano il riquadro: si
    prendono le tegole un livello più fitte e si riducono, così l'inquadratura è stretta e nitida;
    per le aree piccolissime si ingrandisce il livello più fitto, fino a tre volte."""
    lats = [p[0] for p in punti]; lons = [p[1] for p in punti]
    for z in range(ZOOM_MASSIMO, 11, -1):
        x0, y0 = _xy(max(lats), min(lons), z); x1, y1 = _xy(min(lats), max(lons), z)
        w, h = max(x1 - x0, 1.0), max(y1 - y0, 1.0)
        if w <= larghezza * margine and h <= altezza * margine:
            fattore = min(larghezza * margine / w, altezza * margine / h)
            if z < ZOOM_MASSIMO and fattore > 0.5:
                # a questo livello ci sta con margine: meglio il livello sopra, ridotto
                x0, y0 = _xy(max(lats), min(lons), z + 1); x1, y1 = _xy(min(lats), max(lons), z + 1)
                w, h = max(x1 - x0, 1.0), max(y1 - y0, 1.0)
                return z + 1, min(larghezza * margine / w, altezza * margine / h, 1.0)
            return z, min(fattore, INGRANDIMENTO_MASSIMO) if z == ZOOM_MASSIMO else 1.0
    return 12, 1.0


def _font(dimensione: int) -> ImageFont.ImageFont:
    for nome in ("/System/Library/Fonts/Helvetica.ttc", "C:/Windows/Fonts/arial.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf",
                 "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"):
        try:
            return ImageFont.truetype(nome, dimensione)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=dimensione)
    except TypeError:  # Pillow vecchio
        return ImageFont.load_default()


def _sfondo(centro_x: float, centro_y: float, z: int, larghezza: int, altezza: int) -> Image.Image:
    img = Image.new("RGB", (larghezza, altezza), GRIGIO)
    sx, sy = centro_x - larghezza / 2, centro_y - altezza / 2
    n = 2 ** z
    posti = [(tx, ty) for tx in range(int(sx // 256), int((sx + larghezza) // 256) + 1)
             for ty in range(int(sy // 256), int((sy + altezza) // 256) + 1) if 0 <= ty < n]
    with ThreadPoolExecutor(max_workers=8) as pool:
        tegole = list(pool.map(lambda p: _tegola(z, p[0] % n, p[1]), posti))
    for (tx, ty), tegola in zip(posti, tegole):
        img.paste(tegola, (int(round(tx * 256 - sx)), int(round(ty * 256 - sy))))
    return img


def didascalia(piano: dict, t: pv.TrattaDelPiano) -> tuple[str, str]:
    """Le due righe di testo della mappa: chi è la tratta, e i suoi numeri."""
    p = t.percorso
    b = piano["blocchi"][t.indice_blocco]
    cam = pv.camera(piano.get("camera", "mini4pro"))
    minuti_batteria = float(piano.get("minutiBatteria", 18))
    alta = bool(b.get("alta", piano.get("alta", False)))
    scatto = f"scatto ogni {pv._num(p.intervallo)} s" if p.intervallo else "uno scatto per punto"
    riga1 = f"{piano.get('nome', 'piano')} · {b.get('nome', '')} · tratta {t.numero} di {t.totale}"
    missione = ((piano.get("djiFly") or {}).get(t.chiave) or {}).get("nomeDji")
    if missione:
        riga1 += f" · DJI Fly {missione}"
    riga2 = (f"quota {pv._num(p.quota)} m · camera {pv._num(p.inclinazione)}° · {p.velocita_effettiva:.1f} m/s · "
             f"{scatto} · {len(p.punti)} waypoint · {p.scatti()} scatti · {p.lunghezza / 1000:.1f} km · "
             f"{p.minuti():.0f} min · {p.minuti() / max(minuti_batteria, 1):.1f} batterie · "
             f"GSD {cam.gsd_cm(p.quota, alta):.2f} cm/px")
    return riga1, riga2


def immagine_tratta(piano: dict, indice: int, larghezza: int = LARGHEZZA, altezza: int = ALTEZZA,
                    formato: str = "JPEG") -> bytes:
    """L'immagine della tratta in posizione `indice` (ordine di volo, da 0): la sua rotta sola,
    le altre appena accennate in bianco per capire dov'è rispetto al resto."""
    return _codifica(disegna_tratta(piano, indice, larghezza, altezza), formato)


def _codifica(img: Image.Image, formato: str = "JPEG") -> bytes:
    uscita = io.BytesIO()
    if formato.upper() == "JPEG":
        img.save(uscita, "JPEG", quality=86, optimize=True)
    else:
        img.save(uscita, "PNG", optimize=True)
    return uscita.getvalue()


def anteprima_dji(piano: dict, indice: int, numero: Optional[int] = None) -> bytes:
    """L'anteprima per la libreria delle missioni di DJI Fly (`map_preview/<uuid>/<uuid>.jpg`,
    1920×1080 come le sue): la mappa della tratta con un cartiglio grande al centro, numero e
    nome, leggibile anche nella miniatura. Così la missione fittizia, che tiene il nome che le
    ha dato DJI Fly, si riconosce dall'immagine."""
    img = disegna_tratta(piano, indice, 1920, 1080)
    t = pv.tratte_del_piano(piano)[indice]
    n = indice + 1 if numero is None else numero
    riga1 = f"{n} · {t.percorso.nome}"
    riga2 = f"{len(t.percorso.punti)} waypoint · {pv._num(t.percorso.quota)} m · {t.percorso.minuti():.0f} min"
    missione = ((piano.get("djiFly") or {}).get(t.chiave) or {}).get("nomeDji")
    if missione:
        riga2 += f" · DJI Fly {missione}"
    disegno = ImageDraw.Draw(img, "RGBA")
    f1, f2 = _font(84), _font(40)
    w1 = disegno.textlength(riga1, font=f1); w2 = disegno.textlength(riga2, font=f2)
    w = max(w1, w2) + 80; h = 84 + 40 + 70
    x0, y0 = (1920 - w) / 2, 70.0   # in alto, dove la rotta di solito non passa
    disegno.rounded_rectangle([x0, y0, x0 + w, y0 + h], radius=28, fill=(0, 0, 0, 170), outline=(255, 255, 255, 200), width=3)
    disegno.text((1920 / 2, y0 + 24), riga1, fill="white", font=f1, anchor="ma")
    disegno.text((1920 / 2, y0 + 24 + 84 + 18), riga2, fill=(255, 255, 255, 230), font=f2, anchor="ma")
    return _codifica(img)


def disegna_tratta(piano: dict, indice: int, larghezza: int = LARGHEZZA, altezza: int = ALTEZZA) -> Image.Image:
    """La mappa della tratta come immagine Pillow, da codificare o da decorare ancora."""
    tratte = pv.tratte_del_piano(piano)
    if not 0 <= indice < len(tratte):
        raise IndexError(f"il piano ha {len(tratte)} tratte")
    t = tratte[indice]
    p = t.percorso
    b = piano["blocchi"][t.indice_blocco]
    colore = COLORI[t.indice_blocco % len(COLORI)]
    fascia = 64

    inquadrati = list(p.punti) + ([t.decollo] if t.decollo else []) + ([p.poi] if p.poi else [])
    z, fattore = _zoom(inquadrati, larghezza, altezza - fascia)
    xs, ys = zip(*(_xy(la, lo, z) for la, lo in inquadrati))
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2 - fascia / 2 / fattore
    img = _sfondo(cx, cy, z, int(round(larghezza / fattore)), int(round(altezza / fattore)))
    if fattore != 1.0:
        img = img.resize((larghezza, altezza), Image.LANCZOS if fattore < 1.0 else Image.BICUBIC)
    disegno = ImageDraw.Draw(img, "RGBA")

    def px(q: pv.Punto) -> tuple[float, float]:
        x, y = _xy(q[0], q[1], z)
        return (x - cx) * fattore + larghezza / 2, (y - cy) * fattore + altezza / 2

    for altra in tratte:  # le altre tratte del piano, appena accennate
        if altra is not t and len(altra.percorso.punti) >= 2:
            disegno.line([px(q) for q in altra.percorso.punti], fill=(255, 255, 255, 90), width=2)
    if b.get("tipo", "griglia") == "griglia" and len(b.get("area") or []) >= 3:  # il perimetro del blocco
        area = [px(tuple(q)) for q in b["area"]]
        disegno.line(area + [area[0]], fill=(255, 255, 255, 160), width=2)
    linea = [px(q) for q in p.punti]
    if len(linea) >= 2:
        disegno.line(linea, fill=(0, 0, 0, 130), width=8)
        disegno.line(linea, fill=colore, width=4)
    scatti = p.punti if p.modo == "per_punto" else pv.densifica(p.punti, max(p.passo_effettivo, 1.0))
    ogni = max(1, len(scatti) // 400)
    for k, q in enumerate(scatti):
        if k % ogni == 0:
            x, y = px(q)
            disegno.ellipse([x - 2.5, y - 2.5, x + 2.5, y + 2.5], fill=(255, 255, 255, 235), outline=colore)

    def cerchio(q: pv.Punto, raggio: float, riempimento, bordo, testo: Optional[str] = None) -> None:
        x, y = px(q)
        disegno.ellipse([x - raggio, y - raggio, x + raggio, y + raggio], fill=riempimento, outline=bordo, width=2)
        if testo:
            disegno.text((x, y), testo, fill="black", font=_font(int(raggio * 1.1)), anchor="mm")

    if t.decollo:
        x0, y0 = px(t.decollo); x1, y1 = px(p.punti[0])
        disegno.line([(x0, y0), (x1, y1)], fill=(255, 255, 255, 190), width=2)
    if p.poi:
        cerchio(p.poi, 7, "#ff9800", "white")
    cerchio(p.punti[0], 10, "#43a047", "white", "1")
    cerchio(p.punti[-1], 10, "white", colore, str(len(p.punti)))
    if t.decollo:
        cerchio(t.decollo, 15, "white", "black", "H")

    riga1, riga2 = didascalia(piano, t)
    disegno.rectangle([0, altezza - fascia, larghezza, altezza], fill=(0, 0, 0, 160))
    disegno.text((14, altezza - fascia + 8), riga1, fill="white", font=_font(24))
    disegno.text((14, altezza - fascia + 40), riga2, fill="white", font=_font(15))
    metri_per_px = 156543.03 * math.cos(math.radians(p.punti[0][0])) / (2 ** z) / fattore
    lungo = 20
    for candidato in (1000, 500, 200, 100, 50, 20):
        if candidato / metri_per_px <= larghezza / 4:
            lungo = candidato
            break
    lpx = lungo / metri_per_px
    disegno.rectangle([14, altezza - fascia - 22, 14 + lpx, altezza - fascia - 14], fill="white", outline="black")
    disegno.text((14, altezza - fascia - 46), f"{lungo} m", fill="white", font=_font(16), stroke_width=2, stroke_fill="black")
    disegno.text((larghezza - 12, altezza - fascia - 12), ATTRIBUZIONE, fill="white", font=_font(13), anchor="rs",
                 stroke_width=2, stroke_fill="black")
    disegno.text((larghezza - 12, altezza - fascia - 32), f"H decollo · 1 primo punto · {len(p.punti)} ultimo punto",
                 fill="white", font=_font(13), anchor="rs", stroke_width=2, stroke_fill="black")

    return img


def immagini_tratte(piano: dict, **kw) -> list[tuple[str, bytes]]:
    """Un'immagine per tratta, col nome del file della tratta."""
    estensione = "png" if kw.get("formato", "JPEG").upper() == "PNG" else "jpg"
    return [(f"{t.nome_file}.{estensione}", immagine_tratta(piano, k, **kw)) for k, t in enumerate(pv.tratte_del_piano(piano))]


def zip_immagini(piano: dict) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, dati in immagini_tratte(piano):
            z.writestr(nome, dati)
    return buffer.getvalue()
