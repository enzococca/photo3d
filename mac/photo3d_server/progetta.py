"""Dal risultato che vuoi al piano di volo.

Scegli l'obiettivo (un'ortofoto a 2 cm, un modello del terreno a 5 cm, un modello 3D completo…) e
qui si ricavano quota, sovrapposizioni, blocchi e, se il terreno è mosso, una quota per ogni punto
che tiene costante la distanza dal suolo. È tutto calcolo ripetibile: l'intelligenza artificiale,
quando la si usa, propone le scelte e poi passa comunque da qui per i numeri.
"""
from __future__ import annotations

import math
from typing import Optional

from . import piano_volo as pv
from . import terreno

# La quota massima consentita in Europa senza autorizzazioni, e quella sotto cui non si progetta.
QUOTA_MASSIMA = 120.0
QUOTA_MINIMA = 10.0
# Il limite dei 120 m è DAL SUOLO, non dal decollo. Seguendo un terreno che sale, la quota sopra il
# decollo può e deve superarli: tagliarla lì vorrebbe dire volare più vicino al suolo del voluto, e
# su una salita forte perfino sotto il livello del terreno. Il tetto qui è quello tecnico dei DJI.
TETTO_SUL_DECOLLO = 500.0
# Di serie però un DJI non sale oltre 120 m sopra il decollo: va detto, e va detto quanto resterebbe
# dal suolo se quel limite non venisse alzato.
LIMITE_DI_SERIE = 120.0

OBIETTIVI = [
    {"id": "orto", "nome": "Ortofoto", "descrizione": "Una foto piana e georiferita: la risoluzione è il GSD.",
     "nomeEn": "Orthophoto", "descrizioneEn": "A flat, georeferenced photo: the resolution is the GSD.",
     "unita": "cm/px", "valore": 2.0, "minimo": 0.2, "massimo": 10.0, "obliqui": False},
    {"id": "dem", "nome": "Modello del terreno (DEM)", "descrizione": "La maglia del terreno: serve un GSD più fine della cella.",
     "nomeEn": "Terrain model (DEM)", "descrizioneEn": "The terrain mesh: the GSD must be finer than the cell.",
     "unita": "cm", "valore": 5.0, "minimo": 1.0, "massimo": 50.0, "obliqui": False},
    {"id": "modello3d", "nome": "Modello 3D completo", "descrizione": "Nadirale più due obliqui incrociati: volumi e pareti.",
     "nomeEn": "Full 3D model", "descrizioneEn": "Nadir plus two crossed obliques: volumes and walls.",
     "unita": "cm", "valore": 2.0, "minimo": 0.3, "massimo": 10.0, "obliqui": True},
    {"id": "ispezione", "nome": "Ispezione ravvicinata", "descrizione": "Dettaglio fine su una struttura: quote basse, molte foto.",
     "nomeEn": "Close inspection", "descrizioneEn": "Fine detail on a structure: low altitude, many shots.",
     "unita": "cm/px", "valore": 0.5, "minimo": 0.1, "massimo": 3.0, "obliqui": True},
    {"id": "ricognizione", "nome": "Ricognizione veloce", "descrizione": "Vedere tutto in poco tempo, con poca batteria.",
     "nomeEn": "Quick survey", "descrizioneEn": "See everything in little time, on little battery.",
     "unita": "cm/px", "valore": 5.0, "minimo": 1.0, "massimo": 20.0, "obliqui": False},
    {"id": "gsd", "nome": "GSD a mano", "descrizione": "Decidi tu i centimetri per pixel.",
     "nomeEn": "GSD by hand", "descrizioneEn": "You choose the centimetres per pixel.",
     "unita": "cm/px", "valore": 2.0, "minimo": 0.1, "massimo": 20.0, "obliqui": False},
]


def obiettivo(id_: str) -> dict:
    for o in OBIETTIVI:
        if o["id"] == id_:
            return o
    raise ValueError(f"obiettivo sconosciuto: {id_}")


def gsd_richiesto(id_: str, valore: float) -> float:
    """I centimetri per pixel che servono per ottenere quel risultato."""
    if valore <= 0:
        raise ValueError("il valore dell'obiettivo dev'essere positivo")
    if id_ == "dem":
        return valore / 2.5        # una cella di DEM pulita vuole due-tre pixel per lato
    if id_ == "modello3d":
        return valore              # la risoluzione del modello segue il GSD
    return valore                  # ortofoto, ispezione, ricognizione, GSD a mano


