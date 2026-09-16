"""Le quote del terreno sotto l'area disegnata.

Vengono dalle tegole «terrarium» dei dati aperti su AWS (Copernicus/SRTM, circa 30 m): sono
gratuite, non chiedono chiavi e si scaricano come le tegole satellitari del pianificatore, quindi
il meccanismo è lo stesso su Mac, Windows e Linux. Ogni pixel porta la quota codificata nei suoi
colori. Senza rete non si inventa niente: si dice che le quote non ci sono.
"""
from __future__ import annotations

import io
import math
import urllib.request
from collections import OrderedDict
from typing import Callable, Optional

from PIL import Image

Punto = tuple[float, float]

TEGOLE = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
ATTRIBUZIONE = "Quote: Terrain Tiles (AWS Open Data) — Copernicus DEM / SRTM"
ZOOM = 13                      # ~16 m per pixel alle nostre latitudini: più fitto del dato (30 m)
# Il dato ha buchi: su Tell Tuqan la tegola di zoom 14 è vuota (270 byte tutti neri) mentre la 13 e
# la 15 ci sono. Quando la quota di un punto non c'è, si riprova con questi zoom prima di arrendersi.
ZOOM_DI_RIPIEGO = (13, 15, 12, 11, 10)
# Sotto questa quota non c'è terra emersa: è il valore che il formato usa per «dato mancante»
# (pixel nero = -32768) e non va mai preso per una quota vera.
QUOTA_MINIMA_VALIDA = -500.0
_cache: "OrderedDict[tuple[int, int, int], Optional[Image.Image]]" = OrderedDict()


class ErroreTerreno(RuntimeError):
    pass


def _tegola_dalla_rete(z: int, x: int, y: int) -> Optional[Image.Image]:
    richiesta = urllib.request.Request(TEGOLE.format(z=z, x=x, y=y), headers={"User-Agent": "Photo3D/1.0"})
    try:
        with urllib.request.urlopen(richiesta, timeout=20) as r:
            return Image.open(io.BytesIO(r.read())).convert("RGB")
    except Exception:  # noqa: BLE001 - senza rete si risponde «quote non disponibili»
        return None


scarica_tegola: Callable[[int, int, int], Optional[Image.Image]] = _tegola_dalla_rete


def _vuota(img: Image.Image) -> bool:
    """Una tegola tutta nera è un buco nel dato, non un terreno a -32768 m."""
    return all(lo == 0 and hi == 0 for lo, hi in img.getextrema()[:3])


def _tegola(z: int, x: int, y: int) -> Optional[Image.Image]:
    chiave = (z, x, y)
    if chiave in _cache:
        _cache.move_to_end(chiave)
        return _cache[chiave]
    img = scarica_tegola(z, x, y)
    if img is not None and _vuota(img):
        img = None
    _cache[chiave] = img
    while len(_cache) > 400:
        _cache.popitem(last=False)
    return img


def _pixel_del_mondo(lat: float, lon: float, z: int) -> tuple[float, float]:
    n = 2 ** z * 256
    x = (lon + 180.0) / 360.0 * n
    rad = math.radians(max(-85.0, min(85.0, lat)))
    y = (1.0 - math.log(math.tan(rad) + 1 / math.cos(rad)) / math.pi) / 2.0 * n
    return x, y


