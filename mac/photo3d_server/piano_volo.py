"""Piano di volo per il rilievo da drone, lato server.

Griglie a serpentina, anelli attorno a un centro, tratte che stanno in una batteria e i file
che ne escono: il KMZ di DJI nella forma che DJI Fly scrive per il Mini 4 Pro, il KML e il
GeoJSON per il GIS e per l'app Android, che li importa. È la stessa logica di Missione.kt
nell'app Android: se si cambia una formula qui va cambiata anche là, e i test sul piano di
Tell Tuqan (18 strisciate a passo 47 m, circa 650 scatti a 110 m) lo ricordano.
"""
from __future__ import annotations

import io
import json
import math
import re
import zipfile
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
import xml.etree.ElementTree as ET

METRI_PER_GRADO = 111_320.0
INTERVALLI_DJI = (2.0, 3.0, 5.0, 7.0, 10.0, 15.0, 20.0, 30.0, 60.0)
SECONDI_PER_SVOLTA = 4.0
MAX_PUNTI_PER_TRATTA = 100
NS_KML = "http://www.opengis.net/kml/2.2"
NS_WPML = "http://www.dji.com/wpmz/1.0.2"

Punto = tuple[float, float]  # (lat, lon)


# ------------------------------------------------------------------ geometria

def metri_per_grado_lon(lat: float) -> float:
    return METRI_PER_GRADO * math.cos(math.radians(lat))


def distanza(a: Punto, b: Punto) -> float:
    dx = (b[1] - a[1]) * metri_per_grado_lon((a[0] + b[0]) / 2)
    dy = (b[0] - a[0]) * METRI_PER_GRADO
    return math.hypot(dx, dy)


def lunghezza(punti: list[Punto]) -> float:
    return sum(distanza(a, b) for a, b in zip(punti, punti[1:]))


def centroide(punti: list[Punto]) -> Punto:
    return (sum(p[0] for p in punti) / len(punti), sum(p[1] for p in punti) / len(punti))


def interpola(a: Punto, b: Punto, t: float) -> Punto:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def proietta(p: Punto, a: Punto, b: Punto) -> tuple[float, float]:
    """Dove cade p lungo il segmento a→b: la frazione t e la distanza in metri dal segmento."""
    k = metri_per_grado_lon(a[0])
    bx, by = (b[1] - a[1]) * k, (b[0] - a[0]) * METRI_PER_GRADO
    px, py = (p[1] - a[1]) * k, (p[0] - a[0]) * METRI_PER_GRADO
    l2 = bx * bx + by * by
    if l2 < 1e-9:
        return 0.0, math.hypot(px, py)
    t = (px * bx + py * by) / l2
    tc = min(1.0, max(0.0, t))
    return t, math.hypot(px - bx * tc, py - by * tc)


def semplifica(punti: list[Punto], tolleranza_m: float) -> list[Punto]:
    """Douglas-Peucker: restano solo i punti che deviano di più di `tolleranza_m`. Sulla griglia
    a serpentina restano le svolte; su un anello restano i vertici che servono a stare sul cerchio."""
    if len(punti) < 3:
        return list(punti)
    tieni = [False] * len(punti)
    tieni[0] = tieni[-1] = True
    pila = [(0, len(punti) - 1)]
    while pila:
        da, a = pila.pop()
        peggiore, dmax = -1, 0.0
        for i in range(da + 1, a):
            d = proietta(punti[i], punti[da], punti[a])[1]
            if d > dmax:
                dmax, peggiore = d, i
        if peggiore >= 0 and dmax > tolleranza_m:
            tieni[peggiore] = True
            pila.append((da, peggiore))
            pila.append((peggiore, a))
    return [p for p, t in zip(punti, tieni) if t]


def densifica(punti: list[Punto], passo_m: float) -> list[Punto]:
    """Rimette un punto ogni `passo_m` lungo la traccia, svolte comprese."""
    if len(punti) < 2 or passo_m <= 0.5:
        return list(punti)
    uscita = [punti[0]]
    for i in range(1, len(punti)):
        a, b = punti[i - 1], punti[i]
        lung = distanza(a, b)
        percorsi = passo_m
        while percorsi < lung - 1e-9:
            uscita.append(interpola(a, b, percorsi / lung))
            percorsi += passo_m
        if distanza(uscita[-1], b) > passo_m * 0.3 or i == len(punti) - 1:
            uscita.append(b)
    return uscita


# ------------------------------------------------------------------ la camera

@dataclass(frozen=True)
class Camera:
    id: str
    nome: str
    larghezza_mm: float
    altezza_mm: float
    focale_mm: float
    pixel: int = 4000
    pixel_alta: Optional[int] = None
    intervallo_min: float = 2.0
    intervallo_min_alta: float = 5.0
    # i codici con cui il WPML nomina drone e camera: 68 è quello che DJI Fly scrive per il Mini 4 Pro
    codice_drone: int = 68
    sottocodice_drone: int = 0
    payload: Optional[int] = None
    enterprise: bool = False
    # i megapixel dello scatto in alta risoluzione (48, 50, 100): solo per l'etichetta
    megapixel_alta: Optional[int] = None
    # il Mobile SDK non lo conosce: il KMZ si vola solo da DJI Fly, copiato nel telecomando
    solo_fly: bool = False
    # non è un DJI: si vola con l'app del produttore (o QGroundControl, Litchi), con i file
    # di formati_volo; qui il profilo serve per quota, passo fra gli scatti e GSD
    app: str = ""

    @property
    def gruppo(self) -> str:
        return "altro" if self.app else ("fly" if self.solo_fly else "sdk")

    def impronta(self, quota: float) -> float:
        return self.larghezza_mm / self.focale_mm * quota

    def impronta_corta(self, quota: float) -> float:
        return self.altezza_mm / self.focale_mm * quota

    def pixel_per(self, alta: bool) -> int:
        return (self.pixel_alta or self.pixel) if alta else self.pixel

    def intervallo_minimo(self, alta: bool) -> float:
        return self.intervallo_min_alta if (alta and self.pixel_alta) else self.intervallo_min

    def gsd_cm(self, quota: float, alta: bool) -> float:
        return self.larghezza_mm * quota * 100.0 / (self.focale_mm * self.pixel_per(alta))

    def json(self) -> dict:
        return {"id": self.id, "nome": self.nome, "altaRisoluzione": self.pixel_alta is not None,
                "intervalloMinimo": self.intervallo_min, "intervalloMinimoAlta": self.intervallo_min_alta,
                "megapixelAlta": self.megapixel_alta, "enterprise": self.enterprise, "soloFly": self.solo_fly,
                "gruppo": self.gruppo, "app": self.app}


CAMERE: list[Camera] = [
    Camera("mini4pro", "DJI Mini 4 Pro", 9.6, 7.2, 6.7, 4032, 8064, megapixel_alta=48),
    Camera("mini3", "DJI Mini 3 / Mini 3 Pro", 9.6, 7.2, 6.7, 4032, 8064, megapixel_alta=48),
    Camera("mavic3e", "DJI Mavic 3E / 3M", 17.3, 13.0, 12.29, 5280, None, 2.0, 5.0, 77, 0, 66, True),
    Camera("mavic3t", "DJI Mavic 3T (grandangolo)", 6.4, 4.8, 4.4, 8000, None, 3.0, 5.0, 77, 1, 67, True),
    Camera("m30", "DJI Matrice 30 / 30T", 6.4, 4.8, 4.5, 4000, None, 2.0, 5.0, 67, 0, 52, True),
    Camera("m4e", "DJI Matrice 4E / 4T", 17.3, 13.0, 12.29, 5280, None, 2.0, 5.0, 99, 0, None, True),
    Camera("m300p1", "DJI Matrice 300 / 350 + P1 (35 mm)", 35.9, 24.0, 35.0, 8192, None, 2.0, 5.0, 60, 0, None, True),
    # Questi DJI Fly li vola coi waypoint, ma il Mobile SDK non li conosce: il KMZ si copia nel
    # telecomando (guida, «Col telecomando con lo schermo»). Il file è lo stesso del Mini 4 Pro,
    # codice 68: provato sul Mini 4 Pro, riferito funzionante su Mini 5 Pro e Mavic 3 Pro, dato per
    # buono sugli altri. Il file non sceglie l'obiettivo: sui droni con più camere si mette il
    # grandangolo a mano. Sensori: 1" da 50 MP in 4:3 (13,2×9,9 mm, 24 mm equiv. → 9,2 mm);
    # Mavic 4 Pro 4/3 in 3:2 (17,3×11,5 mm), 28 mm equiv. con 72° di campo → 14,3 mm; i 5 s a
    # 100 MP sono una stima prudente.
    Camera("mini5pro", "DJI Mini 5 Pro", 13.2, 9.9, 9.2, 4096, 8192, megapixel_alta=50, solo_fly=True),
    Camera("air3", "DJI Air 3 (grandangolo)", 9.6, 7.2, 6.7, 4032, 8064, megapixel_alta=48, solo_fly=True),
    Camera("air3s", "DJI Air 3S (grandangolo)", 13.2, 9.9, 9.2, 4096, 8192, megapixel_alta=50, solo_fly=True),
    Camera("mavic3", "DJI Mavic 3 / Classic / Pro (Hasselblad)", 17.3, 13.0, 12.29, 5280, solo_fly=True),
    Camera("mavic4pro", "DJI Mavic 4 Pro (Hasselblad 28 mm)", 17.3, 11.5, 14.3, 6144, 12288, megapixel_alta=100, solo_fly=True),
    # Non DJI: si vola con l'app del produttore, QGroundControl o Litchi, coi file di formati_volo.
    # Sensori dalle schede tecniche, focali dall'equivalente 35 mm; le cadenze minime sono prudenti.
    Camera("autel_evo2pro", "Autel EVO II Pro (V3)", 13.2, 8.8, 10.6, 5472, app="Autel Explorer"),        # 1", 20 MP, 29 mm equiv.
    Camera("autel_liteplus", "Autel EVO Lite+", 13.2, 8.8, 10.6, 5472, app="Autel Sky"),                    # 1", 20 MP, 29 mm equiv.
    Camera("anafi", "Parrot Anafi / Anafi USA (grandangolo)", 5.8, 4.3, 4.3, 5344, app="FreeFlight 6"),   # 1/2.4", 21 MP, 26 mm equiv.
    Camera("anafi_ai", "Parrot Anafi Ai", 6.4, 4.8, 4.4, 4000, 8000, megapixel_alta=48, app="FreeFlight 7"),  # 1/2", 48 MP, 24 mm equiv.
    Camera("skydio2", "Skydio 2 / 2+", 6.2, 4.6, 3.6, 4056, app="Skydio"),                                  # 1/2.3", 12 MP, 20 mm equiv.
    # DJI che il Mobile SDK v5 non conosce e DJI Fly non vola: il Mavic 2 Enterprise Advanced va con
    # DJI Pilot, il Phantom 4 Multispectral con DJI GS Pro (solo iPad); a entrambe si dà l'area in KML.
    # M2EA: camera visibile 1/2" da 48 MP (8000×6000), 24 mm equiv. → 4,4 mm. P4M: camera RGB
    # 1/2.9" da 2,08 MP (1600×1300), focale 5,74 mm; il sensore viene dal GSD dichiarato da DJI,
    # H/18,9 cm/px → pixel da 3,04 µm → 4,86×3,95 mm. Le cadenze minime sono prudenti.
    Camera("m2ea", "DJI Mavic 2 Enterprise Advanced (visibile)", 6.4, 4.8, 4.4, 8000, None, 3.0, app="DJI Pilot"),
    Camera("p4m", "DJI Phantom 4 Multispectral (RGB)", 4.86, 3.95, 5.74, 1600, app="DJI GS Pro (iPad)"),
    Camera("altro", "Altro drone (24 mm equivalenti)", 9.6, 7.2, 6.7, 4000),
]


def camera(id_: str) -> Camera:
    for c in CAMERE:
        if c.id == id_:
            return c
    return CAMERE[0]


# ------------------------------------------------------------------ griglia e anello

