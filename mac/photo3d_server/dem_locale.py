"""Il DEM tuo: le quote misurate dai tuoi voli, invece di quelle libere a trenta metri.

Ogni elaborazione di un volo produce `dem.tif` — con Metashape o con WebODM — alla risoluzione del
rilievo: su un tell può essere di pochi centimetri, seicento volte più fine delle tegole libere.
Qui quel file si legge e si interroga punto per punto, così il volo seguente può seguire il terreno
**com'è fatto davvero**, non com'è nel modello mondiale.

Si legge con PIL e basta: niente librerie GIS da installare, che dovrebbero poi funzionare su Mac,
Windows e Linux. I GeoTIFF che ci interessano sono i nostri: quote in gradi (EPSG:4326, come li
scrive Metashape quando il rilievo è sul GPS delle foto) o in UTM WGS84 (come li scrive ODM).
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Optional

from PIL import Image

Punto = tuple[float, float]

# I tag GeoTIFF che dicono dove sta il raster nel mondo.
SCALA_PIXEL = 33550        # ModelPixelScale: quanto misura un pixel, nelle unità del sistema
PUNTO_DI_AGGANCIO = 33922  # ModelTiepoint: quale coordinata ha un certo pixel
CHIAVI_GEO = 34735         # GeoKeyDirectory: fra le altre cose, il sistema di riferimento

# Sotto questa quota è «dato mancante»: ODM scrive -9999, Metashape -32767.
QUOTA_MINIMA_VALIDA = -1000.0

# WGS84, per la proiezione UTM
_A = 6378137.0
_F = 1 / 298.257223563
_K0 = 0.9996


class ErroreDem(RuntimeError):
    """Il file non si può usare: il messaggio è già in italiano, da mostrare così com'è."""


def utm_da_latlon(lat: float, lon: float, zona: int, nord: bool) -> tuple[float, float]:
    """Da gradi a metri UTM (WGS84): la proiezione con cui ODM scrive i suoi raster."""
    e2 = _F * (2 - _F)
    ep2 = e2 / (1 - e2)
    fi = math.radians(lat)
    lam = math.radians(lon)
    lam0 = math.radians((zona - 1) * 6 - 180 + 3)
    n = _A / math.sqrt(1 - e2 * math.sin(fi) ** 2)
    t = math.tan(fi) ** 2
    c = ep2 * math.cos(fi) ** 2
    a = (lam - lam0) * math.cos(fi)
    m = _A * ((1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256) * fi
              - (3 * e2 / 8 + 3 * e2 ** 2 / 32 + 45 * e2 ** 3 / 1024) * math.sin(2 * fi)
              + (15 * e2 ** 2 / 256 + 45 * e2 ** 3 / 1024) * math.sin(4 * fi)
              - (35 * e2 ** 3 / 3072) * math.sin(6 * fi))
    est = _K0 * n * (a + (1 - t + c) * a ** 3 / 6
                     + (5 - 18 * t + t ** 2 + 72 * c - 58 * ep2) * a ** 5 / 120) + 500000.0
    nordm = _K0 * (m + n * math.tan(fi) * (a ** 2 / 2 + (5 - t + 9 * c + 4 * c ** 2) * a ** 4 / 24
                                           + (61 - 58 * t + t ** 2 + 600 * c - 330 * ep2) * a ** 6 / 720))
    if not nord:
        nordm += 10_000_000.0
    return est, nordm


def zona_utm(lon: float) -> int:
    return int((lon + 180) / 6) % 60 + 1


def _chiavi_geo(tag) -> dict[int, int]:
    """Le chiavi del GeoTIFF che stanno scritte direttamente nella direttoria (senza rimandi)."""
    dati = tag.get(CHIAVI_GEO)
    if not dati or len(dati) < 4:
        return {}
    fuori: dict[int, int] = {}
    for i in range(4, len(dati) - 3, 4):
        chiave, dove, quanti, valore = dati[i], dati[i + 1], dati[i + 2], dati[i + 3]
        if dove == 0 and quanti == 1:
            fuori[chiave] = valore
    return fuori


class DemLocale:
    """Un GeoTIFF di quote, letto punto per punto. Fuori dal riquadro risponde «non so»."""

    def __init__(self, percorso: Path | str):
        self.percorso = Path(percorso)
        if not self.percorso.is_file():
            raise ErroreDem(f"DEM non trovato: {self.percorso.name}")
        try:
            self.immagine = Image.open(self.percorso)
            self.pixel = self.immagine.load()
        except Exception as e:  # noqa: BLE001 - un file rotto non deve far cadere il server
            raise ErroreDem(f"DEM non leggibile: {e}") from e
        tag = getattr(self.immagine, "tag_v2", {})
        scala = tag.get(SCALA_PIXEL)
        aggancio = tag.get(PUNTO_DI_AGGANCIO)
        if not scala or not aggancio or len(aggancio) < 6:
            raise ErroreDem("Il file non dice dove sta nel mondo (manca la georeferenziazione)")
        self.passo_x, self.passo_y = float(scala[0]), float(scala[1])
        self.x0 = float(aggancio[3]) - float(aggancio[0]) * self.passo_x
        self.y0 = float(aggancio[4]) + float(aggancio[1]) * self.passo_y
        self.larghezza, self.altezza = self.immagine.size
        chiavi = _chiavi_geo(tag)
        modello = chiavi.get(1024, 2)                  # 1 = proiettato, 2 = gradi
        self.epsg = chiavi.get(3072) if modello == 1 else chiavi.get(2048, 4326)
        self.in_gradi = modello != 1
        self.zona = None
        self.nord = True
        if not self.in_gradi:
            codice = self.epsg or 0
            if 32601 <= codice <= 32660:
                self.zona, self.nord = codice - 32600, True
            elif 32701 <= codice <= 32760:
                self.zona, self.nord = codice - 32700, False
            else:
                raise ErroreDem(f"Sistema di riferimento non gestito (EPSG {codice}): "
                                f"servono gradi (4326) o UTM WGS84")

    def _xy(self, lat: float, lon: float) -> tuple[float, float]:
        if self.in_gradi:
            return lon, lat
        return utm_da_latlon(lat, lon, self.zona or zona_utm(lon), self.nord)

    def quota(self, lat: float, lon: float) -> Optional[float]:
        """La quota in quel punto, o None se cade fuori dal raster o lì il dato manca."""
        x, y = self._xy(lat, lon)
        i = int(round((x - self.x0) / self.passo_x))
        j = int(round((self.y0 - y) / self.passo_y))
        if not (0 <= i < self.larghezza and 0 <= j < self.altezza):
            return None
        try:
            v = self.pixel[i, j]
        except Exception:  # noqa: BLE001
            return None
        if isinstance(v, tuple):
            v = v[0]
        v = float(v)
        if math.isnan(v) or v <= QUOTA_MINIMA_VALIDA:
            return None
        return v

    def riquadro(self) -> Optional[dict]:
        """Gli angoli del raster in gradi, quando il file è in gradi: serve a dirlo sullo schermo."""
        if not self.in_gradi:
            return None
        return {"ovest": self.x0, "est": self.x0 + self.larghezza * self.passo_x,
                "nord": self.y0, "sud": self.y0 - self.altezza * self.passo_y}

    def json(self) -> dict:
        lato = self.passo_x * (111_320.0 if self.in_gradi else 1.0)
        return {"file": str(self.percorso), "larghezza": self.larghezza, "altezza": self.altezza,
                "magliaM": round(lato, 3), "epsg": self.epsg, "inGradi": self.in_gradi}