def _quota_a_zoom(lat: float, lon: float, z: int) -> Optional[float]:
    px, py = _pixel_del_mondo(lat, lon, z)
    img = _tegola(z, int(px // 256) % (2 ** z), int(py // 256))
    if img is None:
        return None
    r, g, b = img.getpixel((int(px) % 256, int(py) % 256))[:3]
    q = (r * 256 + g + b / 256.0) - 32768.0
    return q if q > QUOTA_MINIMA_VALIDA else None


def quota(lat: float, lon: float, z: int = ZOOM) -> Optional[float]:
    """La quota sul livello del mare in quel punto, o None se il dato non c'è.

    Se a quello zoom manca (tegola vuota o pixel senza dato) si riprova con gli altri: il dato è
    lo stesso, cambia solo il taglio delle tegole, e i buchi non stanno tutti nello stesso posto.
    """
    for zz in (z, *(x for x in ZOOM_DI_RIPIEGO if x != z)):
        q = _quota_a_zoom(lat, lon, zz)
        if q is not None:
            return q
    return None


def _dentro(p: Punto, poligono: list[Punto]) -> bool:
    x, y, dentro = p[1], p[0], False
    for a, b in zip(poligono, poligono[1:] + poligono[:1]):
        if (a[0] > y) != (b[0] > y) and x < (b[1] - a[1]) * (y - a[0]) / ((b[0] - a[0]) or 1e-12) + a[1]:
            dentro = not dentro
    return dentro


def _metri_per_grado_lon(lat: float) -> float:
    return 111_320.0 * math.cos(math.radians(lat))


def _griglia(poligono: list[Punto], passo_m: float, z: int) -> dict[tuple[int, int], tuple[float, float, float]]:
    """Le quote dentro il poligono, sui nodi di una griglia a passo costante, con la loro riga e
    colonna: servono a sapere chi sta accanto a chi, e quindi quanto è ripido il terreno."""
    if len(poligono) < 3:
        raise ErroreTerreno("servono almeno tre vertici")
    lats = [p[0] for p in poligono]; lons = [p[1] for p in poligono]
    lat0 = sum(lats) / len(lats)
    d_lat = passo_m / 111_320.0
    d_lon = passo_m / max(_metri_per_grado_lon(lat0), 1.0)
    nodi: dict[tuple[int, int], tuple[float, float, float]] = {}
    i = 0
    lat = min(lats)
    while lat <= max(lats) + 1e-12:
        j = 0
        lon = min(lons)
        while lon <= max(lons) + 1e-12:
            if _dentro((lat, lon), poligono):
                q = quota(lat, lon, z)
                if q is not None:
                    nodi[(i, j)] = (lat, lon, q)
            lon += d_lon
            j += 1
        lat += d_lat
        i += 1
    if not nodi:
        # aree piccolissime: almeno il centro
        centro = (lat0, sum(lons) / len(lons))
        q = quota(centro[0], centro[1], z)
        if q is None:
            raise ErroreTerreno("quote non disponibili: serve la rete")
        nodi[(0, 0)] = (centro[0], centro[1], q)
    return nodi


def campione(poligono: list[Punto], passo_m: float = 20.0, z: int = ZOOM) -> list[tuple[float, float, float]]:
    """Le quote dentro il poligono, su una griglia regolare: (lat, lon, quota)."""
    return list(_griglia(poligono, passo_m, z).values())


def pendenza_media(nodi: dict[tuple[int, int], tuple[float, float, float]], passo_m: float) -> float:
    """Quanto è ripido il terreno, in gradi: la pendenza vera fra nodi che si toccano.

    Per ogni nodo si prende il dislivello verso il vicino a est e verso quello a sud e si compone
    la pendenza nelle due direzioni; la media è quella dell'area. Confrontare quote ordinate
    direbbe soltanto quanto sono sparpagliate, che è un'altra cosa.
    """
    passo = max(passo_m, 0.1)
    pieni, parziali = [], []
    for (i, j), (_, _, q) in nodi.items():
        sud, est = nodi.get((i + 1, j)), nodi.get((i, j + 1))
        if sud is None and est is None:
            continue
        d_sud = (sud[2] - q) if sud else 0.0
        d_est = (est[2] - q) if est else 0.0
        (pieni if (sud and est) else parziali).append(math.hypot(d_sud, d_est) / passo)
    usati = pieni or parziali          # ai bordi, e nelle aree strette, si fa con quel che c'è
    if not usati:
        return 0.0
    return math.degrees(math.atan(sum(usati) / len(usati)))


def statistiche(poligono: list[Punto], passo_m: float = 20.0, z: int = ZOOM) -> dict:
    """Com'è fatto il terreno sotto l'area: quote, dislivello, pendenza e area in ettari."""
    nodi = _griglia(poligono, passo_m, z)
    quote = sorted(q for _, _, q in nodi.values())
    n = len(quote)
    minimo, massimo = quote[0], quote[-1]
    media = sum(quote) / n
    mediana = quote[n // 2]
    pendenza = pendenza_media(nodi, passo_m)
    lats = [p[0] for p in poligono]; lons = [p[1] for p in poligono]
    lato_ns = (max(lats) - min(lats)) * 111_320.0
    lato_eo = (max(lons) - min(lons)) * _metri_per_grado_lon(sum(lats) / len(lats))
    return {
        "campioni": n,
        "minima": round(minimo, 1),
        "massima": round(massimo, 1),
        "media": round(media, 1),
        "mediana": round(mediana, 1),
        "dislivello": round(massimo - minimo, 1),
        "pendenzaGradi": round(pendenza, 1),
        "riquadroM": [round(lato_ns), round(lato_eo)],
        "ettari": round(lato_ns * lato_eo / 10_000.0, 2),
        "passoM": passo_m,
        "fonte": ATTRIBUZIONE,
    }


def quote_dei_punti(punti: list[Punto], z: int = ZOOM) -> list[Optional[float]]:
    """La quota sotto ogni waypoint: serve al volo che segue il terreno."""
    return [quota(lat, lon, z) for lat, lon in punti]