def quota_per_gsd(cam: pv.Camera, gsd_cm: float, alta: bool) -> float:
    """La quota che dà quel GSD con questa camera: l'inverso di Camera.gsd_cm()."""
    return gsd_cm * cam.focale_mm * cam.pixel_per(alta) / (cam.larghezza_mm * 100.0)


def _centro(area: list[pv.Punto]) -> pv.Punto:
    return (sum(p[0] for p in area) / len(area), sum(p[1] for p in area) / len(area))


def _orientamento_lato_lungo(area: list[pv.Punto]) -> int:
    """La direzione delle strisciate: lungo il lato più lungo, meno virate e copertura più regolare."""
    migliore, lungo = 0, -1.0
    for a, b in zip(area, area[1:] + area[:1]):
        d = pv.distanza(a, b)
        if d > lungo:
            lungo = d
            dlat = (b[0] - a[0]) * 111_320.0
            dlon = (b[1] - a[1]) * 111_320.0 * math.cos(math.radians(a[0]))
            migliore = int(round(math.degrees(math.atan2(dlon, dlat)))) % 180
    return migliore


def quote_che_seguono_il_terreno(punti: list[pv.Punto], agl: float, quota_decollo: float,
                                 quote_suolo: list[Optional[float]]) -> list[float]:
    """La quota di ogni punto perché il drone resti a `agl` metri dal suolo.

    Le quote del KMZ sono relative al punto di decollo: alla distanza dal suolo voluta si somma
    quanto il terreno sale (o scende) rispetto al decollo. Si resta comunque dentro i limiti.
    """
    fuori = []
    for suolo in quote_suolo:
        if suolo is None:
            fuori.append(agl)
            continue
        h = agl + (suolo - quota_decollo)
        fuori.append(round(min(TETTO_SUL_DECOLLO, max(QUOTA_MINIMA, h)), 1))
    return fuori


