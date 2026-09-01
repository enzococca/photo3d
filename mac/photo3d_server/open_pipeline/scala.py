"""Dal tocco dell'utente ai millimetri.

`scale.json` lo scrive già la coda, con i due punti in pixel RAW sulla foto toccata. Qui quei due
punti diventano due raggi nel mondo e poi due punti 3D sulla nuvola.

ORDINE VINCOLANTE: si calcola sulla nuvola GREZZA, tavolo compreso, perché la stecca sta sul tavolo
e non sull'oggetto. Il fattore, che è un numero puro, si applica all'esportazione.
"""
from __future__ import annotations

from typing import Callable

import numpy as np


def raggio(camera, immagine, punto_px) -> tuple[np.ndarray, np.ndarray]:
    """(origine, direzione unitaria) nel mondo, per un punto in pixel sull'immagine."""
    normalizzato = camera.cam_from_img(np.asarray([punto_px], dtype=float))[0]
    dir_cam = np.array([normalizzato[0], normalizzato[1], 1.0])
    # in pycolmap 4.1.1 cam_from_world è un metodo, non una proprietà
    posa = immagine.cam_from_world().inverse()
    origine = np.asarray(posa.translation, dtype=float)
    direzione = np.asarray(posa.rotation.matrix(), dtype=float) @ dir_cam
    return origine, direzione / np.linalg.norm(direzione)


def punto_sul_raggio(punti: np.ndarray, origine: np.ndarray, direzione: np.ndarray,
                     raggio_cilindro: float) -> np.ndarray | None:
    """Fra i punti entro un cilindro stretto attorno al raggio, il più vicino alla camera.

    La direzione può essere qualsiasi vettore non nullo; viene normalizzato automaticamente.
    """
    direzione = np.asarray(direzione, dtype=float)
    direzione = direzione / np.linalg.norm(direzione)

    relativi = punti - origine
    lungo = relativi @ direzione
    davanti = lungo > 0
    if not davanti.any():
        return None
    scarto = np.linalg.norm(relativi - np.outer(lungo, direzione), axis=1)
    dentro = davanti & (scarto <= raggio_cilindro)
    if not dentro.any():
        return None
    indici = np.flatnonzero(dentro)
    return punti[indici[np.argmin(lungo[indici])]]


def fattore(a: np.ndarray, b: np.ndarray, lunghezza_mm: float) -> float:
    distanza = float(np.linalg.norm(np.asarray(b) - np.asarray(a)))
    if distanza <= 0:
        raise ValueError("i due punti coincidono: impossibile ricavare la scala")
    return lunghezza_mm / distanza


def calcola(scale_json: dict, ricostruzione, punti: np.ndarray,
            log: Callable[[str], None]) -> dict | None:
    """None quando la scala non si può ricavare: mai un numero inventato."""
    metodo = scale_json.get("method")
    if metodo == "targets":
        log("INFO scala: i marker codificati non sono supportati dal motore open, "
            "usa il tocco o la stecca")
        return None
    if metodo not in ("tap", "ruler"):
        return None

    stem = scale_json["photo"]
    trovata = next((im for im in ricostruzione.images.values()
                    if im.name.rsplit(".", 1)[0] == stem), None)
    if trovata is None:
        log("INFO scala: la foto %s non è fra quelle allineate" % stem)
        return None
    camera = ricostruzione.cameras[trovata.camera_id]

    diagonale = float(np.linalg.norm(punti.max(axis=0) - punti.min(axis=0)))
    cilindro = diagonale * 0.01
    estremi = []
    for chiave in ("a", "b"):
        origine, direzione = raggio(camera, trovata, scale_json[chiave])
        p = punto_sul_raggio(punti, origine, direzione, cilindro)
        if p is None:
            log("INFO scala: il punto %s cade nel vuoto (sfondo?), modello senza scala" % chiave)
            return None
        estremi.append(p)

    try:
        f = fattore(estremi[0], estremi[1], float(scale_json["lengthMM"]))
    except ValueError as exc:
        log("INFO scala: %s" % exc)
        return None
    log("INFO scala: %s, fattore %.4f mm per unità" % (metodo, f))
    return {"method": metodo, "factor": f, "lengthMM": float(scale_json["lengthMM"]),
            "photo": stem}
