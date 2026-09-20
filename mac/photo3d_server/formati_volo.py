"""I piani di volo per i droni che non parlano il KMZ di DJI.

Tre formati, uno per famiglia, tutti scritti tratta per tratta come i KMZ:

- **QGroundControl `.plan`** (JSON): ArduPilot e PX4, cioè i droni aperti da rilievo e gli
  autocostruiti; si carica in QGroundControl o Mission Planner e da lì sul drone.
- **Parrot `.mavlink`** (testo «QGC WPL 120» nel dialetto di Parrot): Anafi, Anafi USA e Anafi Ai;
  FreeFlight 7 lo importa dal foglio di condivisione, GroundSDK lo carica direttamente.
- **Litchi `.csv`**: i DJI senza waypoint in DJI Fly (Mini 2 e SE, Air 2 e 2S, Mavic 2, Phantom 4),
  volati da Litchi su iOS e Android; il CSV si importa nel Mission Hub.

Le quote sono sopra il punto di decollo, come nel KMZ. Lo scatto a intervallo diventa uno scatto
a distanza (metri fra le foto): i tre sistemi lo sanno fare, e non dipende dalla velocità.
"""
from __future__ import annotations

import io
import json
import math
import zipfile
from typing import Optional

from . import piano_volo as pv

FORMATI = {"plan": ("plan", "application/json", "QGroundControl"),
           "mavlink": ("mavlink", "text/plain", "Parrot FreeFlight"),
           "litchi": ("csv", "text/csv", "Litchi")}


def rotta_gradi(a: pv.Punto, b: pv.Punto) -> float:
    """La direzione da a verso b, in gradi da nord in senso orario."""
    lat1, lat2 = math.radians(a[0]), math.radians(b[0])
    dlon = math.radians(b[1] - a[1])
    x = math.sin(dlon) * math.cos(lat2)
    y = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


def _muso(p: pv.Percorso, i: int) -> float:
    """Dove guarda il drone al punto i: verso il punto di mira, o lungo la rotta."""
    if p.poi:
        return rotta_gradi(p.punti[i], p.poi)
    if i + 1 < len(p.punti):
        return rotta_gradi(p.punti[i], p.punti[i + 1])
    if i > 0:
        return rotta_gradi(p.punti[i - 1], p.punti[i])
    return 0.0


def _passo(p: pv.Percorso) -> float:
    return round(max(p.passo_effettivo if p.modo == "intervallo" else p.passo_foto, 1.0), 2)


# ------------------------------------------------------------------ QGroundControl

def qgc_plan(p: pv.Percorso, decollo: Optional[pv.Punto] = None, nome: str = "") -> str:
    """Il piano di QGroundControl: decollo, velocità, camera inclinata, scatto a distanza (o uno
    per punto), i waypoint e il rientro. Quote relative al decollo (frame 3)."""
    v = round(p.velocita_effettiva, 2)
    quota = round(p.quota, 1)
    casa = decollo or p.punti[0]
    voci: list[dict] = []

    def voce(comando: int, params: list, lat: Optional[float] = None, lon: Optional[float] = None,
             alt: Optional[float] = None) -> None:
        d = {"autoContinue": True, "command": comando, "doJumpId": len(voci) + 1, "frame": 3 if lat is not None else 2,
             "params": params + ([lat, lon, alt] if lat is not None else [0, 0, 0]), "type": "SimpleItem"}
        if lat is not None:
            d.update({"AMSLAltAboveTerrain": None, "Altitude": alt, "AltitudeMode": 1})
        voci.append(d)

    voce(22, [0, 0, 0, None], casa[0], casa[1], quota)                 # MAV_CMD_NAV_TAKEOFF
    voce(178, [1, v, -1, 0])                                            # MAV_CMD_DO_CHANGE_SPEED, a terra
    voce(205, [round(p.inclinazione, 1), 0, 0, 0])                    # MAV_CMD_DO_MOUNT_CONTROL, modo 2 sotto
    voci[-1]["params"] = [round(p.inclinazione, 1), 0, 0, 0, 0, 0, 2]   # MAV_MOUNT_MODE_MAVLINK_TARGETING
    if p.poi:
        voce(195, [0, 0, 0, 0], p.poi[0], p.poi[1], 0)                  # MAV_CMD_DO_SET_ROI_LOCATION
        voci[-1].pop("AMSLAltAboveTerrain", None); voci[-1].pop("Altitude", None); voci[-1].pop("AltitudeMode", None)
    for i, (lat, lon) in enumerate(p.punti):
        voce(16, [0, 0, 0, None], lat, lon, quota)                      # MAV_CMD_NAV_WAYPOINT
        if i == 0 and p.modo == "intervallo":
            voce(206, [_passo(p), 0, 1, 0])                             # MAV_CMD_DO_SET_CAM_TRIGG_DIST: parte subito
        if p.modo == "per_punto":
            voce(2000, [0, 0, 1, 0])                                    # MAV_CMD_IMAGE_START_CAPTURE: una foto
    if p.modo == "intervallo":
        voce(206, [0, 0, 0, 0])                                         # ferma lo scatto a distanza
    voce(20, [0, 0, 0, 0])                                              # MAV_CMD_NAV_RETURN_TO_LAUNCH
    piano = {
        "fileType": "Plan",
        "geoFence": {"circles": [], "polygons": [], "version": 2},
        "groundStation": "QGroundControl",
        "mission": {"cruiseSpeed": v, "firmwareType": 3, "globalPlanAltitudeMode": 1, "hoverSpeed": v,
                    "items": voci, "plannedHomePosition": [casa[0], casa[1], 0], "vehicleType": 2, "version": 2},
        "rallyPoints": {"points": [], "version": 2},
        "version": 1,
    }
    if nome:
        piano["mission"]["name"] = nome
    return json.dumps(piano, indent=2)