def progetta(area: list[pv.Punto], id_obiettivo: str, valore: float, camera: str = "mini4pro",
             alta: bool = True, minuti_batteria: float = 18.0, segui_terreno: bool = False,
             modo: str = "per_punto", decollo: Optional[pv.Punto] = None,
             nome: str = "Piano progettato", quote_suolo: Optional[dict] = None) -> dict:
    """Il piano completo per quell'obiettivo, con il perché di ogni scelta."""
    if len(area) < 3:
        raise ValueError("l'area ha bisogno di almeno tre vertici")
    o = obiettivo(id_obiettivo)
    cam = pv.camera(camera)
    gsd = gsd_richiesto(id_obiettivo, valore)
    quota = quota_per_gsd(cam, gsd, alta)
    motivi: list[str] = []
    if quota > QUOTA_MASSIMA:
        motivi.append(f"Con {gsd:.2f} cm/px servirebbero {quota:.0f} m: oltre i {QUOTA_MASSIMA:.0f} m consentiti, "
                      f"quota portata al massimo (GSD reale {cam.gsd_cm(QUOTA_MASSIMA, alta):.2f} cm/px).")
        quota = QUOTA_MASSIMA
    if quota < QUOTA_MINIMA:
        motivi.append(f"Quota alzata a {QUOTA_MINIMA:.0f} m per sicurezza (GSD reale {cam.gsd_cm(QUOTA_MINIMA, alta):.2f} cm/px).")
        quota = QUOTA_MINIMA
    quota = round(quota, 1)
    gsd_reale = cam.gsd_cm(quota, alta)
    orientamento = _orientamento_lato_lungo(area)
    motivi.insert(0, f"{o['nome']} a {valore:g} {o['unita']}: serve un GSD di {gsd:.2f} cm/px, "
                     f"cioè {quota:g} m con {cam.nome} ({gsd_reale:.2f} cm/px reali).")

    avanti, lato = (80, 70) if not o["obliqui"] else (85, 75)
    blocchi = [{
        "tipo": "griglia", "nome": "A nadirale", "area": [list(p) for p in area], "quota": quota,
        "inclinazione": -90, "avanti": avanti, "lato": lato, "orientamento": orientamento,
        "velocita": 5.0, "modo": modo, "alta": alta, "attivo": True,
    }]
    motivi.append(f"Strisciate a {orientamento}°, lungo il lato più lungo dell'area, "
                  f"sovrapposizione {avanti}% avanti e {lato}% laterale.")
    if o["obliqui"]:
        for nome_b, direzione in (("B obliquo", orientamento), ("C obliquo", (orientamento + 90) % 180)):
            blocchi.append({
                "tipo": "griglia", "nome": f"{nome_b} {direzione}°", "area": [list(p) for p in area],
                "quota": quota, "inclinazione": -45, "avanti": 85, "lato": 75, "orientamento": direzione,
                "velocita": 4.5, "modo": modo, "alta": False, "attivo": True,
            })
        motivi.append("Due passate oblique incrociate a 45°, che vedono le pareti verticali: senza di quelle "
                      "il modello 3D resta piatto sui fianchi.")

    piano = {"nome": nome, "camera": camera, "alta": alta, "minutiBatteria": minuti_batteria,
             "blocchi": blocchi, "obiettivo": {"id": id_obiettivo, "valore": valore, "gsd": round(gsd_reale, 2)}}
    if decollo:
        piano["decollo"] = list(decollo)

    if segui_terreno:
        for b in piano["blocchi"]:
            b["seguiTerreno"] = True
        try:
            esito = applica_terreno(piano)
            motivi.append(f"Il volo segue il terreno: ogni punto ha la sua quota rispetto al decollo "
                          f"({esito['quotaDecollo']:g} m sul mare), così la distanza dal suolo — e quindi il GSD — "
                          f"resta la stessa anche dove il terreno sale. Quote da {esito['minima']:g} a "
                          f"{esito['massima']:g} m.")
        except (terreno.ErroreTerreno, OSError) as e:
            motivi.append(f"Quote del terreno non disponibili ({e}): il volo resta a quota costante. "
                          f"Si può riprovare quando c'è rete.")
    conti = pv.calcola(piano)
    tot = conti["totale"]
    motivi.append(f"Vengono {tot['scatti']} scatti in {tot['minuti']:.0f} minuti, "
                  f"{tot['batterie']:.1f} batterie e {tot['km']:.1f} km di volo.")
    if tot["batterie"] > 6:
        motivi.append("Sono tante batterie: conviene restringere l'area, accettare un GSD più grosso "
                      "o dividere il lavoro in più giornate.")
    return {"piano": piano, "motivi": motivi, "conti": conti, "gsd": round(gsd_reale, 2), "quota": quota}


# La griglia di quote che il piano si porta dietro: abbastanza fitta da leggere il suolo sotto un
# punto di decollo qualunque, abbastanza piccola da stare dentro il file che va sul telefono.
PASSO_GRIGLIA_M = 20.0
MARGINE_GRIGLIA_M = 150.0
NODI_MASSIMI = 6000


def griglia_del_terreno(piano: dict, dem, z: int, scarto: Optional[float], suolo_riferimento: float,
                        riferimento: pv.Punto) -> Optional[dict]:
    """Le quote del suolo attorno al sito, da mettere DENTRO il piano.

    Le quote di un volo che segue il terreno si contano dal punto in cui il drone decolla davvero.
    Se il pilota decolla altrove rispetto al previsto, tutte le quote vanno spostate di quanto il
    suolo è più alto o più basso lì. Con questa griglia il telefono lo fa da solo e senza rete:
    legge il suolo sotto il drone, lo confronta col riferimento e riporta le quote a quel punto.
    """
    punti: list[pv.Punto] = [riferimento]
    for b in piano.get("blocchi", []):
        if pv.attivo(b):
            p, _ = pv.percorso_da_blocco({k: v for k, v in b.items() if k != "quote"}, piano)
            punti += p.punti
            for sp in b.get("speciali") or []:
                if sp.get("punto"):
                    punti.append((float(sp["punto"][0]), float(sp["punto"][1])))
    volo = list(punti)
    for d in (piano.get("decolli") or {}).values():
        q = (float(d[0]), float(d[1]))
        # un decollo di tratta a chilometri dal volo allargherebbe la maglia fino a renderla inutile
        if min(pv.distanza(q, v) for v in volo) <= pv.DECOLLO_LONTANO_M:
            punti.append(q)
    if len(punti) < 2:
        return None
    lat0 = sum(p[0] for p in punti) / len(punti)
    m_lat, m_lon = 111_320.0, 111_320.0 * math.cos(math.radians(lat0))
    sud = min(p[0] for p in punti) - MARGINE_GRIGLIA_M / m_lat
    nord = max(p[0] for p in punti) + MARGINE_GRIGLIA_M / m_lat
    ovest = min(p[1] for p in punti) - MARGINE_GRIGLIA_M / m_lon
    est = max(p[1] for p in punti) + MARGINE_GRIGLIA_M / m_lon
    passo = PASSO_GRIGLIA_M
    while True:
        righe = int((nord - sud) * m_lat / passo) + 2
        colonne = int((est - ovest) * m_lon / passo) + 2
        if righe * colonne <= NODI_MASSIMI:
            break
        passo *= 1.25                       # aree grandi: maglia più larga, il file resta leggero
    passo_lat, passo_lon = passo / m_lat, passo / m_lon
    nodi = [(sud + r * passo_lat, ovest + c * passo_lon) for r in range(righe) for c in range(colonne)]
    quote = quote_del_suolo(nodi, dem, z, scarto)
    if sum(1 for q in quote if q is not None) < len(quote) * 0.5:
        return None
    return {"sud": round(sud, 7), "ovest": round(ovest, 7), "passoLat": passo_lat, "passoLon": passo_lon,
            "righe": righe, "colonne": colonne, "passoM": round(passo, 1),
            "quote": [None if q is None else round(q, 1) for q in quote],
            "suoloRiferimento": round(suolo_riferimento, 1),
            "riferimento": [round(riferimento[0], 7), round(riferimento[1], 7)]}


