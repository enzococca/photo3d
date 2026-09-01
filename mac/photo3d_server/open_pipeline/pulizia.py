"""Staccare l'oggetto dal tavolo, senza cancellarlo per sbaglio.

Ordine: piano RANSAC (il tavolo), grappolo DBSCAN che contiene il SEME del tocco (non il più
grande: sulla ciotola oggetto e tavolo erano un corpo solo), rimozione outlier leggera.

E sopra a tutto una guardia: se la pulizia toglie più del 90% dei punti NON si applica.
Esiste perché un filtro a guscio visivo, pretendendo il 96% di consenso, ha cancellato
un modello intero: da allora la pulizia che esagera si tira indietro.
"""
from __future__ import annotations

from typing import Callable

import numpy as np

SOGLIA_RINUNCIA = 0.10   # sotto il 10% dei punti superstiti, la pulizia ha sbagliato


def dentro_maschera(maschera: np.ndarray, uv: np.ndarray) -> np.ndarray:
    """True dove la proiezione cade su pixel bianchi (oggetto). Fuori immagine = False."""
    h, w = maschera.shape[:2]
    x = np.round(uv[:, 0]).astype(int)
    y = np.round(uv[:, 1]).astype(int)
    valido = (x >= 0) & (x < w) & (y >= 0) & (y < h)
    out = np.zeros(len(uv), dtype=bool)
    if valido.any():
        out[valido] = maschera[y[valido], x[valido]] > 0
    return out


def decide_guscio(visto_dentro: np.ndarray, visto_totale: np.ndarray,
                  frazione_minima: float) -> np.ndarray:
    """Un punto resta se sta dentro maschera in abbastanza viste — o se nessuna lo vede.
    Le maschere SAM2 non sono perfette: pretendere l'unanimità cancella l'oggetto."""
    con_viste = visto_totale > 0
    tenuti = np.ones(len(visto_totale), dtype=bool)
    tenuti[con_viste] = (visto_dentro[con_viste] / visto_totale[con_viste]) >= frazione_minima
    return tenuti


def guscio_visivo(punti: np.ndarray, ricostruzione, masks_dir, frazione_minima: float,
                  log: Callable[[str], None]) -> np.ndarray:
    """Indici dei punti da tenere. Il modello di distorsione lo applica pycolmap."""
    from pathlib import Path

    from PIL import Image

    visto_dentro = np.zeros(len(punti), dtype=int)
    visto_totale = np.zeros(len(punti), dtype=int)
    usate = 0
    for immagine in ricostruzione.images.values():
        percorso = Path(masks_dir) / (immagine.name.rsplit(".", 1)[0] + ".png")
        if not percorso.is_file():
            continue
        maschera = np.asarray(Image.open(percorso).convert("L"))
        camera = ricostruzione.cameras[immagine.camera_id]
        # in pycolmap 4.1.1 cam_from_world è un metodo, non una proprietà
        in_cam = immagine.cam_from_world() * punti
        davanti = in_cam[:, 2] > 0
        if not davanti.any():
            continue
        uv = camera.img_from_cam(in_cam[davanti])
        visto_totale[davanti] += 1
        indici = np.flatnonzero(davanti)
        visto_dentro[indici[dentro_maschera(maschera, uv)]] += 1
        usate += 1
    log("INFO guscio visivo: %d maschere usate" % usate)
    return np.flatnonzero(decide_guscio(visto_dentro, visto_totale, frazione_minima))


def grappolo_del_seme(etichette: np.ndarray, punti: np.ndarray, seme: np.ndarray) -> int:
    """Etichetta del grappolo che contiene il punto toccato. -1 (rumore) non conta mai."""
    validi = np.flatnonzero(etichette >= 0)
    if validi.size == 0:
        raise RuntimeError("DBSCAN non ha trovato nessun grappolo")
    distanze = np.linalg.norm(punti[validi] - np.asarray(seme), axis=1)
    return int(etichette[validi[int(np.argmin(distanze))]])


def applica_o_rinuncia(prima: int, dopo: int, log: Callable[[str], None]) -> bool:
    if prima <= 0:
        return False
    if dopo >= prima * SOGLIA_RINUNCIA:
        return True
    log("INFO pulizia: da %d a %d punti, troppo aggressiva: mi tiro indietro e tengo la nuvola grezza"
        % (prima, dopo))
    return False


def pulisci(nuvola, seme: np.ndarray, mm_per_unita: float | None,
            log: Callable[[str], None], maschere: dict | None = None):
    """`nuvola` è una open3d.geometry.PointCloud. Ritorna quella pulita, o l'originale."""
    import open3d as o3d

    originale = nuvola
    punti = np.asarray(nuvola.points)
    prima = len(punti)
    if prima == 0:
        return originale

    # 1. il piano più grande è il tavolo; soglia in millimetri veri quando la scala si conosce
    soglia = (2.0 / mm_per_unita) if mm_per_unita else float(np.linalg.norm(
        punti.max(axis=0) - punti.min(axis=0))) * 0.002
    modello, dentro = nuvola.segment_plane(distance_threshold=soglia,
                                           ransac_n=3, num_iterations=1000)
    tenuti = nuvola.select_by_index(dentro, invert=True)
    log("INFO pulizia: tolto il piano del tavolo (%d punti)" % len(dentro))

    # 2. il grappolo che contiene il seme, non il più grande
    etichette = np.asarray(tenuti.cluster_dbscan(eps=soglia * 5, min_points=20))
    punti_t = np.asarray(tenuti.points)
    try:
        scelto = grappolo_del_seme(etichette, punti_t, seme)
    except RuntimeError as exc:
        log("INFO pulizia: %s, tengo la nuvola grezza" % exc)
        return originale
    tenuti = tenuti.select_by_index(np.flatnonzero(etichette == scelto).tolist())

    # 3. outlier, con mano leggera
    tenuti, _ = tenuti.remove_statistical_outlier(nb_neighbors=20, std_ratio=2.5)

    if maschere is not None:
        indici = guscio_visivo(np.asarray(tenuti.points), maschere["ricostruzione"],
                               maschere["cartella"], 0.6, log)
        if len(indici) > 0:
            tenuti = tenuti.select_by_index(indici.tolist())

    if not applica_o_rinuncia(prima, len(tenuti.points), log):
        return originale
    log("INFO pulizia: da %d a %d punti" % (prima, len(tenuti.points)))
    return tenuti