# ------------------------------------------------------------------ Parrot

def _riga(indice: int, comando: int, p1=0.0, p2=0.0, p3=0.0, p4=0.0, lat=0.0, lon=0.0, alt=0.0) -> str:
    # indice, waypoint corrente (0), frame 3 (globale, quota relativa), comando, 4 parametri,
    # lat, lon, quota, autocontinue 1: la riga che scrive GroundSDK
    return "%d\t0\t3\t%d\t%f\t%f\t%f\t%f\t%f\t%f\t%f\t1\n" % (indice, comando, p1, p2, p3, p4, lat, lon, alt)


def parrot_mavlink(p: pv.Percorso) -> str:
    """Il piano di volo di Parrot (Anafi, Anafi USA, Anafi Ai), nel dialetto di GroundSDK:
    decollo, velocità, camera inclinata, foto a distanza (GPS-lapse) o una per punto, waypoint
    col muso lungo la rotta o verso il punto di mira, rientro."""
    v = round(p.velocita_effettiva, 2)
    righe = ["QGC WPL 120\n"]
    n = 0

    def aggiungi(*args) -> None:
        nonlocal n
        righe.append(_riga(n, *args))
        n += 1

    aggiungi(22)                                             # TakeOff
    aggiungi(178, 1, v)                                      # ChangeSpeed: velocità al suolo
    aggiungi(205, round(p.inclinazione, 1), 0, 0, 0, 0, 0, 2)  # MountControl: inclinazione della camera
    if p.poi:
        aggiungi(201, 3, 0, 0, 0, p.poi[0], p.poi[1], 0)     # SetRoi: punto di mira a terra
    if p.modo == "intervallo":
        aggiungi(50001, 1, _passo(p))                        # SetStillCaptureMode: GPS-lapse, metri fra le foto
        aggiungi(2000, 0, 0, 12)                             # StartPhotoCapture: intervallo del modo, senza fine, foto raddrizzata
    for i, (lat, lon) in enumerate(p.punti):
        aggiungi(16, 0, 1, 0, round(_muso(p, i), 1), lat, lon, round(p.quota, 1))   # NavigateToWaypoint
        if p.modo == "per_punto":
            aggiungi(2000, 0, 1, 12)                         # una foto
    if p.modo == "intervallo":
        aggiungi(2001)                                       # StopPhotoCapture
    aggiungi(20)                                             # ReturnToLaunch
    return "".join(righe)


# ------------------------------------------------------------------ Litchi

INTESTAZIONE_LITCHI = (["latitude", "longitude", "altitude(m)", "heading(deg)", "curvesize(m)", "rotationdir",
                        "gimbalmode", "gimbalpitchangle"]
                       + [f"action{k}{i}" for i in range(1, 16) for k in ("type", "param")]
                       + ["altitudemode", "speed(m/s)", "poi_latitude", "poi_longitude", "poi_altitude(m)",
                          "poi_altitudemode", "photo_timeinterval", "photo_distinterval"])