def avvisi_di_quota(quote: list[float], suoli: list[Optional[float]], suolo_decollo: float) -> list[dict]:
    """Che cosa va detto prima di volare un piano che segue il terreno.

    Un DJI di serie non sale oltre 120 m sopra il decollo. Se il piano chiede di più e quel limite
    non viene alzato, il drone si ferma lì — e su una salita vuol dire passare più vicino al suolo,
    o non passare affatto. Qui si dice quanto sale il piano e quanto resterebbe dal suolo.
    """
    if not quote:
        return []
    massima = max(quote)
    if massima <= LIMITE_DI_SERIE:
        return []
    distanze = [min(q, LIMITE_DI_SERIE) - (s - suolo_decollo)
                for q, s in zip(quote, suoli) if s is not None]
    minima = min(distanze) if distanze else None
    avviso = {"tipo": "oltre_limite_di_serie", "quotaMassima": round(massima, 1),
              "limite": LIMITE_DI_SERIE, "dalSuoloSeNonAlzi": None if minima is None else round(minima, 1)}
    avviso["pericolo"] = minima is not None and minima < 20.0
    # tutte le quote al tetto tecnico: non è un terreno, è un riferimento sbagliato
    if min(quote) >= TETTO_SUL_DECOLLO - 0.5:
        avviso["alTetto"] = True
        avviso["pericolo"] = True
    return [avviso]