def _tratti(x: float, bordo: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """I tratti in cui la retta verticale in x sta dentro il poligono (anche concavo)."""
    incroci = []
    j = len(bordo) - 1
    for i in range(len(bordo)):
        xi, yi = bordo[i]
        xj, yj = bordo[j]
        if (xi > x) != (xj > x):
            incroci.append(yi + (x - xi) * (yj - yi) / (xj - xi))
        j = i
    incroci.sort()
    return [(incroci[k], incroci[k + 1]) for k in range(0, len(incroci) - 1, 2) if incroci[k + 1] > incroci[k]]


def griglia(area: list[Punto], quota: float, avanti: float, lato: float, cam: Camera,
            orientamento_gradi: float = 0.0) -> list[Punto]:
    """Gli scatti della griglia a serpentina dentro `area`, a mezzo passo dai bordi. La direzione
    delle strisciate si ottiene ruotando il sistema di riferimento, non i punti: così anche
    un'area stretta ruotata riceve la sua passata."""
    if len(area) < 3:
        return []
    centro = centroide(area)
    k_lon = metri_per_grado_lon(centro[0])
    ang = math.radians(orientamento_gradi)
    ca, sa = math.cos(ang), math.sin(ang)

    def locali(p: Punto) -> tuple[float, float]:
        return ((p[1] - centro[1]) * k_lon, (p[0] - centro[0]) * METRI_PER_GRADO)

    def verso_griglia(x: float, y: float) -> tuple[float, float]:
        return (x * ca + y * sa, -x * sa + y * ca)

    def verso_mondo(x: float, y: float) -> tuple[float, float]:
        return (x * ca - y * sa, x * sa + y * ca)

    bordo = [verso_griglia(*locali(p)) for p in area]
    min_x, max_x = min(b[0] for b in bordo), max(b[0] for b in bordo)
    larghezza = max_x - min_x
    passo_strisciata = cam.impronta(quota) * (1 - lato)
    passo_foto = cam.impronta_corta(quota) * (1 - avanti)
    strisciate = max(1, round(larghezza / max(passo_strisciata, 1.0)))
    punti: list[Punto] = []
    for s in range(strisciate):
        x = min_x + larghezza * (s + 0.5) / strisciate
        scatti = []
        for da, a in _tratti(x, bordo):
            lung = a - da
            quanti = max(1, round(lung / max(passo_foto, 0.5)))
            scatti.extend((x, da + lung * (k + 0.5) / quanti) for k in range(quanti))
        if s % 2:
            scatti.reverse()
        for px, py in scatti:
            xm, ym = verso_mondo(px, py)
            punti.append((centro[0] + ym / METRI_PER_GRADO, centro[1] + xm / k_lon))
    return punti


def anello(centro: Punto, raggio_m: float, vertici: int = 36) -> list[Punto]:
    """Un giro attorno al centro, chiuso sul primo punto: da nord, in senso orario."""
    k_lon = metri_per_grado_lon(centro[0])
    punti = []
    for k in range(vertici):
        a = 2 * math.pi * k / vertici
        punti.append((centro[0] + raggio_m * math.cos(a) / METRI_PER_GRADO,
                      centro[1] + raggio_m * math.sin(a) / k_lon))
    punti.append(punti[0])
    return punti


# ------------------------------------------------------------------ il percorso

@dataclass(frozen=True)
class Sosta:
    """Che cosa fa il drone su un waypoint che non è uno qualunque.

    È quel che resta di un punto speciale (una foto di dettaglio, una panoramica, un video) dopo
    che è entrato nella rotta. Si usano solo mattoni che DJI Fly scrive di suo — un waypoint, la
    sua quota, dove guarda il muso, un'azione — perché sul Mini 4 Pro sono quelli che si sa che
    funzionano: una panoramica è un anello di waypoint, non una sequenza di azioni su un punto.
    """
    azioni: tuple[str, ...] = ()       # «foto», «video_inizio», «video_fine», «camera:-45», «pausa:3»
    direzione: Optional[float] = None  # dove guarda il muso, gradi da nord in senso orario; None = lungo la rotta
    ferma: Optional[bool] = None       # True si ferma sul punto, False passa in curva, None come il resto della rotta
    velocita: Optional[float] = None   # m/s da qui al punto dopo; None = quella della rotta
    inclinazione: Optional[float] = None   # la camera su questo punto; None = quella della rotta
    bassa: bool = False                # sotto la quota di crociera: di qui non si parte e non si riprende
    dal_suolo: bool = False            # quota contata dal suolo: segue il decollo vero anche in un volo piano
    capo: bool = False                 # il primo waypoint del punto speciale: da qui si può ripartire
    rilievo: bool = False              # è anche un punto del rilievo: scattando per punto fa la sua foto
    speciale: str = ""                 # il nome del punto speciale a cui appartiene
    tipo: str = ""

    def json(self, i: int) -> dict:
        d: dict = {"i": i, "azioni": list(self.azioni)}
        for chiave, valore in (("direzione", self.direzione), ("ferma", self.ferma), ("velocita", self.velocita),
                               ("inclinazione", self.inclinazione)):
            if valore is not None:
                d[chiave] = valore
        for chiave, valore in (("bassa", self.bassa), ("dalSuolo", self.dal_suolo), ("capo", self.capo),
                               ("rilievo", self.rilievo)):
            if valore:
                d[chiave] = True
        if self.speciale:
            d["speciale"] = self.speciale
        if self.tipo:
            d["tipo"] = self.tipo
        return d

    @staticmethod
    def da_json(d: dict) -> "Sosta":
        def numero(chiave: str) -> Optional[float]:
            v = d.get(chiave)
            return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
        ferma = d.get("ferma")
        return Sosta(azioni=tuple(str(a) for a in d.get("azioni") or ()), direzione=numero("direzione"),
                     ferma=ferma if isinstance(ferma, bool) else None, velocita=numero("velocita"),
                     inclinazione=numero("inclinazione"), bassa=bool(d.get("bassa")),
                     dal_suolo=bool(d.get("dalSuolo")), capo=bool(d.get("capo")), rilievo=bool(d.get("rilievo")),
                     speciale=str(d.get("speciale") or ""), tipo=str(d.get("tipo") or ""))

    @property
    def secondi(self) -> float:
        """Quanto ci si ferma qui, a spanne: serve alla stima dei minuti e delle batterie."""
        t = 0.0
        for a in self.azioni:
            if a.startswith("pausa:"):
                t += _numero_di(a, 2.0)
            elif a == "foto":
                t += 3.0
            else:
                t += 2.0
        return t


def _numero_di(azione: str, se_manca: float) -> float:
    """«camera:-45» → -45."""
    try:
        return float(azione.split(":", 1)[1])
    except (IndexError, ValueError):
        return se_manca


VELOCITA_VERTICALE = 3.0        # m/s, per stimare il tempo di una discesa e della risalita
MARGINE_PUNTI_SPECIALI = 16     # waypoint lasciati liberi in una tratta perché un punto speciale non si spezza


@dataclass
class Percorso:
    nome: str
    punti: list[Punto]
    quota: float
    inclinazione: float = -90.0
    velocita: float = 5.0
    passo_foto: float = 20.0
    modo: str = "intervallo"          # oppure "per_punto"
    poi: Optional[Punto] = None
    intervallo_minimo: float = 2.0
    scatti_dichiarati: Optional[int] = None
    # Il volo che segue il terreno: una quota per ogni punto, invece della sola `quota`. Il KMZ le
    # scrive punto per punto (wpml:executeHeight), quindi il GSD resta costante anche in salita.
    quote: Optional[list[float]] = None
    # I punti speciali entrati nella rotta: una voce per waypoint, None dove è un punto qualunque.
    soste: Optional[list[Optional[Sosta]]] = None
    # Le quote per punto ci sono solo per le discese dei punti speciali: il volo resta a quota fissa,
    # e non va né chiamato «segue il terreno» né spostato col punto di decollo.
    quote_piane: bool = False

    @property
    def segue_terreno(self) -> bool:
        return self.quote is not None and not self.quote_piane

    def sosta(self, i: int) -> Optional[Sosta]:
        s = self.soste
        return s[i] if s is not None and 0 <= i < len(s) else None

    def _soste_da(self, da: int, a: int) -> Optional[list[Optional[Sosta]]]:
        return self.soste[da:a] if self.soste else None

    def inizio_sicuro(self, i: int) -> int:
        """Da dove si può davvero ripartire: mai da metà di un punto speciale. Ripartire dal punto
        basso di una discesa vorrebbe dire arrivarci in orizzontale a quella quota, attraverso il
        sito; si torna al primo waypoint del punto speciale, che è a quota di crociera."""
        while i > 0 and (s := self.sosta(i)) is not None and not s.capo:
            i -= 1
        return i

    @property
    def in_video(self) -> list[bool]:
        """I waypoint fra «avvia video» e «ferma video», estremi compresi: lì non si fotografa."""
        dentro, out = False, []
        for i in range(len(self.punti)):
            azioni = s.azioni if (s := self.sosta(i)) else ()
            if "video_inizio" in azioni:
                dentro = True
            out.append(dentro)
            if "video_fine" in azioni:
                dentro = False
        return out

    def scatta_da_solo(self, i: int, in_video: Optional[list[bool]] = None) -> bool:
        """Scattando per punto, questo waypoint fa la foto del rilievo? I waypoint aggiunti dai
        punti speciali no (hanno le loro azioni), e nemmeno quelli dentro un video."""
        s = self.sosta(i)
        if s is not None and not s.rilievo:
            return False
        return not (in_video if in_video is not None else self.in_video)[i]

    @property
    def foto_speciali(self) -> int:
        return sum(s.azioni.count("foto") for s in (self.soste or []) if s)

    @property
    def secondi_soste(self) -> float:
        """Il tempo che i punti speciali aggiungono: le azioni, e le discese con le loro risalite."""
        if not self.soste:
            return 0.0
        t = sum(s.secondi for s in self.soste if s)
        if self.intervallo:
            # scattando a tempo su ogni foto ci si ferma un intervallo abbondante, non due secondi
            t += self.foto_speciali * max(0.0, self.intervallo + 1.0 - 5.0)
        for i in range(1, len(self.punti)):
            if self.sosta(i) or self.sosta(i - 1):
                t += abs(self.quota_del_punto(i) - self.quota_del_punto(i - 1)) / VELOCITA_VERTICALE
        return t

    def quota_del_punto(self, i: int) -> float:
        """La quota del waypoint: quella sua se il volo segue il terreno, altrimenti quella unica."""
        q = self.quote
        return q[i] if q is not None and 0 <= i < len(q) else self.quota

    def _quote_da(self, da: int, a: int) -> Optional[list[float]]:
        """Le quote del pezzo fra due indici: tagliate come i punti, o nessuna se il volo è piano."""
        return self.quote[da:a] if self.quote else None

    @property
    def quota_massima(self) -> float:
        """La quota più alta davvero volata: seguendo il terreno non è quella nominale."""
        return max(self.quote) if self.quote else self.quota

    @property
    def lunghezza(self) -> float:
        return lunghezza(self.punti)

    @property
    def svolte(self) -> int:
        return max(0, len(semplifica(self.punti, 1.0)) - 2)

    @property
    def intervallo(self) -> Optional[float]:
        """Il più corto fra gli intervalli DJI che, alla velocità voluta, non stringe il passo
        sotto quello richiesto; mai sotto il minimo della camera."""
        if self.modo != "intervallo":
            return None
        ideale = max(self.passo_foto / max(self.velocita, 0.1), self.intervallo_minimo)
        return next((t for t in INTERVALLI_DJI if t >= ideale - 1e-9), INTERVALLI_DJI[-1])

    @property
    def velocita_effettiva(self) -> float:
        if self.modo == "intervallo":
            return min(self.velocita, self.passo_foto / self.intervallo)
        return min(self.velocita, self.passo_foto / max(self.intervallo_minimo, 0.1))

    @property
    def passo_effettivo(self) -> float:
        return self.velocita_effettiva * self.intervallo if self.modo == "intervallo" else self.passo_foto

    def scatti(self) -> int:
        if self.modo == "per_punto":
            if not self.soste:
                return len(self.punti)
            video = self.in_video
            return sum(1 for i in range(len(self.punti)) if self.scatta_da_solo(i, video)) + self.foto_speciali
        return round(self.lunghezza / max(self.passo_effettivo, 0.5)) + 1 + self.foto_speciali

    def da_ripresa(self, raggiunto: int) -> "Percorso":
        """Quel che resta da volare dopo l'ultimo waypoint raggiunto: si riparte da lì, così la
        strisciata interrotta si rifà per intero. Almeno due punti, perché sia ancora una rotta."""
        if len(self.punti) < 2:
            return self
        i = self.inizio_sicuro(min(max(raggiunto, 0), len(self.punti) - 2))
        return replace(self, punti=self.punti[i:], quote=self._quote_da(i, len(self.punti)),
                       soste=self._soste_da(i, len(self.punti)), scatti_dichiarati=None)

    def minuti(self) -> float:
        return (self.lunghezza / max(self.velocita_effettiva, 0.1) + self.svolte * SECONDI_PER_SVOLTA
                + self.secondi_soste) / 60.0

    def batterie(self, minuti_batteria: float) -> float:
        return self.minuti() / max(minuti_batteria, 1.0)

    def avvisi(self, minuti_batteria: float) -> list[str]:
        a = []
        if self.segue_terreno:
            # seguendo il terreno la distanza dal suolo resta quella voluta: il problema non è la
            # legge, è che un DJI di serie non sale oltre 120 m sopra il decollo
            if self.quota_massima > 120:
                a.append("terreno_oltre_120")
            if self.quota > 120:
                a.append("quota_oltre_120")
        elif self.quota > 120:
            a.append("quota_oltre_120")
        if self.velocita_effettiva < self.velocita - 0.05:
            a.append("velocita_ridotta")
        if len(self.tratte(minuti_batteria)) > 1:
            a.append("piu_tratte")
        if len(self.punti) < 2:
            a.append("punti_pochi")
        return a

    def tratte(self, minuti_batteria: float, max_punti: int = MAX_PUNTI_PER_TRATTA) -> list["Tratta"]:
        """Pezzi che stanno in una batteria e sotto il tetto di waypoint. Scattando a intervallo la
        tratta nuova riparte dall'ultimo punto della vecchia; per punto, dal punto dopo."""
        n = len(self.punti)
        if n < 3:
            return [Tratta(1, 1, 0, max(0, n - 1), self)]
        limite = max(minuti_batteria, 1.0) * 60.0
        v = max(self.velocita_effettiva, 0.1)
        if self.soste:
            # un punto speciale non si spezza fra due batterie: il taglio aspetta che finisca, e per
            # restare comunque sotto il tetto di waypoint se ne lascia libero qualcuno
            max_punti = max(10, max_punti - MARGINE_PUNTI_SPECIALI)
        svolta = [1 <= i < n - 1 and proietta(self.punti[i], self.punti[i - 1], self.punti[i + 1])[1] > 1.0
                  for i in range(n)]
        intervalli: list[tuple[int, int]] = []
        inizio, tempo, i = 0, 0.0, 1
        while i < n:
            costo = distanza(self.punti[i - 1], self.punti[i]) / v + (SECONDI_PER_SVOLTA if svolta[i] else 0.0)
            if (s := self.sosta(i)) is not None:
                costo += s.secondi + abs(self.quota_del_punto(i) - self.quota_del_punto(i - 1)) / VELOCITA_VERTICALE
            troppi = i - inizio + 1 > max_punti
            dentro_uno_speciale = s is not None and not s.capo
            if (tempo + costo > limite or troppi) and i - 1 > inizio and not dentro_uno_speciale:
                intervalli.append((inizio, i - 1))
                tempo = 0.0
                if self.modo == "intervallo":
                    inizio = i - 1
                else:
                    inizio = i
                    i += 1
                continue
            tempo += costo
            i += 1
        intervalli.append((inizio, n - 1))
        totale = len(intervalli)
        return [Tratta(k + 1, totale, da, a,
                       replace(self, nome=self.nome if totale == 1 else f"{self.nome} {k + 1}/{totale}",
                               punti=self.punti[da:a + 1], quote=self._quote_da(da, a + 1),
                               soste=self._soste_da(da, a + 1), scatti_dichiarati=None))
                for k, (da, a) in enumerate(intervalli)]

    def json(self, minuti_batteria: float, cam: Camera, alta: bool, tipo: str = "percorso",
             perimetro: Optional[list[Punto]] = None) -> dict:
        tratte = self.tratte(minuti_batteria)
        return {
            "nome": self.nome, "tipo": tipo,
            "punti": [list(p) for p in self.punti],
            "perimetro": [list(p) for p in (perimetro or [])],
            "poi": list(self.poi) if self.poi else None,
            "quota": self.quota, "inclinazione": self.inclinazione,
            "velocita": self.velocita, "velocitaEffettiva": round(self.velocita_effettiva, 2),
            "modo": self.modo, "intervallo": self.intervallo, "passo": round(self.passo_effettivo, 1),
            "scatti": self.scatti(), "scattiDichiarati": self.scatti_dichiarati,
            "lunghezzaM": round(self.lunghezza), "minuti": round(self.minuti(), 1),
            "batterie": round(self.batterie(minuti_batteria), 1),
            "gsdCm": round(cam.gsd_cm(self.quota, alta), 2),
            "seguiTerreno": self.segue_terreno,
            "soste": [s.json(i) for i, s in enumerate(self.soste or []) if s],
            "quote": [round(q, 1) for q in self.quote] if self.quote else None,
            "quotaMin": round(min(self.quote), 1) if self.quote else self.quota,
            "quotaMax": round(self.quota_massima, 1),
            "waypoint": len(self.punti),
            "tratte": [{"numero": t.numero, "totale": t.totale, "da": t.da, "a": t.a,
                        "punti": len(t.percorso.punti), "minuti": round(t.percorso.minuti(), 1)} for t in tratte],
            "avvisi": self.avvisi(minuti_batteria),
        }


@dataclass
class Tratta:
    numero: int
    totale: int
    da: int
    a: int
    percorso: Percorso


# ------------------------------------------------------------------ punti speciali

TIPI_SPECIALI = ("foto", "panoramica", "giro_video", "video_inizio", "video_fine")
DISTANZA_MINIMA_DAL_SUOLO = 5.0     # più giù di così non si scende da soli
QUOTA_MINIMA_SPECIALE = 5.0         # e mai sotto i cinque metri sopra il decollo
PASSO_FRA_WAYPOINT = 1.0            # DJI rifiuta due waypoint a meno di mezzo metro: se ne tiene uno
PASSO_DI_TRASFERIMENTO = 25.0       # andando a un punto libero sopra un terreno mosso, un waypoint ogni tanto
RAGGIO_GIRO_VIDEO = 5.0
PUNTI_GIRO_VIDEO = 12
VELOCITA_GIRO_VIDEO = 1.0
RAPPORTO_SCALETTA = 0.6             # scendendo su un target, ogni gradino è a sei decimi del precedente
INCLINAZIONE_PANORAMICA = -10.0
INCLINAZIONE_GIRO_VIDEO = -15.0


def rotta_gradi(a: Punto, b: Punto) -> float:
    """La direzione da `a` a `b`, in gradi da nord in senso orario."""
    nord = (b[0] - a[0]) * METRI_PER_GRADO
    est = (b[1] - a[1]) * metri_per_grado_lon(a[0])
    return math.degrees(math.atan2(est, nord)) % 360.0


def sposta(p: Punto, gradi: float, metri: float) -> Punto:
    """Il punto a `metri` da `p` nella direzione data."""
    r = math.radians(gradi)
    return (p[0] + metri * math.cos(r) / METRI_PER_GRADO, p[1] + metri * math.sin(r) / metri_per_grado_lon(p[0]))


def _gradi_wpml(gradi: float) -> float:
    """La direzione come la vuole il WPML: da -180 a 180."""
    g = gradi % 360.0
    return round(g - 360.0 if g > 180.0 else g, 1)


def suolo_della_griglia(g: Optional[dict]):
    """Da una griglia del terreno (quella che il piano si porta dietro) alla funzione che dà la
    quota del suolo in un punto: interpolata fra i quattro nodi vicini, None fuori o dove manca."""
    if not g or not g.get("quote"):
        return None
    sud, ovest, passo_lat, passo_lon = g["sud"], g["ovest"], g["passoLat"], g["passoLon"]
    righe, colonne, quote = int(g["righe"]), int(g["colonne"]), g["quote"]
    if righe < 2 or colonne < 2 or len(quote) != righe * colonne:
        return None

    def suolo(p: Punto) -> Optional[float]:
        fr, fc = (p[0] - sud) / passo_lat, (p[1] - ovest) / passo_lon
        if fr < 0 or fc < 0 or fr > righe - 1 or fc > colonne - 1:
            return None
        r0, c0 = min(int(fr), righe - 2), min(int(fc), colonne - 2)
        tr, tc = fr - r0, fc - c0
        nodi = [quote[r0 * colonne + c0], quote[r0 * colonne + c0 + 1],
                quote[(r0 + 1) * colonne + c0], quote[(r0 + 1) * colonne + c0 + 1]]
        noti = [q for q in nodi if q is not None]
        if not noti:
            return None
        if len(noti) < 4:
            return sum(noti) / len(noti)
        return (nodi[0] * (1 - tr) * (1 - tc) + nodi[1] * (1 - tr) * tc
                + nodi[2] * tr * (1 - tc) + nodi[3] * tr * tc)
    return suolo


def _limita(x: float, minimo: float, massimo: float) -> float:
    return min(massimo, max(minimo, x))


def con_speciali(p: Percorso, speciali: list[dict], suolo=None,
                 suolo_decollo: Optional[float] = None) -> tuple[Percorso, list[dict]]:
    """Fa entrare i punti speciali nella rotta, e dice che cosa ne è venuto.

    Un punto **agganciato** si fa sul waypoint della rotta più vicino, quando il drone ci passa.
    Un punto **libero** si visita alla fine del blocco, dal più vicino: il rilievo si vola intero e
    senza deviazioni, poi il drone fa il giro dei punti liberi e torna a casa.

    La **discesa** è verticale, mai in diagonale: il drone arriva sopra il punto alla quota di
    crociera, scende, fa quel che deve e risale prima di ripartire. Scendere volando verso il punto
    vorrebbe dire attraversare il sito a bassa quota. La quota bassa si dà in due modi: metri sopra
    il decollo (la decide il pilota) o metri dal suolo (serve il terreno del piano). In tutti e due
    i casi, se il terreno si conosce, non si scende sotto i cinque metri dal suolo.
    """
    validi = [sp for sp in speciali or [] if sp.get("tipo") in TIPI_SPECIALI and sp.get("punto")
              and sp.get("attivo", True) is not False]
    if not validi or not p.punti:
        return p, []
    relativo = None
    if suolo is not None and suolo_decollo is not None:
        def relativo(q: Punto) -> Optional[float]:            # il suolo lì, contato dal decollo
            z = suolo(q)
            return None if z is None else z - suolo_decollo
    pausa = "pausa:2"                   # il tempo di fermarsi; scattando a tempo chi scrive il file lo allunga
    esiti: list[dict] = []

    def crociera(q: Punto) -> float:
        if not p.segue_terreno:
            return p.quota
        r = relativo(q) if relativo else None
        if r is None:
            return p.quota_massima                 # terreno sconosciuto lì: alti, che non fa danni
        return round(_limita(p.quota + r, QUOTA_MINIMA_VOLO, QUOTA_MASSIMA_VOLO), 1)

    def quota_bassa(sp: dict, q: Punto, alta: float, esito: dict) -> tuple[Optional[float], bool]:
        d = sp.get("discesa") or {}
        modo = d.get("modo")
        if modo not in ("decollo", "suolo"):
            return None, False
        try:
            metri = float(d.get("metri"))
        except (TypeError, ValueError):
            return None, False
        r = relativo(q) if relativo else None
        if modo == "suolo":
            if r is None:
                esito["avvisi"].append("senza_terreno")    # non si sa dov'è il suolo: non si scende
                return None, False
            metri = max(metri, DISTANZA_MINIMA_DAL_SUOLO)
            bassa = r + metri
        else:
            bassa = metri
            if r is None:
                esito["avvisi"].append("suolo_sconosciuto")    # si scende, ma tocca al pilota sapere cosa c'è sotto
            elif bassa - r < DISTANZA_MINIMA_DAL_SUOLO:
                bassa = r + DISTANZA_MINIMA_DAL_SUOLO
                esito["avvisi"].append("alzato")
        if bassa < QUOTA_MINIMA_SPECIALE:
            bassa = QUOTA_MINIMA_SPECIALE
            esito["avvisi"].append("sotto_il_decollo")
        bassa = round(bassa, 1)
        if bassa > alta - 1.0:
            esito["avvisi"].append("gia_bassa")
            return None, False
        esito["quotaBassa"] = bassa
        esito["dalSuolo"] = None if r is None else round(bassa - r, 1)
        return bassa, modo == "suolo"

    def waypoint_dello_speciale(sp: dict, dove: Punto, gradi: float, alta: float, agganciato: bool,
                                esito: dict) -> list[tuple[Punto, float, Sosta]]:
        """I waypoint di un punto speciale: `dove` è il primo (sulla rotta, se agganciato), gli
        altri si allontanano di un metro alla volta nella direzione `gradi`."""
        tipo, nome = sp["tipo"], str(sp.get("nome") or sp["tipo"])
        comune = dict(speciale=nome, tipo=tipo)
        if tipo in ("video_inizio", "video_fine"):
            return [(dove, alta, Sosta(azioni=(tipo,), capo=True, rilievo=agganciato, **comune))]
        bassa, dal_suolo = quota_bassa(sp, sposta(dove, gradi, PASSO_FRA_WAYPOINT), alta, esito)
        quota_azione = bassa if bassa is not None else alta
        giu = dict(bassa=bassa is not None, dal_suolo=dal_suolo)
        if tipo == "foto":
            voluta = sp.get("inclinazione")
            camera = float(voluta) if voluta is not None and abs(float(voluta) - p.inclinazione) > 0.5 else None
            if bassa is None and camera is None:
                if p.modo == "per_punto" and agganciato:
                    esito["avvisi"].append("nessun_effetto")     # quel waypoint la foto la fa già
                    return [(dove, alta, Sosta(capo=True, rilievo=True, **comune))]
                return [(dove, alta, Sosta(azioni=("foto",), ferma=True, capo=True, rilievo=agganciato, **comune))]
            # La scaletta: scendendo si fotografa a ogni gradino (60 → 36 → 22 → 13 → 10 m). Serve ai
            # target a terra: una foto sola da dieci metri, cinque volte più fine del rilievo, fatica
            # ad agganciarsi alle altre, e un target visto in una foto sola non ha una posizione.
            # Così ogni foto somiglia alla precedente, e il target si vede più volte. I gradini
            # stanno a un metro l'uno dall'altro in pianta, alternati, con l'ultimo sul punto.
            gradini: list[tuple[Punto, float, Sosta]] = []
            if bassa is not None and sp.get("scaletta"):
                # i gradini si contano DAL SUOLO, se lo si conosce: è la distanza dal suolo a fare il
                # dettaglio della foto, e su un target in cima al tell contarli dal decollo farebbe
                # il primo salto troppo lungo
                suolo_qui = (relativo(sposta(dove, gradi, PASSO_FRA_WAYPOINT)) if relativo else None) or 0.0
                livelli, z = [], alta - suolo_qui
                while z * RAPPORTO_SCALETTA > (bassa - suolo_qui) + 2.0:
                    z *= RAPPORTO_SCALETTA
                    livelli.append(round(z + suolo_qui, 1))
                for j, z in enumerate(livelli):
                    passi = 2 if (len(livelli) - j) % 2 else 1          # …+2, +1, +2, e il punto basso a +1
                    gradini.append((sposta(dove, gradi, passi * PASSO_FRA_WAYPOINT), z,
                                    Sosta(azioni=(pausa, "foto"), ferma=True, inclinazione=camera, **giu, **comune)))
                esito["gradini"] = livelli
            return [
                (dove, alta, Sosta(azioni=(f"camera:{_num(camera)}",) if camera is not None else (), ferma=True,
                                   capo=True, rilievo=agganciato, inclinazione=camera, **comune)),
                *gradini,
                (sposta(dove, gradi, PASSO_FRA_WAYPOINT), quota_azione,
                 Sosta(azioni=(pausa, "foto"), ferma=True, inclinazione=camera, **giu, **comune)),
                (sposta(dove, gradi, 2 * PASSO_FRA_WAYPOINT), alta,
                 Sosta(azioni=(f"camera:{_num(p.inclinazione)}",) if camera is not None else (), ferma=True, **comune)),
            ]
        # panoramica a foto e giro a video: un anello di waypoint col muso verso l'esterno
        video = tipo == "giro_video"
        voluta = sp.get("inclinazione")
        camera = float(voluta) if voluta is not None else (INCLINAZIONE_GIRO_VIDEO if video else INCLINAZIONE_PANORAMICA)
        if video:
            n, raggio = PUNTI_GIRO_VIDEO, RAGGIO_GIRO_VIDEO
        else:
            n = int(_limita(float(sp.get("scatti") or 8), 4, 16))
            raggio = max(1.5, 1.2 * PASSO_FRA_WAYPOINT / (2 * math.sin(math.pi / n)))
        out = [(dove, alta, Sosta(azioni=(f"camera:{_num(camera)}",), ferma=True, capo=True, rilievo=agganciato,
                                  inclinazione=camera, **comune))]
        prima = dove
        if bassa is not None:
            prima = sposta(dove, gradi, PASSO_FRA_WAYPOINT)
            out.append((prima, quota_azione, Sosta(ferma=True, inclinazione=camera, **giu, **comune)))
        centro = sposta(prima, gradi, PASSO_FRA_WAYPOINT + raggio)
        for k in range(n + 1 if video else n):
            angolo = gradi + 180.0 + 360.0 * (k % n) / n
            if video:
                azioni = ("video_inizio",) if k == 0 else ("video_fine",) if k == n else ()
                sosta = Sosta(azioni=azioni, direzione=_gradi_wpml(angolo), ferma=k in (0, n),
                              velocita=VELOCITA_GIRO_VIDEO, inclinazione=camera, **giu, **comune)
            else:
                sosta = Sosta(azioni=(pausa, "foto"), direzione=_gradi_wpml(angolo),
                              ferma=True, velocita=VELOCITA_GIRO_VIDEO, inclinazione=camera, **giu, **comune)
            out.append((sposta(centro, angolo, raggio), quota_azione, sosta))
        # si risale sopra il punto da cui si era scesi, e la camera torna com'era
        out.append((prima if bassa is not None else sposta(dove, gradi + 90.0, PASSO_FRA_WAYPOINT), alta,
                    Sosta(azioni=(f"camera:{_num(p.inclinazione)}",), ferma=True, **comune)))
        return out

    # ---- chi è agganciato a quale waypoint, e chi è libero
    agganciati: dict[int, list[dict]] = {}
    liberi: list[dict] = []
    for sp in validi:
        punto = (float(sp["punto"][0]), float(sp["punto"][1]))
        if sp.get("aggancio", True) or sp["tipo"] in ("video_inizio", "video_fine"):
            k = min(range(len(p.punti)), key=lambda i: distanza(p.punti[i], punto))
            agganciati.setdefault(k, []).append(sp)
        else:
            liberi.append(sp)

    punti: list[Punto] = []
    quote: list[float] = []
    soste: list[Optional[Sosta]] = []

    def aggiungi(voci: list[tuple[Punto, float, Optional[Sosta]]]) -> None:
        for q, z, s_ in voci:
            punti.append(q)
            quote.append(round(z, 1))
            soste.append(s_)

    for i, q in enumerate(p.punti):
        qui = agganciati.get(i)
        if not qui:
            aggiungi([(q, p.quota_del_punto(i), None)])
            continue
        gradi = (rotta_gradi(q, p.punti[i + 1]) if i + 1 < len(p.punti)
                 else rotta_gradi(p.punti[i - 1], q) if i > 0 else 0.0)
        for n_, sp in enumerate(qui):
            # più punti speciali sullo stesso waypoint: il primo è il waypoint, gli altri poco più avanti
            dove = q if n_ == 0 else sposta(q, gradi, 4.0 * n_ + RAGGIO_GIRO_VIDEO * 2 * n_)
            esito = {"id": sp.get("id"), "nome": sp.get("nome"), "tipo": sp["tipo"], "waypoint": i,
                     "quota": p.quota_del_punto(i), "quotaBassa": None, "dalSuolo": None, "avvisi": []}
            aggiungi(waypoint_dello_speciale(sp, dove, gradi, p.quota_del_punto(i), n_ == 0, esito))
            esiti.append(esito)

    # ---- i punti liberi, alla fine, dal più vicino
    da_fare = list(liberi)
    while da_fare:
        ultimo = punti[-1]
        sp = min(da_fare, key=lambda x: distanza(ultimo, (float(x["punto"][0]), float(x["punto"][1]))))
        da_fare.remove(sp)
        meta = (float(sp["punto"][0]), float(sp["punto"][1]))
        gradi = rotta_gradi(ultimo, meta) if distanza(ultimo, meta) > 0.5 else 0.0
        alta = crociera(meta)
        # sopra un terreno mosso il trasferimento segue il suolo anche lui, o fra due punti bassi
        # il drone taglierebbe dritto sopra (o dentro) quel che c'è in mezzo
        if p.segue_terreno and relativo:
            tratto = distanza(ultimo, meta)
            passi = int(tratto // PASSO_DI_TRASFERIMENTO)
            for k in range(1, passi):
                medio = interpola(ultimo, meta, k / passi)
                aggiungi([(medio, crociera(medio), None)])
        esito = {"id": sp.get("id"), "nome": sp.get("nome"), "tipo": sp["tipo"], "waypoint": None,
                 "quota": alta, "quotaBassa": None, "dalSuolo": None, "avvisi": []}
        # il punto giusto è quello dell'azione: ci si ferma un metro prima, così la discesa cade sul punto
        dove = sposta(meta, gradi + 180.0, PASSO_FRA_WAYPOINT) if sp["tipo"] == "foto" else meta
        aggiungi(waypoint_dello_speciale(sp, dove, gradi, alta, False, esito))
        esiti.append(esito)

    serve_la_quota = p.quote is not None or any(abs(z - p.quota) > 0.05 for z in quote)
    return replace(p, punti=punti, quote=quote if serve_la_quota else None, soste=soste,
                   quote_piane=serve_la_quota and p.quote is None, scatti_dichiarati=None), esiti


# ------------------------------------------------------------------ KMZ (WPML di DJI)

def _num(x: float) -> str:
    if abs(x - round(x)) < 1e-9:
        return str(int(round(x)))
    return f"{x:.6f}".rstrip("0").rstrip(".")


def _xml(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _mission_config(cam: Camera, velocita_trasferimento: float = 10.0) -> str:
    righe = ["    <wpml:missionConfig>",
             "      <wpml:flyToWaylineMode>safely</wpml:flyToWaylineMode>",
             "      <wpml:finishAction>goHome</wpml:finishAction>",
             "      <wpml:exitOnRCLost>executeLostAction</wpml:exitOnRCLost>",
             "      <wpml:executeRCLostAction>goBack</wpml:executeRCLostAction>"]
    if cam.enterprise:
        righe.append("      <wpml:takeOffSecurityHeight>20</wpml:takeOffSecurityHeight>")
    righe += [f"      <wpml:globalTransitionalSpeed>{_num(velocita_trasferimento)}</wpml:globalTransitionalSpeed>",
              "      <wpml:droneInfo>",
              f"        <wpml:droneEnumValue>{cam.codice_drone}</wpml:droneEnumValue>",
              f"        <wpml:droneSubEnumValue>{cam.sottocodice_drone}</wpml:droneSubEnumValue>",
              "      </wpml:droneInfo>"]
    if cam.enterprise and cam.payload is not None:
        righe += ["      <wpml:payloadInfo>",
                  f"        <wpml:payloadEnumValue>{cam.payload}</wpml:payloadEnumValue>",
                  "        <wpml:payloadSubEnumValue>0</wpml:payloadSubEnumValue>",
                  "        <wpml:payloadPositionIndex>0</wpml:payloadPositionIndex>",
                  "      </wpml:payloadInfo>"]
    righe.append("    </wpml:missionConfig>")
    return "\n".join(righe) + "\n"


def _svolta(p: Percorso, cam: Camera) -> tuple[bool, str, int]:
    """Alle svolte il drone si ferma (scatto a intervallo su strisciate dritte) o passa in curva.
    DJI Fly scrive sempre useStraightLine 0 e disegna storto chi scrive 1; agli Enterprise il
    tratto dritto si chiede."""
    ferma = p.modo == "intervallo" and p.poi is None
    modo = "toPointAndStopWithDiscontinuityCurvature" if ferma else "toPointAndPassWithContinuityCurvature"
    return ferma, modo, 1 if (ferma and cam.enterprise) else 0


def _muso(p: Percorso) -> tuple[str, str]:
    """Dove guarda il muso: lungo la rotta, o verso il punto di mira."""
    poi = f"{p.poi[0]:.8f},{p.poi[1]:.8f},0.000000" if p.poi else "0.000000,0.000000,0.000000"
    return ("towardPOI" if p.poi else "followWayline"), poi


def _intestazione() -> str:
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="{NS_KML}" xmlns:wpml="{NS_WPML}">\n  <Document>\n'


def template_kml(p: Percorso, cam: Camera, adesso_ms: int, autore: str = "Photo3D") -> str:
    """Il template della missione: configurazione, cartella del modello «waypoint» e gli stessi
    punti di waylines.wpml. DJI Fly vola da waylines.wpml ma ricostruisce la missione dal template
    quando la risalva sul telecomando o la sincronizza col cloud: col template senza punti la
    missione risalvata usciva scombinata (FlyPath, issue #13). Gli Enterprise vogliono anche i
    parametri globali che la specifica WPML mette nel template."""
    _, modo_svolta, dritto = _svolta(p, cam)
    heading, poi = _muso(p)
    globali = ""
    if cam.enterprise:
        globali = (f"      <wpml:globalWaypointTurnMode>{modo_svolta}</wpml:globalWaypointTurnMode>\n"
                   f"      <wpml:globalUseStraightLine>{dritto}</wpml:globalUseStraightLine>\n"
                   "      <wpml:globalWaypointHeadingParam>\n"
                   f"        <wpml:waypointHeadingMode>{heading}</wpml:waypointHeadingMode>\n"
                   "        <wpml:waypointHeadingAngle>0</wpml:waypointHeadingAngle>\n"
                   f"        <wpml:waypointPoiPoint>{poi}</wpml:waypointPoiPoint>\n"
                   "        <wpml:waypointHeadingPoiIndex>0</wpml:waypointHeadingPoiIndex>\n"
                   "      </wpml:globalWaypointHeadingParam>\n")
    return (_intestazione()
            + f"    <wpml:author>{_xml(autore)}</wpml:author>\n"
            f"    <wpml:createTime>{adesso_ms}</wpml:createTime>\n"
            f"    <wpml:updateTime>{adesso_ms}</wpml:updateTime>\n"
            + _mission_config(cam)
            + "    <Folder>\n"
            "      <wpml:templateType>waypoint</wpml:templateType>\n"
            "      <wpml:templateId>0</wpml:templateId>\n"
            "      <wpml:waylineCoordinateSysParam>\n"
            "        <wpml:coordinateMode>WGS84</wpml:coordinateMode>\n"
            "        <wpml:heightMode>relativeToStartPoint</wpml:heightMode>\n"
            "        <wpml:positioningType>GPS</wpml:positioningType>\n"
            "      </wpml:waylineCoordinateSysParam>\n"
            f"      <wpml:autoFlightSpeed>{_num(p.velocita_effettiva)}</wpml:autoFlightSpeed>\n"
            f"      <wpml:globalHeight>{_num(p.quota)}</wpml:globalHeight>\n"
            "      <wpml:caliFlightEnable>0</wpml:caliFlightEnable>\n"
            "      <wpml:gimbalPitchMode>usePointSetting</wpml:gimbalPitchMode>\n"
            + globali + _placemarks(p, cam, template=True)
            + "    </Folder>\n  </Document>\n</kml>\n")


def _gruppo(id_: int, indice: int, modo: str, azione: str) -> str:
    return ("        <wpml:actionGroup>\n"
            f"          <wpml:actionGroupId>{id_}</wpml:actionGroupId>\n"
            f"          <wpml:actionGroupStartIndex>{indice}</wpml:actionGroupStartIndex>\n"
            f"          <wpml:actionGroupEndIndex>{indice}</wpml:actionGroupEndIndex>\n"
            f"          <wpml:actionGroupMode>{modo}</wpml:actionGroupMode>\n"
            "          <wpml:actionTrigger>\n"
            "            <wpml:actionTriggerType>reachPoint</wpml:actionTriggerType>\n"
            "          </wpml:actionTrigger>\n" + azione + "        </wpml:actionGroup>\n")


def _azione(id_: int, funzione: str, parametri: str) -> str:
    return ("            <wpml:action>\n"
            f"              <wpml:actionId>{id_}</wpml:actionId>\n"
            f"              <wpml:actionActuatorFunc>{funzione}</wpml:actionActuatorFunc>\n"
            "              <wpml:actionActuatorFuncParam>\n" + parametri +
            "              </wpml:actionActuatorFuncParam>\n"
            "            </wpml:action>\n")


def _azione_camera(id_: int, gradi: float) -> str:
    return _azione(id_, "gimbalRotate",
                   "                <wpml:gimbalHeadingYawBase>aircraft</wpml:gimbalHeadingYawBase>\n"
                   "                <wpml:gimbalRotateMode>absoluteAngle</wpml:gimbalRotateMode>\n"
                   "                <wpml:gimbalPitchRotateEnable>1</wpml:gimbalPitchRotateEnable>\n"
                   f"                <wpml:gimbalPitchRotateAngle>{_num(gradi)}</wpml:gimbalPitchRotateAngle>\n"
                   "                <wpml:gimbalRollRotateEnable>0</wpml:gimbalRollRotateEnable>\n"
                   "                <wpml:gimbalRollRotateAngle>0</wpml:gimbalRollRotateAngle>\n"
                   "                <wpml:gimbalYawRotateEnable>0</wpml:gimbalYawRotateEnable>\n"
                   "                <wpml:gimbalYawRotateAngle>0</wpml:gimbalYawRotateAngle>\n"
                   "                <wpml:gimbalRotateTimeEnable>0</wpml:gimbalRotateTimeEnable>\n"
                   "                <wpml:gimbalRotateTime>0</wpml:gimbalRotateTime>\n"
                   "                <wpml:payloadPositionIndex>0</wpml:payloadPositionIndex>\n")


def _azione_della_sosta(id_: int, azione: str, extra: str) -> str:
    """Un'azione di un punto speciale nella forma del WPML; stringa vuota se non la si conosce."""
    carico = "                <wpml:payloadPositionIndex>0</wpml:payloadPositionIndex>\n"
    if azione == "foto":
        return _azione(id_, "takePhoto", carico + extra)
    if azione == "video_inizio":
        return _azione(id_, "startRecord", carico + extra)
    if azione == "video_fine":
        return _azione(id_, "stopRecord", carico)
    if azione.startswith("camera:"):
        return _azione_camera(id_, _numero_di(azione, -90.0))
    if azione.startswith("pausa:"):
        return _azione(id_, "hover", f"                <wpml:hoverTime>{_num(max(1.0, _numero_di(azione, 2.0)))}</wpml:hoverTime>\n")
    return ""


def _azioni_da_scrivere(sosta: Sosta, p: Percorso) -> list[str]:
    """Le azioni di una sosta come vanno nel file, che dipende da come si scatta.

    Scattando **per punto** la foto è un'azione del file, come su ogni altro waypoint. Scattando
    **a tempo** no: un «takePhoto» con la camera a intervallo farebbe partire una raffica, e per
    evitarlo bisognerebbe cambiare modo alla camera nell'istante giusto, che dal telefono non si
    conosce con quella precisione. Allora la foto la fa lo scatto a tempo stesso: il drone si ferma
    sul punto un intervallo abbondante, e almeno uno scatto cade lì. Vale anche col telecomando
    con lo schermo, dove lo scatto a tempo lo avvia il pilota.
    """
    intervallo = p.intervallo
    if not intervallo or "foto" not in sosta.azioni:
        return list(sosta.azioni)
    attesa = max([intervallo + 1.0] + [_numero_di(a, 0.0) for a in sosta.azioni if a.startswith("pausa:")])
    altre = [a for a in sosta.azioni if a != "foto" and not a.startswith("pausa:")]
    return altre + [f"pausa:{_num(attesa)}"]


def _placemarks(p: Percorso, cam: Camera, template: bool = False) -> str:
    """I Placemark dei waypoint, uguali nei due file del KMZ; nel template gli Enterprise vogliono
    anche la quota nella forma della specifica (height, ellipsoidHeight)."""
    v = p.velocita_effettiva
    modo_gruppo = "sequence" if cam.enterprise else "parallel"
    _, modo_svolta, dritto = _svolta(p, cam)
    heading, poi = _muso(p)
    out: list[str] = []
    gruppo = azione = 0
    suffisso = re.sub(r"[^A-Za-z0-9]", "", p.nome)[:8] or "P3D"
    extra = ("" if not cam.enterprise else
             f"                <wpml:fileSuffix>{_xml(suffisso)}</wpml:fileSuffix>\n"
             "                <wpml:useGlobalPayloadLensIndex>1</wpml:useGlobalPayloadLensIndex>\n")
    in_video = p.in_video
    for i, (lat, lon) in enumerate(p.punti):
        sosta = p.sosta(i)
        # un punto speciale può volere il muso fisso (le foto di una panoramica), fermarsi o no, e
        # andare piano: tutto il resto della rotta resta com'era
        v_punto = sosta.velocita if sosta and sosta.velocita else v
        if sosta and sosta.direzione is not None:
            heading_punto, angolo, angolo_acceso = "smoothTransition", _num(round(sosta.direzione, 1)), 1
        else:
            heading_punto, angolo, angolo_acceso = heading, "0", 0
        if sosta and sosta.ferma is not None:
            svolta_punto = ("toPointAndStopWithDiscontinuityCurvature" if sosta.ferma
                            else "toPointAndPassWithContinuityCurvature")
        else:
            svolta_punto = modo_svolta
        camera_punto = sosta.inclinazione if sosta and sosta.inclinazione is not None else p.inclinazione
        out.append("      <Placemark>\n        <Point>\n          <coordinates>\n"
                   f"            {lon:.8f},{lat:.8f}\n          </coordinates>\n        </Point>\n"
                   f"        <wpml:index>{i}</wpml:index>\n")
        if template and cam.enterprise:
            out.append(f"        <wpml:ellipsoidHeight>{_num(p.quota_del_punto(i))}</wpml:ellipsoidHeight>\n"
                       f"        <wpml:height>{_num(p.quota)}</wpml:height>\n"
                       "        <wpml:useGlobalHeight>0</wpml:useGlobalHeight>\n"
                       "        <wpml:useGlobalSpeed>0</wpml:useGlobalSpeed>\n"
                       "        <wpml:useGlobalHeadingParam>0</wpml:useGlobalHeadingParam>\n"
                       "        <wpml:useGlobalTurnParam>0</wpml:useGlobalTurnParam>\n")
        out.append(f"        <wpml:executeHeight>{_num(p.quota_del_punto(i))}</wpml:executeHeight>\n"
                   f"        <wpml:waypointSpeed>{_num(v_punto)}</wpml:waypointSpeed>\n"
                   "        <wpml:waypointHeadingParam>\n"
                   f"          <wpml:waypointHeadingMode>{heading_punto}</wpml:waypointHeadingMode>\n"
                   f"          <wpml:waypointHeadingAngle>{angolo}</wpml:waypointHeadingAngle>\n"
                   f"          <wpml:waypointPoiPoint>{poi}</wpml:waypointPoiPoint>\n"
                   f"          <wpml:waypointHeadingAngleEnable>{angolo_acceso}</wpml:waypointHeadingAngleEnable>\n"
                   "          <wpml:waypointHeadingPathMode>followBadArc</wpml:waypointHeadingPathMode>\n"
                   "          <wpml:waypointHeadingPoiIndex>0</wpml:waypointHeadingPoiIndex>\n"
                   "        </wpml:waypointHeadingParam>\n"
                   "        <wpml:waypointTurnParam>\n"
                   f"          <wpml:waypointTurnMode>{svolta_punto}</wpml:waypointTurnMode>\n"
                   "          <wpml:waypointTurnDampingDist>0</wpml:waypointTurnDampingDist>\n"
                   "        </wpml:waypointTurnParam>\n"
                   f"        <wpml:useStraightLine>{dritto}</wpml:useStraightLine>\n")
        if i == 0:
            gruppo += 1
            azione += 1
            out.append(_gruppo(gruppo, i, modo_gruppo, _azione_camera(azione, p.inclinazione)))
        if p.modo == "per_punto" and p.scatta_da_solo(i, in_video):
            gruppo += 1
            azione += 1
            out.append(_gruppo(gruppo, i, modo_gruppo, _azione_della_sosta(azione, "foto", extra)))
        if sosta and sosta.azioni:
            # le azioni del punto speciale stanno in un gruppo solo, nell'ordine in cui sono scritte
            scritte = []
            for a in _azioni_da_scrivere(sosta, p):
                testo = _azione_della_sosta(azione + 1, a, extra)
                if testo:
                    azione += 1
                    scritte.append(testo)
            if scritte:
                gruppo += 1
                out.append(_gruppo(gruppo, i, modo_gruppo, "".join(scritte)))
        out.append("        <wpml:waypointGimbalHeadingParam>\n"
                   f"          <wpml:waypointGimbalPitchAngle>{_num(camera_punto)}</wpml:waypointGimbalPitchAngle>\n"
                   "          <wpml:waypointGimbalYawAngle>0</wpml:waypointGimbalYawAngle>\n"
                   "        </wpml:waypointGimbalHeadingParam>\n      </Placemark>\n")
    return "".join(out)


def waylines_wpml(p: Percorso, cam: Camera) -> str:
    """I punti da volare, come li scrive DJI Fly."""
    return (_intestazione() + _mission_config(cam)
            + "    <Folder>\n      <wpml:templateId>0</wpml:templateId>\n"
            "      <wpml:executeHeightMode>relativeToStartPoint</wpml:executeHeightMode>\n"
            "      <wpml:waylineId>0</wpml:waylineId>\n"
            f"      <wpml:distance>{_num(p.lunghezza)}</wpml:distance>\n"
            f"      <wpml:duration>{_num(p.minuti() * 60)}</wpml:duration>\n"
            f"      <wpml:autoFlightSpeed>{_num(p.velocita_effettiva)}</wpml:autoFlightSpeed>\n"
            + _placemarks(p, cam) + "    </Folder>\n  </Document>\n</kml>\n")


def kmz(p: Percorso, cam: Camera, adesso_ms: Optional[int] = None) -> bytes:
    """Il KMZ di DJI: template.kml con configurazione e punti, waylines.wpml con i punti da volare,
    come li scrive DJI Fly."""
    adesso_ms = adesso_ms if adesso_ms is not None else int(datetime.now(timezone.utc).timestamp() * 1000)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("wpmz/template.kml", template_kml(p, cam, adesso_ms))
        z.writestr("wpmz/waylines.wpml", waylines_wpml(p, cam))
    return buffer.getvalue()


# ------------------------------------------------------------------ KML e GeoJSON per il GIS

def _descrizione(p: Percorso) -> str:
    """La riga che l'app Android sa rileggere: quota, camera, scatti, minuti, velocità, intervallo."""
    coda = f", scatto ogni {_num(p.intervallo)} s" if p.intervallo else ", uno scatto per punto"
    if p.segue_terreno:
        coda += f", segue il terreno da {_num(min(p.quote))} a {_num(max(p.quote))} m"
    quanti = len({s_.speciale for s_ in p.soste or [] if s_})
    if quanti:
        coda += f", {quanti} punti speciali"
    if p.poi:
        coda += f", mira {p.poi[0]:.7f},{p.poi[1]:.7f}"
    return (f"quota {_num(p.quota)} m, camera {_num(p.inclinazione)} gradi, {p.scatti()} scatti, "
            f"{p.minuti():.0f} min, velocita {_num(p.velocita_effettiva)} m/s{coda}")


# Il nome con cui il terreno del piano viaggia dentro il KML: Google Earth e QGIS lo ignorano,
# l'app Android lo cerca per riportare le quote al punto in cui il drone decolla davvero.
DATO_TERRENO = "photo3d:terreno"
# E quello dei punti speciali di una rotta: che cosa fa il drone su quali waypoint.
DATO_SOSTE = "photo3d:soste"


def kml(percorsi: list[Percorso], titolo: str, decolli: Optional[list[tuple[str, Punto]]] = None,
        terreno: Optional[dict] = None) -> str:
    """Le rotte del piano, e i punti di decollo se ci sono: sul campo si vede dove mettersi."""
    out = ['<?xml version="1.0" encoding="UTF-8"?>\n',
           f'<kml xmlns="{NS_KML}"><Document><name>{_xml(titolo)}</name>\n']
    if terreno:
        out.append(f'<ExtendedData><Data name="{DATO_TERRENO}"><value>'
                   f'{_xml(json.dumps(terreno, separators=(",", ":")))}</value></Data></ExtendedData>\n')
    for nome, (lat, lon) in decolli or []:
        out.append(f"<Placemark><name>{_xml(nome)}</name><description>decollo</description>"
                   f"<Point><coordinates>{lon:.7f},{lat:.7f},0</coordinates></Point></Placemark>\n")
    for p in percorsi:
        coord = " ".join(f"{lon:.7f},{lat:.7f},{_num(p.quota_del_punto(i))}" for i, (lat, lon) in enumerate(p.punti))
        soste = [s_.json(i) for i, s_ in enumerate(p.soste or []) if s_]
        dati = (f'<ExtendedData><Data name="{DATO_SOSTE}"><value>'
                f'{_xml(json.dumps(soste, separators=(",", ":")))}</value></Data></ExtendedData>\n' if soste else "")
        out.append(f"<Placemark><name>{_xml(p.nome)}</name><description>{_xml(_descrizione(p))}</description>\n"
                   + dati +
                   "<LineString><altitudeMode>relativeToGround</altitudeMode><tessellate>1</tessellate>"
                   f"<coordinates>{coord} </coordinates></LineString></Placemark>\n")
        if p.poi:
            out.append(f"<Placemark><name>{_xml(p.nome)} - centro</name><Point><coordinates>"
                       f"{p.poi[1]:.7f},{p.poi[0]:.7f},0</coordinates></Point></Placemark>\n")
    out.append("</Document></kml>\n")
    return "".join(out)


def geojson(percorsi: list[Percorso], cam: Camera, alta: bool, aree: Optional[list[list[Punto]]] = None) -> str:
    features = []
    for p in percorsi:
        features.append({"type": "Feature",
                         "properties": {"blocco": p.nome, "quota_m": p.quota, "camera_gradi": p.inclinazione,
                                        "gsd_cm": round(cam.gsd_cm(p.quota, alta), 2), "scatti": p.scatti(),
                                        "minuti": round(p.minuti(), 1), "velocita_ms": round(p.velocita_effettiva, 2),
                                        "intervallo_s": p.intervallo, "passo_m": round(p.passo_effettivo, 1),
                                        "modo": p.modo,
                                        **({"segue_terreno": True, "quote_m": p.quote} if p.quote else {}),
                                        **({"mira": [round(p.poi[0], 7), round(p.poi[1], 7)]} if p.poi else {})},
                         "geometry": {"type": "LineString",
                                      "coordinates": [[round(lon, 7), round(lat, 7), p.quota_del_punto(i)]
                                                      for i, (lat, lon) in enumerate(p.punti)]}})
        if p.poi:
            features.append({"type": "Feature", "properties": {"blocco": p.nome, "ruolo": "centro"},
                             "geometry": {"type": "Point", "coordinates": [round(p.poi[1], 7), round(p.poi[0], 7)]}})
    for k, area in enumerate(aree or []):
        anello_ = [[round(lon, 7), round(lat, 7)] for lat, lon in area]
        if anello_ and anello_[0] != anello_[-1]:
            anello_.append(anello_[0])
        features.append({"type": "Feature", "properties": {"ruolo": "area", "indice": k},
                         "geometry": {"type": "Polygon", "coordinates": [anello_]}})
    return json.dumps({"type": "FeatureCollection", "features": features}, ensure_ascii=False, indent=1)


# ------------------------------------------------------------------ import da file

@dataclass
class Importato:
    percorsi: list[Percorso]
    aree: list[list[Punto]]


def _numero_dopo(testo: str, parola: str, prima: bool = False) -> Optional[float]:
    r = (re.compile(rf"(-?\d+(?:[.,]\d+)?)\s*{parola}", re.I) if prima
         else re.compile(rf"{parola}\w*\s*:?\s*(-?\d+(?:[.,]\d+)?)", re.I))
    m = r.search(testo)
    return float(m.group(1).replace(",", ".")) if m else None


def _coordinate(testo: str) -> list[tuple[Punto, Optional[float]]]:
    letti = []
    for terna in testo.split():
        c = terna.split(",")
        try:
            lon, lat = float(c[0]), float(c[1])
        except (ValueError, IndexError):
            continue
        quota = None
        if len(c) > 2:
            try:
                quota = float(c[2])
            except ValueError:
                quota = None
        letti.append(((lat, lon), quota))
    return letti


def _senza_chiusura(anello_: list[Punto]) -> list[Punto]:
    return anello_[:-1] if len(anello_) > 3 and distanza(anello_[0], anello_[-1]) < 0.5 else anello_


def _mira(testo: str) -> Optional[Punto]:
    """«mira 35.8277000,36.9588000» nella descrizione: dove guarda la camera."""
    m = re.search(r"mira\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)", testo, re.I)
    return (float(m.group(1)), float(m.group(2))) if m else None


# Il KML scritto da noi lo dice a parole quando il volo segue il terreno: è quel che distingue
# «quote tutte uguali perché il terreno è piatto» da «quota unica perché il volo è piano».
SEGNO_TERRENO = "segue il terreno"


def _quote_per_punto(quote: list[Optional[float]], punti: list[Punto],
                     dichiarato: bool = False) -> Optional[list[float]]:
    """Le quote lette punto per punto: valgono se ci sono tutte, e se il file dice che il volo
    segue il terreno oppure se cambiano abbastanza da non poter essere una quota unica.

    Senza il «dichiarato», un volo che segue il terreno su una piana tornava indietro come volo a
    quota fissa — vero nei numeri, ma sullo schermo diceva la cosa sbagliata (campo, 2026-09-18).
    """
    if len(quote) != len(punti) or any(q is None or q <= 0.5 for q in quote):
        return None
    valori = [float(q) for q in quote]
    return valori if dichiarato or max(valori) - min(valori) > 2.0 else None


def _costruisci(nome: str, punti: list[Punto], quota: float, inclinazione: Optional[float],
                velocita: Optional[float], scatti: Optional[int], cam: Camera, avanti: float, alta: bool,
                mira: Optional[Punto] = None, quote: Optional[list[float]] = None,
                soste: Optional[list[Optional[Sosta]]] = None, quote_piane: bool = False) -> Percorso:
    # una traccia chiusa è un anello, anche disegnato a mano con pochi vertici: si guarda il centro
    chiuso = len(punti) >= 4 and distanza(punti[0], punti[-1]) < 3.0 and not soste
    anello_ = punti[:-1] if chiuso else punti
    # con una quota per punto la rotta non si semplifica: togliere un punto toglierebbe la sua quota
    # (e con i punti speciali toglierebbe i waypoint che li fanno)
    tenuti = punti if quote or soste else semplifica(punti, 1.0)
    return Percorso(nome=nome, punti=tenuti, quota=quota, quote=quote, soste=soste, quote_piane=quote_piane,
                    inclinazione=inclinazione if inclinazione is not None else -90.0,
                    velocita=velocita if velocita is not None else 5.0,
                    passo_foto=cam.impronta_corta(quota) * (1 - avanti), modo="intervallo",
                    poi=mira or (centroide(anello_) if chiuso else None),
                    intervallo_minimo=cam.intervallo_minimo(alta), scatti_dichiarati=scatti)


def _soste_lette(pm: ET.Element, quanti: int) -> Optional[list[Optional[Sosta]]]:
    """I punti speciali che la rotta si porta dietro nel KML; niente se non tornano coi punti."""
    for dato in _figli(pm, "Data"):
        if dato.get("name") != DATO_SOSTE:
            continue
        try:
            voci = json.loads(_testo(dato, "value") or "[]")
        except ValueError:
            return None
        soste: list[Optional[Sosta]] = [None] * quanti
        for v in voci if isinstance(voci, list) else []:
            i = v.get("i") if isinstance(v, dict) else None
            if not isinstance(i, int) or not 0 <= i < quanti:
                return None                     # il file è di un'altra rotta: meglio niente che a caso
            soste[i] = Sosta.da_json(v)
        return soste if any(soste) else None
    return None


def _locale(el: ET.Element) -> str:
    return el.tag.rsplit("}", 1)[-1]


def _figli(el: ET.Element, nome: str) -> list[ET.Element]:
    return [e for e in el.iter() if _locale(e) == nome]


def _testo(el: ET.Element, nome: str) -> Optional[str]:
    for e in el.iter():
        if _locale(e) == nome and e.text:
            return e.text.strip()
    return None


def leggi_kml(nome: str, testo: str, cam: Camera, avanti: float = 0.8, alta: bool = False,
              quota_se_manca: float = 50.0) -> Importato:
    radice = ET.fromstring(testo)
    percorsi, aree = [], []
    for k, pm in enumerate(_figli(radice, "Placemark")):
        nome_voce = _testo(pm, "name") or f"{nome} {k + 1}"
        descrizione = _testo(pm, "description") or ""
        for linea in _figli(pm, "LineString"):
            coord = _testo(linea, "coordinates")
            letti = _coordinate(coord) if coord else []
            if len(letti) < 2:
                continue
            punti_letti = [p for p, _ in letti]
            dichiarato = SEGNO_TERRENO in descrizione.lower()
            per_punto = _quote_per_punto([q for _, q in letti], punti_letti, dichiarato)
            soste = _soste_lette(pm, len(punti_letti))
            quote = sorted(q for _, q in letti if q is not None and q > 0.5)
            quota = _numero_dopo(descrizione, "quota") or (quote[len(quote) // 2] if quote else quota_se_manca)
            scatti = _numero_dopo(descrizione, "scatti", prima=True)
            percorsi.append(_costruisci(nome_voce, punti_letti, quota,
                                        _numero_dopo(descrizione, "camera"), _numero_dopo(descrizione, "velocit"),
                                        int(round(scatti)) if scatti else None, cam, avanti, alta,
                                        mira=_mira(descrizione), quote=per_punto, soste=soste,
                                        quote_piane=per_punto is not None and soste is not None and not dichiarato))
        for poligono in _figli(pm, "Polygon"):
            esterno = (_figli(poligono, "outerBoundaryIs") or [poligono])[0]
            coord = _testo(esterno, "coordinates")
            punti = [p for p, _ in _coordinate(coord)] if coord else []
            if len(punti) >= 3:
                aree.append(_senza_chiusura(punti))
    return Importato(percorsi, aree)


def _piu_comune(valori: list):
    """Il valore della rotta: quello che hanno quasi tutti i waypoint."""
    noti = [v for v in valori if v is not None]
    return max(set(noti), key=noti.count) if noti else None


def _soste_dal_wpml(placemark: list[dict], punti: list[Punto], quote: list[float],
                    con_scatto: bool) -> tuple[Optional[list[Optional[Sosta]]], bool]:
    """Ricostruisce i punti speciali da un KMZ di DJI, e dice se le quote per punto sono «piane».

    Un KMZ scritto da noi con dei punti speciali, riletto, perdeva le azioni ma teneva i waypoint
    bassi: nessuno sapeva più che da lì non si parte e non si riprende, e le quote sembravano un
    volo che segue il terreno (trovato con un giro di TypeSafe sui lettori, 2026-09-20). Nel file
    c'è tutto quel che serve: le azioni, il muso fisso, la svolta, la velocità e la camera di ogni
    waypoint. Quel che non si può sapere (il nome del punto, se la quota era «dal suolo») resta vuoto.
    """
    n = len(punti)
    if n < 2 or len(placemark) != n:
        return None, False
    # I valori «della rotta» si leggono sui waypoint qualunque: quelli senza azioni proprie e senza muso
    # fisso. Contarli su tutti sbaglia appena c'è un giro a video, che da solo ne mette tredici.
    def qualunque(m: dict) -> bool:
        return m["direzione"] is None and not m["azioni"]
    normali = [m for m in placemark[1:] if qualunque(m)] or placemark
    velocita_rotta = _piu_comune([m["velocita"] for m in normali])
    # la camera della rotta è quella messa al primo waypoint, che il file scrive sempre
    prima = next((v for f, v in placemark[0]["azioni"] if f == "gimbalRotate" and v is not None), None)
    camera_rotta = prima if prima is not None else _piu_comune([m["camera"] for m in normali])
    soste: list[Optional[Sosta]] = [None] * n

    def sosta_di(m: dict) -> Sosta:
        """La sosta di un waypoint, da quel che il file dice di lui."""
        return Sosta(azioni=m.get("lette", ()), direzione=m["direzione"], rilievo=bool(m.get("fotoDelRilievo")),
                     ferma=None if m["svolta"] is None else m["svolta"] == "toPointAndStopWithDiscontinuityCurvature",
                     velocita=m["velocita"] if m["velocita"] != velocita_rotta else None,
                     inclinazione=m["camera"] if m["camera"] is not None and camera_rotta is not None
                     and abs(m["camera"] - camera_rotta) > 0.5 else None)

    for i, m in enumerate(placemark):
        azioni = []
        for funzione, valore in m["azioni"]:
            if funzione == "gimbalRotate":
                if i == 0 and not azioni:
                    continue                          # la camera messa a posto al primo punto: non è un punto speciale
                azioni.append(f"camera:{_num(valore if valore is not None else -90.0)}")
            elif funzione == "hover":
                # scattando a tempo la foto di un punto speciale è scritta come sola sosta
                azioni += ["pausa:2", "foto"] if not con_scatto else [f"pausa:{_num(valore or 2.0)}"]
            elif funzione == "takePhoto":
                azioni.append("foto")
            elif funzione == "startRecord":
                azioni.append("video_inizio")
            elif funzione == "stopRecord":
                azioni.append("video_fine")
        if len(azioni) > 1:
            azioni = list(dict.fromkeys(azioni))       # «pausa, foto» e poi «foto»: una volta sola
        m["lette"] = tuple(azioni)
        if azioni or m["direzione"] is not None:
            soste[i] = sosta_di(m)
    # I waypoint bassi: più giù dell'ultimo waypoint a quota di crociera, e o sono già speciali o
    # gli stanno a due passi (una discesa). Due waypoint qualunque lontani fra loro e a quote
    # diverse sono un volo che segue il terreno, non una discesa.
    alto = 0
    for i in range(1, n):
        giu = quote[i] <= quote[alto] - 2.0
        if giu and (soste[i] is not None or distanza(punti[i], punti[alto]) <= 3.0):
            soste[i] = replace(soste[i] or sosta_di(placemark[i]), bassa=True)
        else:
            alto = i
    if not any(soste):
        return None, False
    # ogni gruppo di waypoint speciali comincia dal waypoint qualunque che lo precede da vicino:
    # è quello a quota di crociera da cui si può ripartire
    i = 0
    while i < n:
        if soste[i] is None:
            i += 1
            continue
        capo = i
        if i > 0 and soste[i - 1] is None and distanza(punti[i - 1], punti[i]) <= 3.0:
            capo = i - 1
            soste[capo] = Sosta(ferma=True, rilievo=True)
        soste[capo] = replace(soste[capo], capo=True)
        while i < n and soste[i] is not None:
            i += 1
    del_rilievo = [quote[k] for k in range(n) if soste[k] is None]
    piane = bool(del_rilievo) and max(del_rilievo) - min(del_rilievo) <= 2.0
    return soste, piane


def leggi_wpml(nome: str, testo: str, cam: Camera, avanti: float = 0.8, alta: bool = False) -> Importato:
    radice = ET.fromstring(testo)
    punti, quote = [], []
    placemark: list[dict] = []
    velocita = _testo(radice, "autoFlightSpeed")
    poi = inclinazione = None
    con_scatto = False
    for pm in _figli(radice, "Placemark"):
        coord = _testo(pm, "coordinates")
        letti = _coordinate(coord) if coord else []
        if not letti:
            continue
        punti.append(letti[0][0])
        q = _testo(pm, "executeHeight")
        if q:
            quote.append(float(q))
        if velocita is None:
            velocita = _testo(pm, "waypointSpeed")
        if poi is None and _testo(pm, "waypointHeadingMode") == "towardPOI":
            c = (_testo(pm, "waypointPoiPoint") or "").split(",")
            try:
                lat, lon = float(c[0]), float(c[1])
                if abs(lat) > 1e-6 or abs(lon) > 1e-6:
                    poi = (lat, lon)
            except (ValueError, IndexError):
                pass
        if inclinazione is None:
            t = _testo(pm, "gimbalPitchRotateAngle") or _testo(pm, "waypointGimbalPitchAngle")
            inclinazione = float(t) if t else None
        if any(e.text and e.text.strip() == "takePhoto" for e in _figli(pm, "actionActuatorFunc")):
            con_scatto = True

        def numero(etichetta: str, dentro=pm) -> Optional[float]:
            t = _testo(dentro, etichetta)
            try:
                return float(t) if t else None
            except ValueError:
                return None
        azioni, foto_del_rilievo = [], False
        for gruppo in _figli(pm, "actionGroup"):
            del_gruppo = []
            for azione in _figli(gruppo, "action"):
                funzione = _testo(azione, "actionActuatorFunc") or ""
                del_gruppo.append((funzione, numero("gimbalPitchRotateAngle", azione) if funzione == "gimbalRotate"
                                   else numero("hoverTime", azione) if funzione == "hover" else None))
            if [f_ for f_, _ in del_gruppo] == ["takePhoto"]:
                foto_del_rilievo = True          # un gruppo con la sola foto: è quella del rilievo, scattando per punto
            else:
                azioni += del_gruppo
        placemark.append({"azioni": azioni, "fotoDelRilievo": foto_del_rilievo, "svolta": _testo(pm, "waypointTurnMode"), "velocita": numero("waypointSpeed"),
                          "camera": numero("waypointGimbalPitchAngle"),
                          "direzione": numero("waypointHeadingAngle") if _testo(pm, "waypointHeadingAngleEnable") == "1" else None})
    if len(punti) < 2:
        return Importato([], [])
    soste, piane = _soste_dal_wpml(placemark, punti, quote, con_scatto) if len(quote) == len(punti) else (None, False)
    per_punto = _quote_per_punto(quote, punti)
    if soste:
        # la quota del volo è quella dei waypoint qualunque, non la mediana che le discese tirano giù
        qualunque = sorted(q for q, s_ in zip(quote, soste) if s_ is None) or sorted(quote)
        quota = qualunque[len(qualunque) // 2]
        velocita = str(velocita or _piu_comune([m["velocita"] for m in placemark]) or 5.0)   # l'intestazione dice quella della rotta
        return Importato([Percorso(nome=nome, punti=punti, quota=quota, quote=per_punto, soste=soste,
                                   quote_piane=piane and per_punto is not None,
                                   inclinazione=inclinazione if inclinazione is not None else -90.0,
                                   velocita=float(velocita), passo_foto=cam.impronta_corta(quota) * (1 - avanti),
                                   modo="per_punto" if con_scatto else "intervallo", poi=poi,
                                   intervallo_minimo=cam.intervallo_minimo(alta))], [])
    quota = sorted(quote)[len(quote) // 2] if quote else 50.0
    return Importato([Percorso(nome=nome, punti=punti, quota=quota, quote=per_punto,
                               inclinazione=inclinazione if inclinazione is not None else -90.0,
                               velocita=float(velocita) if velocita else 5.0,
                               passo_foto=cam.impronta_corta(quota) * (1 - avanti),
                               modo="per_punto" if con_scatto else "intervallo", poi=poi,
                               intervallo_minimo=cam.intervallo_minimo(alta))], [])


def leggi_geojson(nome: str, testo: str, cam: Camera, avanti: float = 0.8, alta: bool = False,
                  quota_se_manca: float = 50.0) -> Importato:
    radice = json.loads(testo)
    tipo = radice.get("type")
    if tipo == "FeatureCollection":
        geometrie = [(f.get("geometry") or {}, f.get("properties") or {}) for f in radice.get("features", [])]
    elif tipo == "Feature":
        geometrie = [(radice.get("geometry") or {}, radice.get("properties") or {})]
    else:
        geometrie = [(radice, {})]
    percorsi, aree = [], []

    def num(prop: dict, *chiavi: str) -> Optional[float]:
        for c in chiavi:
            v = prop.get(c)
            if isinstance(v, (int, float)):
                return float(v)
        return None

    def punti_di(coord: list) -> list[tuple[Punto, Optional[float]]]:
        return [((c[1], c[0]), (float(c[2]) if len(c) > 2 else None)) for c in coord if len(c) >= 2]

    for k, (g, prop) in enumerate(geometrie):
        nome_voce = next((prop[c] for c in ("blocco", "name", "nome", "Name") if prop.get(c)), f"{nome} {k + 1}")
        quota_prop = num(prop, "quota_m", "quota", "altitude", "height")
        inclinazione = num(prop, "camera_gradi", "gimbal", "inclinazione", "pitch")
        velocita = num(prop, "velocita_ms", "velocita", "speed")
        scatti = num(prop, "scatti", "photos")
        mira_prop = prop.get("mira")
        mira = (float(mira_prop[0]), float(mira_prop[1])) if isinstance(mira_prop, list) and len(mira_prop) == 2 else None

        def linea(coord: list, suffisso: str = "") -> None:
            letti = punti_di(coord)
            if len(letti) < 2:
                return
            quote = sorted(q for _, q in letti if q is not None and q > 0.5)
            quota = quota_prop or (quote[len(quote) // 2] if quote else quota_se_manca)
            percorsi.append(_costruisci(str(nome_voce) + suffisso, [p for p, _ in letti], quota, inclinazione,
                                        velocita, int(round(scatti)) if scatti else None, cam, avanti, alta, mira=mira))

        t = g.get("type")
        if t == "LineString":
            linea(g.get("coordinates", []))
        elif t == "MultiLineString":
            parti = g.get("coordinates", [])
            for i, parte in enumerate(parti):
                linea(parte, f" {i + 1}" if len(parti) > 1 else "")
        elif t == "Polygon":
            anelli = g.get("coordinates", [])
            if anelli:
                punti = [p for p, _ in punti_di(anelli[0])]
                if len(punti) >= 3:
                    aree.append(_senza_chiusura(punti))
        elif t == "MultiPolygon":
            for poligono in g.get("coordinates", []):
                if poligono:
                    punti = [p for p, _ in punti_di(poligono[0])]
                    if len(punti) >= 3:
                        aree.append(_senza_chiusura(punti))
    return Importato(percorsi, aree)


def leggi_file(nome_file: str, dati: bytes, cam: Camera, avanti: float = 0.8, alta: bool = False,
               quota_se_manca: float = 50.0) -> Importato:
    """Riconosce dal contenuto: zip (KMZ di DJI o KML compresso), JSON (GeoJSON), altrimenti KML."""
    nome = Path(nome_file).stem or "piano"
    if dati[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(dati)) as z:
            nomi = z.namelist()
            wpml = next((n for n in nomi if n.endswith("waylines.wpml")), None)
            if wpml:
                return leggi_wpml(nome, z.read(wpml).decode("utf-8"), cam, avanti, alta)
            kml_ = next((n for n in nomi if n.endswith(".kml")), None)
            if not kml_:
                return Importato([], [])
            return leggi_kml(nome, z.read(kml_).decode("utf-8"), cam, avanti, alta, quota_se_manca)
    testo = dati.decode("utf-8", errors="replace")
    primo = testo.lstrip()[:1]
    if primo in ("{", "["):
        return leggi_geojson(nome, testo, cam, avanti, alta, quota_se_manca)
    return leggi_kml(nome, testo, cam, avanti, alta, quota_se_manca)


# ------------------------------------------------------------------ il piano intero (blocchi)

def percorso_da_blocco(b: dict, piano: dict) -> tuple[Percorso, list[Punto]]:
    """Da un blocco del piano (griglia, anello o percorso dato) al percorso da volare e al suo perimetro."""
    cam = camera(piano.get("camera", "mini4pro"))
    alta = bool(b.get("alta", piano.get("alta", False)))
    tipo = b.get("tipo", "griglia")
    quota = float(b.get("quota", 50))
    avanti = float(b.get("avanti", 80)) / 100
    lato = float(b.get("lato", 65)) / 100
    modo = "per_punto" if b.get("modo") == "per_punto" else "intervallo"
    passo = cam.impronta_corta(quota) * (1 - avanti)
    comuni = dict(quota=quota, inclinazione=float(b.get("inclinazione", -90)), velocita=float(b.get("velocita", 5)),
                  passo_foto=passo, modo=modo, intervallo_minimo=cam.intervallo_minimo(alta))
    nome = b.get("nome") or tipo

    def con_quote(p: "Percorso") -> "Percorso":
        """Le quote per punto valgono solo se sono tante quanti i punti: se il blocco è cambiato
        dopo averle calcolate si torna alla quota unica, invece di volare quote sbagliate."""
        q = b.get("quote")
        if not q or len(q) != len(p.punti):
            return p
        return replace(p, quote=[float(x) for x in q])

    if tipo == "griglia":
        area = [tuple(p) for p in b.get("area", [])]
        scatti = griglia(area, quota, avanti, lato, cam, float(b.get("orientamento", 0)))
        punti = scatti if modo == "per_punto" else semplifica(scatti, 1.0)
        return con_quote(Percorso(nome, punti, scatti_dichiarati=len(scatti), **comuni)), area
    if tipo == "anello":
        centro = tuple(b.get("centro") or (0.0, 0.0))
        raggio = float(b.get("raggio", 100))
        vertici = anello(centro, raggio, int(b.get("vertici", 36)))
        punti = densifica(vertici, passo) if modo == "per_punto" else vertici
        return con_quote(Percorso(nome, punti, poi=centro, **comuni)), []
    # percorso dato punto per punto (importato o disegnato a mano): una strada se aperto, un
    # anello sul contorno del tell se chiuso; la camera guarda la mira, o il centro, o avanti
    punti = [tuple(p) for p in b.get("punti", [])]
    if b.get("chiuso") and len(punti) >= 3 and distanza(punti[0], punti[-1]) > 0.5:
        punti = punti + [punti[0]]
    poi = tuple(b["poi"]) if b.get("poi") else None
    if poi is None and b.get("versoCentro") and len(punti) >= 3:
        poi = centroide(punti[:-1] if len(punti) > 3 and distanza(punti[0], punti[-1]) < 0.5 else punti)
    if modo == "per_punto":
        punti = densifica(punti, passo)
    return con_quote(Percorso(nome, punti, poi=poi, **comuni)), []


def _terreno_per_gli_speciali(piano: dict):
    g = piano.get("terreno")
    suolo = suolo_della_griglia(g)
    return (suolo, float(g["suoloRiferimento"])) if suolo and g.get("suoloRiferimento") is not None else (None, None)


def percorso_volato(b: dict, piano: dict) -> tuple[Percorso, list[Punto]]:
    """Il percorso che il drone vola davvero: quello del blocco, coi suoi punti speciali dentro."""
    p, perimetro = percorso_da_blocco(b, piano)
    if not b.get("speciali"):
        return p, perimetro
    return con_speciali(p, b["speciali"], *_terreno_per_gli_speciali(piano))[0], perimetro


def esiti_degli_speciali(b: dict, piano: dict) -> list[dict]:
    """Che cosa è venuto fuori da ogni punto speciale: a che waypoint, a che quota, con che avvisi."""
    if not b.get("speciali"):
        return []
    p, _ = percorso_da_blocco(b, piano)
    return con_speciali(p, b["speciali"], *_terreno_per_gli_speciali(piano))[1]


def speciali_che_vogliono_il_suolo(piano: dict) -> bool:
    """C'è una discesa da fare e il piano non si porta dietro il terreno? Allora va misurato: per i
    «metri dal suolo» è indispensabile, per i «metri sul decollo» è il controllo che non si tocchi."""
    return any((sp.get("discesa") or {}).get("modo") in ("decollo", "suolo")
               for b in piano.get("blocchi", []) if attivo(b) for sp in b.get("speciali") or [])


def attivo(b: dict) -> bool:
    """Un blocco si può spegnere senza toglierlo: resta nel piano ma non vola, non conta e non si esporta."""
    return b.get("attivo", True) is not False


def calcola(piano: dict) -> dict:
    """Tutti i numeri del piano, blocco per blocco e in totale (solo i blocchi accesi), per la pagina web."""
    cam = camera(piano.get("camera", "mini4pro"))
    alta = bool(piano.get("alta", False))
    minuti_batteria = float(piano.get("minutiBatteria", 18))
    blocchi = []
    for b in piano.get("blocchi", []):
        p, perimetro = percorso_volato(b, piano)
        voce = p.json(minuti_batteria, cam, bool(b.get("alta", alta)), b.get("tipo", "griglia"), perimetro)
        voce["attivo"] = attivo(b)
        voce["speciali"] = esiti_degli_speciali(b, piano)
        # i waypoint del rilievo, senza quelli aggiunti dai punti speciali: la pagina aggancia a questi
        rilievo = percorso_da_blocco(b, piano)[0].punti if b.get("speciali") else p.punti
        voce["puntiRilievo"] = [list(q) for q in rilievo] if b.get("speciali") else None
        voce["waypointRilievo"] = len(rilievo)        # le quote del terreno sono tante quanti QUESTI
        blocchi.append(voce)
    accesi = [x for x in blocchi if x["attivo"]]
    return {
        "camera": cam.json(),
        "blocchi": blocchi,
        "decolloLontanoM": (lambda d: None if d is None else round(d))(decollo_lontano(piano)),
        "totale": {"scatti": sum(x["scatti"] for x in accesi),
                   "minuti": round(sum(x["minuti"] for x in accesi), 1),
                   "batterie": round(sum(x["batterie"] for x in accesi), 1),
                   "km": round(sum(x["lunghezzaM"] for x in accesi) / 1000, 1),
                   "tratte": sum(len(x["tratte"]) for x in accesi),
                   "blocchi": len(accesi)},
    }


def blocchi_attivi(piano: dict) -> list[dict]:
    return [b for b in piano.get("blocchi", []) if attivo(b)]


def aree_attive(piano: dict) -> list[list[Punto]]:
    return [[tuple(p) for p in b.get("area", [])] for b in blocchi_attivi(piano) if b.get("tipo") == "griglia"]


def percorsi_del_piano(piano: dict, solo_attivi: bool = True) -> list[Percorso]:
    """I percorsi da volare: di regola solo i blocchi accesi, che sono quelli che escono nei file."""
    blocchi = blocchi_attivi(piano) if solo_attivi else piano.get("blocchi", [])
    return [percorso_volato(b, piano)[0] for b in blocchi]


def slug(nome: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", nome).strip("-").lower()
    return s[:40] or "piano"


@dataclass(frozen=True)
class TrattaDelPiano:
    """Una tratta da volare, col suo posto nel piano: il blocco di origine, la chiave con cui la
    pagina le assegna un decollo, il nome dei file che ne escono e il decollo (suo, o generale)."""
    indice_blocco: int
    chiave: str
    nome_file: str
    numero: int
    totale: int
    percorso: Percorso
    decollo: Optional[Punto] = None

    def json(self) -> dict:
        return {"chiave": self.chiave, "blocco": self.indice_blocco, "nome": self.nome_file, "numero": self.numero,
                "totale": self.totale, "punti": len(self.percorso.punti), "scatti": self.percorso.scatti(),
                "minuti": round(self.percorso.minuti(), 1), "decollo": list(self.decollo) if self.decollo else None}


def decollo_del_piano(piano: dict) -> Optional[Punto]:
    d = piano.get("decollo")
    return (float(d[0]), float(d[1])) if d else None


# Oltre questa distanza dal volo un punto di decollo non è un decollo: è rimasto lì da un altro piano.
DECOLLO_LONTANO_M = 2000.0


def distanza_del_decollo(piano: dict) -> Optional[float]:
    """Quanto dista il decollo dal punto più vicino del volo (i blocchi accesi); None se manca l'uno o l'altro."""
    decollo = decollo_del_piano(piano)
    if decollo is None:
        return None
    punti = [q for b in blocchi_attivi(piano) for q in percorso_da_blocco(b, piano)[0].punti]
    return min(distanza(decollo, q) for q in punti) if punti else None


def decollo_lontano(piano: dict) -> Optional[float]:
    """I metri fra il decollo e il volo, se sono troppi per essere veri; altrimenti None.

    Disegnando un'area nuova senza premere «Nuovo» il decollo resta dov'era, magari in un'altra
    regione e fuori dallo schermo. Un volo che segue il terreno conta le sue quote da lì: con un
    decollo a 136 km e 500 m più in basso, ogni waypoint finiva al tetto di 500 m (campo, 2026-09-20).
    """
    d = distanza_del_decollo(piano)
    return d if d is not None and d > DECOLLO_LONTANO_M else None


# I limiti dentro cui restano le quote di un volo che segue il terreno.
QUOTA_MINIMA_VOLO = 10.0
QUOTA_MASSIMA_VOLO = 500.0      # il tetto tecnico: i 120 m di legge sono dal suolo, non dal decollo


def _riferito_al_suo_decollo(p: Percorso, piano: dict, chiave: str, decollo: Optional[Punto]) -> Percorso:
    """Le quote di una tratta che decolla da un punto suo, riportate a QUEL punto.

    Le quote per punto sono calcolate rispetto al decollo generale; il drone però le misura da dove
    decolla davvero. Se la tratta parte venti metri più in alto (la cima del tell) le sue quote
    vanno abbassate di venti, o volerebbe venti metri più su del voluto — e viceversa, più giù.
    """
    if not p.quote or decollo is None:
        return p
    generale = piano.get("quotaDecollo")
    voce = (piano.get("suoloDecolli") or {}).get(chiave)
    if generale is None or not voce or distanza(tuple(voce["punto"]), decollo) > 2.0:
        return p                       # suolo del decollo sconosciuto o spostato: meglio non toccare
    if p.punti and min(distanza(decollo, q) for q in p.punti) > DECOLLO_LONTANO_M:
        return p                       # un decollo a chilometri dalla tratta non è un decollo: non si sposta niente
    scarto = float(generale) - float(voce["suolo"])
    nuove = []
    suolo = suolo_della_griglia(piano.get("terreno"))
    for i, q in enumerate(p.quote):
        s_ = p.sosta(i)
        if p.quote_piane and s_ and s_.bassa and not s_.dal_suolo:
            # discesa «sul decollo» in un volo piano: la quota resta, ma da QUESTO decollo non deve
            # finire a meno di cinque metri dal suolo — decollando più in basso quel punto scende
            z = suolo(p.punti[i]) if suolo else None
            nuove.append(q if z is None else round(max(q, z - float(voce["suolo"]) + DISTANZA_MINIMA_DAL_SUOLO), 1))
            continue
        if p.quote_piane and not (s_ and s_.dal_suolo):
            nuove.append(q)                # volo a quota fissa: vale da qualunque decollo
            continue
        minima = QUOTA_MINIMA_SPECIALE if s_ and s_.bassa else QUOTA_MINIMA_VOLO
        nuove.append(round(min(QUOTA_MASSIMA_VOLO, max(minima, q + scarto)), 1))
    return replace(p, quote=nuove)


def tratte_del_piano(piano: dict, speciali: bool = True) -> list[TrattaDelPiano]:
    """Le tratte di ogni blocco acceso, nell'ordine di volo. La chiave è «indice del blocco-numero
    della tratta»; il decollo è quello scelto per la tratta in `decolli`, altrimenti quello del piano.

    Con `speciali=False` si ha il solo rilievo: serve ai formati che non sanno portare le azioni dei
    punti speciali (Litchi, QGroundControl, Parrot), dove resterebbero waypoint in più senza senso."""
    base = slug(piano.get("nome", "piano"))
    minuti = float(piano.get("minutiBatteria", 18))
    generale = decollo_del_piano(piano)
    decolli = piano.get("decolli") or {}
    attivi = [(i, b) for i, b in enumerate(piano.get("blocchi", [])) if attivo(b)]
    out: list[TrattaDelPiano] = []
    for k, (i, b) in enumerate(attivi):
        p, _ = percorso_volato(b, piano) if speciali else percorso_da_blocco(b, piano)
        tratte = p.tratte(minuti)
        for t in tratte:
            nome = f"{base}-{k + 1}-{slug(p.nome)}" if len(attivi) > 1 else base
            nome_file = nome if len(tratte) == 1 else f"{nome}-tratta{t.numero}"
            chiave = f"{i}-{t.numero}"
            d = decolli.get(chiave)
            decollo = (float(d[0]), float(d[1])) if d else generale
            percorso = _riferito_al_suo_decollo(t.percorso, piano, chiave, decollo if d else None)
            out.append(TrattaDelPiano(i, chiave, nome_file, t.numero, t.totale, percorso, decollo))
    return out


def kmz_per_tratta(piano: dict) -> list[tuple[str, bytes]]:
    """Un KMZ per tratta di ogni blocco acceso, nell'ordine di volo: nome del file e byte."""
    cam = camera(piano.get("camera", "mini4pro"))
    return [(f"{t.nome_file}.kmz", kmz(t.percorso, cam)) for t in tratte_del_piano(piano)]


def decolli_del_piano(piano: dict) -> list[tuple[str, Punto]]:
    """I punti di decollo da mettere nel KML: quello generale e quelli scelti per singole tratte."""
    out: list[tuple[str, Punto]] = []
    generale = decollo_del_piano(piano)
    if generale:
        out.append(("Decollo", generale))
    for t in tratte_del_piano(piano):
        if t.decollo and t.decollo != generale:
            out.append((f"Decollo {t.nome_file}", t.decollo))
    return out


def _antiorario(area: list[Punto]) -> list[Punto]:
    """Il bordo esterno di un poligono KML va in senso antiorario (lon, lat sul piano)."""
    doppia = sum(a[1] * b[0] - b[1] * a[0] for a, b in zip(area, area[1:] + area[:1]))
    return area if doppia >= 0 else list(reversed(area))


def kml_area(b: dict, piano: dict) -> str:
    """SPERIMENTALE: l'area di un blocco a griglia come poligono, per le app DJI che fanno da sé
    le strisciate di una missione di mappatura (DJI Pilot col Mavic 2 Enterprise Advanced, GS Pro
    col Phantom 4 Multispectral). Quelle app leggono solo il contorno: quota, sovrapposizioni e
    camera vanno rimesse a mano, e per questo stanno nella descrizione. Non provato con le due app."""
    cam = camera(piano.get("camera", "mini4pro"))
    alta = bool(b.get("alta", piano.get("alta", False)))
    area = [tuple(p) for p in b.get("area", [])]
    if len(area) < 3:
        raise ValueError("il blocco «%s» non ha un'area" % (b.get("nome") or "griglia"))
    if distanza(area[0], area[-1]) < 0.01:
        area = area[:-1]
    area = _antiorario(area)
    quota = float(b.get("quota", 50))
    valori = ("Quota %s m sul decollo · sovrapposizione frontale %s%% · laterale %s%% · camera %s° · "
              "direzione delle strisciate %s° · GSD circa %.1f cm/px (%s). Questi valori vanno reimpostati "
              "nell'app DJI. SPERIMENTALE: area esportata da Photo3D, non ancora provata con DJI Pilot e GS Pro."
              % (_num(quota), _num(float(b.get("avanti", 80))), _num(float(b.get("lato", 65))),
                 _num(float(b.get("inclinazione", -90))), _num(float(b.get("orientamento", 0))),
                 cam.gsd_cm(quota, alta), cam.nome))
    anello_ = " ".join(f"{lon:.7f},{lat:.7f},0" for lat, lon in area + area[:1])
    nome = b.get("nome") or "griglia"
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<kml xmlns="{NS_KML}"><Document><name>{_xml(nome)}</name>\n'
            f"<Placemark><name>{_xml(nome)}</name><description>{_xml(valori)}</description>\n"
            "<Polygon><outerBoundaryIs><LinearRing><coordinates>"
            f"{anello_}</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>\n"
            "</Document></kml>\n")


def aree_kml(piano: dict) -> list[tuple[str, str]]:
    """Un KML per ogni blocco a griglia acceso: (nome del file, testo). Un file per area, perché le
    app DJI ne importano una per missione."""
    file, visti = [], set()
    for b in blocchi_attivi(piano):
        if b.get("tipo", "griglia") != "griglia":
            continue
        base = slug(b.get("nome") or "griglia")
        nome, k = base, 2
        while nome in visti:
            nome, k = f"{base}-{k}", k + 1
        visti.add(nome)
        file.append((f"{nome}-area.kml", kml_area(b, piano)))
    if not file:
        raise ValueError("nel piano non c'è un blocco a griglia acceso: l'area si esporta solo da quelli")
    return file


def kml_del_piano(piano: dict, titolo: Optional[str] = None) -> str:
    return kml(percorsi_del_piano(piano), titolo or piano.get("nome", "piano"), decolli_del_piano(piano),
               terreno=piano.get("terreno"))


def zip_kmz(piano: dict) -> bytes:
    """Un archivio con un KMZ per tratta di ogni blocco, più il KML del piano intero."""
    base = slug(piano.get("nome", "piano"))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for nome_file, dati in kmz_per_tratta(piano):
            z.writestr(nome_file, dati)
        z.writestr(f"{base}.kml", kml_del_piano(piano))
    return buffer.getvalue()


class Piani:
    """I piani salvati: una cartella per piano sotto <radice>/piani, con dentro JSON, KML,
    GeoJSON e lo zip dei KMZ. L'app Android li scarica da qui."""

    def __init__(self, radice: Path):
        self.cartella = Path(radice) / "piani"

    def elenca(self) -> list[dict]:
        voci = []
        if not self.cartella.exists():
            return voci
        for d in sorted(self.cartella.iterdir()):
            f = d / "piano.json"
            if not f.is_file():
                continue
            try:
                piano = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            riassunto = piano.get("riassunto") or {}
            voci.append({"id": d.name, "nome": piano.get("nome", d.name), "salvato": piano.get("salvato"),
                         "blocchi": len(blocchi_attivi(piano)), "blocchiTotali": len(piano.get("blocchi", [])),
                         "scatti": riassunto.get("scatti"), "minuti": riassunto.get("minuti"),
                         "batterie": riassunto.get("batterie")})
        return voci

    def salva(self, piano: dict) -> str:
        id_ = slug(piano.get("nome", "piano"))
        d = self.cartella / id_
        d.mkdir(parents=True, exist_ok=True)
        cam = camera(piano.get("camera", "mini4pro"))
        alta = bool(piano.get("alta", False))
        risultato = calcola(piano)
        piano = dict(piano, salvato=datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
                     riassunto=risultato["totale"])
        percorsi = percorsi_del_piano(piano)
        aree = aree_attive(piano)
        (d / "piano.json").write_text(json.dumps(piano, ensure_ascii=False, indent=1), encoding="utf-8")
        (d / "piano.kml").write_text(kml_del_piano(piano, piano.get("nome", id_)), encoding="utf-8")
        (d / "piano.geojson").write_text(geojson(percorsi, cam, alta, aree), encoding="utf-8")
        (d / "piano-kmz.zip").write_bytes(zip_kmz(piano))
        return id_

    def carica(self, id_: str) -> Optional[dict]:
        f = self.cartella / slug(id_) / "piano.json"
        if not f.is_file():
            return None
        return json.loads(f.read_text(encoding="utf-8"))

    def file(self, id_: str, nome: str) -> Optional[Path]:
        if nome not in ("piano.json", "piano.kml", "piano.geojson", "piano-kmz.zip"):
            return None
        f = self.cartella / slug(id_) / nome
        return f if f.is_file() else None

    def elimina(self, id_: str) -> bool:
        d = self.cartella / slug(id_)
        if not d.is_dir():
            return False
        for f in d.iterdir():
            f.unlink()
        d.rmdir()
        return True