def litchi_csv(p: pv.Percorso) -> str:
    """La missione per il Mission Hub di Litchi: un waypoint per riga, linee dritte (curva 0),
    camera interpolata all'inclinazione voluta o puntata al punto di mira, foto ogni tot metri
    oppure un'azione «scatta» a ogni punto. Quote sopra il decollo (altitudemode 0)."""
    v = round(p.velocita_effettiva, 1)
    righe = [",".join(INTESTAZIONE_LITCHI)]
    for i, (lat, lon) in enumerate(p.punti):
        azioni = ["-1", "0"] * 15
        if p.modo == "per_punto":
            azioni[0], azioni[1] = "1", "0"                  # TAKE_PHOTO
        gimbal = "1" if p.poi else "2"                       # FOCUS_POI oppure INTERPOLATE
        poi = [f"{p.poi[0]:.7f}", f"{p.poi[1]:.7f}", "0", "0"] if p.poi else ["0", "0", "0", "0"]
        dist = f"{_passo(p):.1f}" if p.modo == "intervallo" else "-1"
        righe.append(",".join([f"{lat:.7f}", f"{lon:.7f}", f"{p.quota:.1f}", f"{_muso(p, i):.1f}", "0", "0",
                               gimbal, f"{p.inclinazione:.0f}"] + azioni + ["0", f"{v}"] + poi + ["-1", dist]))
    return "\n".join(righe) + "\n"


# ------------------------------------------------------------------ per tratta, e a pacchetti

def file_della_tratta(p: pv.Percorso, formato: str, decollo: Optional[pv.Punto] = None, nome: str = "") -> bytes:
    """Il file di una tratta nel formato chiesto."""
    if formato == "plan":
        testo = qgc_plan(p, decollo, nome)
    elif formato == "mavlink":
        testo = parrot_mavlink(p)
    elif formato == "litchi":
        testo = litchi_csv(p)
    else:
        raise ValueError(f"formato sconosciuto: {formato}")
    return testo.encode("utf-8")


def file_per_tratta(piano: dict, formato: str) -> list[tuple[str, bytes]]:
    """Un file per tratta di ogni blocco acceso, nell'ordine di volo, nel formato chiesto."""
    if formato not in FORMATI:
        raise ValueError(f"formato sconosciuto: {formato}")
    estensione = FORMATI[formato][0]
    return [(f"{t.nome_file}.{estensione}", file_della_tratta(t.percorso, formato, t.decollo, t.nome_file))
            for t in pv.tratte_del_piano(piano, speciali=False)]     # le azioni dei punti speciali qui non ci stanno


LEGGIMI = {
    "plan": "Piani per QGroundControl (ArduPilot e PX4): apri il .plan in QGroundControl o Mission Planner, controlla quota e\n"
            "camera, caricalo sul drone. Lo scatto a distanza usa MAV_CMD_DO_SET_CAM_TRIGG_DIST: la camera deve essere\n"
            "collegata all'autopilota.\nQGroundControl plans (ArduPilot and PX4): open the .plan in QGroundControl or Mission Planner, check\n"
            "altitude and camera, upload to the drone. Distance triggering uses MAV_CMD_DO_SET_CAM_TRIGG_DIST: the camera\nmust be wired to the autopilot.\n",
    "mavlink": "Piani per Parrot Anafi / Anafi Ai: condividi il .mavlink con FreeFlight 7 (o caricalo con GroundSDK). Le foto\n"
               "sono in GPS-lapse, una ogni tot metri.\nParrot Anafi / Anafi Ai plans: share the .mavlink with FreeFlight 7 (or upload it with GroundSDK).\nPhotos are GPS-lapse, one every N metres.\n",
    "litchi": "Missioni per Litchi: importa il .csv nel Mission Hub (flylitchi.com/hub), salva, e la trovi nell'app. Vale per i\n"
              "DJI senza waypoint in DJI Fly (Mini 2, Air 2S, Mavic 2, Phantom 4...).\nLitchi missions: import the .csv in the Mission Hub (flylitchi.com/hub), save, and it shows up in the app.\n"
              "For the DJI models without waypoints in DJI Fly (Mini 2, Air 2S, Mavic 2, Phantom 4...).\n",
}


def zip_formato(piano: dict, formato: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, dati in file_per_tratta(piano, formato):
            z.writestr(nome, dati)
        z.writestr("LEGGIMI.txt", LEGGIMI[formato])
    return buffer.getvalue()