def scarto_fra_sorgenti(punti: list[pv.Punto], dem, z: int, quanti: int = 12) -> Optional[float]:
    """Di quanto il DEM tuo e le tegole libere raccontano quote diverse, dove si sovrappongono.

    Non è un difetto di nessuno dei due: le tegole danno quote sul livello del mare (geoide), il
    DEM di un volo le prende dal GPS delle foto (ellissoide), e fra i due in Siria ci sono una
    ventina di metri. Misurando lo scarto dove si vedono entrambi, i punti che cadono fuori dal
    DEM si possono ancora usare senza un gradino in mezzo al volo.
    """
    passo = max(1, len(punti) // max(quanti, 1))
    scarti = []
    for p in punti[::passo]:
        mio = dem.quota(p[0], p[1])
        libero = terreno.quota(p[0], p[1], z)
        if mio is not None and libero is not None:
            scarti.append(mio - libero)
    if not scarti:
        return None
    scarti.sort()
    return scarti[len(scarti) // 2]        # la mediana: un pixel sbagliato non sposta il risultato


def quote_del_suolo(punti: list[pv.Punto], dem, z: int, scarto: Optional[float]) -> list[Optional[float]]:
    """Le quote del terreno sotto i punti: dal DEM tuo dove arriva, dalle tegole libere altrove."""
    if dem is None:
        return terreno.quote_dei_punti(punti, z)
    fuori: list[Optional[float]] = []
    for p in punti:
        mio = dem.quota(p[0], p[1])
        if mio is not None:
            fuori.append(mio)
            continue
        libero = terreno.quota(p[0], p[1], z)
        fuori.append(None if libero is None else libero + (scarto or 0.0))
    return fuori


def _riferimento_e_suolo(piano: dict, z: int, dem) -> tuple[pv.Punto, float, Optional[float]]:
    """Il punto a cui sono riferite le quote (il decollo, o il primo waypoint se non c'è), la quota
    del suolo lì e lo scarto fra il DEM dell'utente e le tegole libere."""
    blocchi = piano.get("blocchi", [])
    riferimento = pv.decollo_del_piano(piano)
    if riferimento is not None and pv.decollo_lontano(piano) is not None:
        # Un decollo a chilometri dal volo è rimasto lì da un altro piano: contare le quote da quel
        # punto le manderebbe tutte al tetto (o al pavimento). Si fa come se non ci fosse, e chi
        # chiama lo dice all'utente (`decolloLontanoM` nei conti).
        riferimento = None
    if riferimento is None:
        for b in blocchi:
            if pv.attivo(b):
                p, _ = pv.percorso_da_blocco(b, piano)
                if p.punti:
                    riferimento = p.punti[0]
                    break
    if riferimento is None:
        raise ValueError("il piano non ha punti su cui misurare il terreno")
    # Il decollo si misura con la stessa sorgente dei waypoint, o le quote partirebbero sfasate.
    scarto = None
    suolo_decollo = None
    if dem is not None:
        punti_saggio = []
        for b in blocchi:
            if pv.attivo(b):
                p, _ = pv.percorso_da_blocco(b, piano)
                punti_saggio += p.punti
        scarto = scarto_fra_sorgenti(punti_saggio, dem, z) if punti_saggio else None
        suolo_decollo = dem.quota(riferimento[0], riferimento[1])
        if suolo_decollo is None:
            libero = terreno.quota(riferimento[0], riferimento[1], z)
            suolo_decollo = None if libero is None else libero + (scarto or 0.0)
    if suolo_decollo is None:
        suolo_decollo = terreno.quota(riferimento[0], riferimento[1], z)
    if suolo_decollo is None:
        raise terreno.ErroreTerreno("quota del decollo non disponibile")
    return riferimento, suolo_decollo, scarto


def _decolli_e_griglia(piano: dict, dem, z: int, scarto: Optional[float], suolo_decollo: float,
                       riferimento: pv.Punto) -> None:
    """Quel che il piano si porta dietro del terreno: il suolo sotto ogni decollo e la griglia attorno al sito."""
    piano["quotaDecollo"] = round(suolo_decollo, 1)
    dichiarato = pv.decollo_del_piano(piano)
    lontano = pv.decollo_lontano(piano) is not None
    # con un decollo lontano (ignorato) si ricorda comunque quello dichiarato: altrimenti «il decollo è
    # stato spostato?» risponderebbe sempre sì, e pagina e server rifarebbero il terreno all'infinito
    piano["puntoDecollo"] = list(dichiarato) if lontano and dichiarato else [riferimento[0], riferimento[1]]
    if lontano:
        piano["riferimentoQuote"] = [riferimento[0], riferimento[1]]
    else:
        piano.pop("riferimentoQuote", None)
    # Le quote del file sono riferite al punto da cui il drone decolla davvero. Con i decolli per
    # tratta quel punto cambia: dalla cima del tell o dalla piana ci sono venti metri, e le stesse
    # quote darebbero venti metri di errore sulla distanza dal suolo. Qui si misura il suolo sotto
    # ogni decollo; la correzione si applica quando si generano le tratte.
    suolo_decolli = {}
    for chiave, d in (piano.get("decolli") or {}).items():
        punto = (float(d[0]), float(d[1]))
        q = quote_del_suolo([punto], dem, z, scarto)[0]
        if q is not None:
            suolo_decolli[chiave] = {"punto": [punto[0], punto[1]], "suolo": round(q, 1)}
    piano["suoloDecolli"] = suolo_decolli
    # il terreno attorno al sito viaggia col piano: serve al telefono per riportare le quote al
    # punto in cui il drone decolla davvero, e ai punti speciali per sapere dov'è il suolo
    griglia = griglia_del_terreno(piano, dem, z, scarto, suolo_decollo, riferimento)
    if griglia is not None:
        piano["terreno"] = griglia


def misura_il_suolo(piano: dict, z: Optional[int] = None, dem=None) -> dict:
    """Misura il terreno attorno al sito SENZA far seguire il terreno a nessun blocco: serve ai
    punti speciali che scendono, per contare i metri dal suolo e per non toccarlo."""
    z = z if z is not None else terreno.zoom_del_dettaglio(piano.get("dettaglioTerreno"))
    riferimento, suolo_decollo, scarto = _riferimento_e_suolo(piano, z, dem)
    _decolli_e_griglia(piano, dem, z, scarto, suolo_decollo, riferimento)
    return {"quotaDecollo": round(suolo_decollo, 1), "griglia": piano.get("terreno") is not None}


def applica_terreno(piano: dict, z: Optional[int] = None, solo: Optional[int] = None,
                    dem=None) -> dict:
    """Dà a ogni waypoint la sua quota, per restare alla stessa distanza dal suolo.

    Le quote del terreno arrivano dalle tegole aperte; il punto di decollo fa da riferimento, perché
    è a quello che il drone riferisce le sue quote.

    Si lavora **blocco per blocco**: ognuno ha la sua spunta «segui il terreno», perché in un piano
    capita di volerla su una griglia che sale sul tell e non su un anello che gira a quota fissa
    attorno al rilievo. Con `solo` si rifà un blocco soltanto (quello che l'utente ha appena
    spuntato); senza, tutti quelli che la chiedono — e se nessuno la chiede, tutti quelli accesi,
    perché allora è il piano intero a volerla.
    """
    # il dettaglio scelto per questo piano: quanto fitto leggere le quote
    z = z if z is not None else terreno.zoom_del_dettaglio(piano.get("dettaglioTerreno"))
    blocchi = piano.get("blocchi", [])
    riferimento, suolo_decollo, scarto = _riferimento_e_suolo(piano, z, dem)
    chiesti = [i for i, b in enumerate(blocchi) if pv.attivo(b) and b.get("seguiTerreno")]
    if solo is not None:
        da_fare = [solo] if 0 <= solo < len(blocchi) else []
    elif chiesti:
        da_fare = chiesti
    else:
        da_fare = [i for i, b in enumerate(blocchi) if pv.attivo(b)]
    tutte: list[float] = []
    suoli_visti: list[Optional[float]] = []
    punti = 0
    for i in da_fare:
        b = blocchi[i]
        p, _ = pv.percorso_da_blocco(b, piano)
        if not p.punti:
            continue
        suolo = quote_del_suolo(p.punti, dem, z, scarto)
        quote = quote_che_seguono_il_terreno(p.punti, float(b.get("quota", p.quota)), suolo_decollo, suolo)
        b["quote"] = quote
        b["seguiTerreno"] = True
        tutte += quote
        suoli_visti += suolo
        punti += len(p.punti)
    if not tutte:
        raise ValueError("nessun blocco da far seguire al terreno")
    piano["seguiTerreno"] = any(b.get("seguiTerreno") for b in blocchi)
    _decolli_e_griglia(piano, dem, z, scarto, suolo_decollo, riferimento)
    avvisi = avvisi_di_quota(tutte, suoli_visti, suolo_decollo)
    esito = {"avvisi": avvisi, "punti": punti, "blocchi": len(da_fare), "quotaDecollo": round(suolo_decollo, 1),
             "minima": round(min(tutte), 1), "massima": round(max(tutte), 1), "zoom": z,
             "magliaM": round(terreno.metri_per_pixel(z, riferimento[0]), 1)}
    if dem is not None:
        esito["dem"] = dem.json()
        esito["scartoM"] = None if scarto is None else round(scarto, 1)
    return esito


def blocchi_con_quote_vecchie(piano: dict) -> list[int]:
    """I blocchi che dicono di seguire il terreno ma hanno quote che non combaciano più coi punti.

    Succede quando il blocco cambia dopo il calcolo (modo di scatto, quota, sovrapposizioni): i
    punti diventano altri e le quote, rimaste quelle di prima, verrebbero scartate in silenzio —
    il file volerebbe piatto mentre la pagina dice «segue il terreno» (campo, 2026-09-18).
    """
    vecchi = []
    for i, b in enumerate(piano.get("blocchi", [])):
        if not b.get("seguiTerreno"):
            continue
        p, _ = pv.percorso_da_blocco({k: v for k, v in b.items() if k != "quote"}, piano)
        q = b.get("quote")
        if not q or len(q) != len(p.punti):
            vecchi.append(i)
    return vecchi


def decolli_da_rimisurare(piano: dict) -> bool:
    """Un decollo per tratta aggiunto o spostato dopo il calcolo: il suo suolo va rimisurato.
    Vale anche per un piano salvato prima che il terreno viaggiasse col piano: segue il terreno ma
    non si porta dietro la griglia, e il telefono non potrebbe riportare le quote al decollo vero."""
    if not any(b.get("seguiTerreno") and b.get("quote") for b in piano.get("blocchi", [])) \
            and not pv.speciali_che_vogliono_il_suolo(piano):
        return False
    if not piano.get("terreno") or not piano.get("puntoDecollo"):
        return True
    # quote contate da un decollo rimasto in un'altra regione (piani salvati prima del 2026-09-20), o
    # il contrario: il decollo è tornato al suo posto e le quote sono ancora riferite al primo waypoint
    if (pv.decollo_lontano(piano) is not None) != bool(piano.get("riferimentoQuote")):
        return True
    if any(_fuori_dalla_griglia(piano["terreno"], sp["punto"]) for b in piano.get("blocchi", [])
           for sp in b.get("speciali") or [] if sp.get("punto")):
        return True                     # un punto speciale messo fuori dal terreno che si conosce
    noti = piano.get("suoloDecolli") or {}
    for chiave, d in (piano.get("decolli") or {}).items():
        voce = noti.get(chiave)
        if not voce or pv.distanza(tuple(voce["punto"]), (float(d[0]), float(d[1]))) > 2.0:
            return True
    generale = pv.decollo_del_piano(piano)
    vecchio = piano.get("puntoDecollo")
    if generale and vecchio and pv.distanza(tuple(vecchio), generale) > 2.0:
        return True
    return False


def _fuori_dalla_griglia(g: dict, punto) -> bool:
    lat, lon = float(punto[0]), float(punto[1])
    return not (g["sud"] <= lat <= g["sud"] + g["passoLat"] * (g["righe"] - 1)
                and g["ovest"] <= lon <= g["ovest"] + g["passoLon"] * (g["colonne"] - 1))


def rinfresca_terreno(piano: dict, dem=None) -> dict:
    """Rifà le quote dei blocchi che le hanno vecchie: si chiama prima di salvare e di esportare,
    così un file che dice «segue il terreno» lo segue davvero."""
    vecchi = blocchi_con_quote_vecchie(piano)
    rifatti, falliti = [], []
    if not vecchi and decolli_da_rimisurare(piano):
        # il riferimento è cambiato: si rifanno tutti i blocchi che seguono il terreno
        vecchi = [i for i, b in enumerate(piano.get("blocchi", [])) if b.get("seguiTerreno")]
        if not vecchi:
            # nessun blocco segue il terreno, ma i punti speciali lo vogliono conoscere
            try:
                misura_il_suolo(piano, dem=dem)
                return {"rifatti": [], "falliti": [], "suolo": True}
            except (terreno.ErroreTerreno, OSError, ValueError) as e:
                return {"rifatti": [], "falliti": [{"blocco": None, "motivo": str(e)}]}
    for i in vecchi:
        try:
            applica_terreno(piano, solo=i, dem=dem)
            rifatti.append(i)
        except (terreno.ErroreTerreno, OSError, ValueError) as e:
            falliti.append({"blocco": i, "motivo": str(e)})
    return {"rifatti": rifatti, "falliti": falliti}


def togli_terreno(piano: dict, solo: Optional[int] = None) -> dict:
    """Torna al volo a quota costante, su tutto il piano o su un blocco solo."""
    blocchi = piano.get("blocchi", [])
    quanti = 0
    for i, b in enumerate(blocchi):
        if solo is not None and i != solo:
            continue
        if b.pop("quote", None):
            quanti += 1
        b.pop("seguiTerreno", None)
    if not any(b.get("seguiTerreno") for b in blocchi) and not pv.speciali_che_vogliono_il_suolo(piano):
        for chiave in ("seguiTerreno", "quotaDecollo", "puntoDecollo", "suoloDecolli", "terreno"):
            piano.pop(chiave, None)
    return {"blocchi": quanti}
