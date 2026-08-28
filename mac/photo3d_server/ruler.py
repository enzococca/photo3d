"""Riconoscimento della stecca a scacchi giallo/nera nelle foto.

Trova la strip di tacche alternate giallo/nero, ne stima le due estremità e il numero di
tacche: lunghezza = tacche × dimensione tacca (default 10 mm). Restituisce estremità in
pixel dell'immagine raddrizzata, pronte per la stessa via del metodo "tap".
"""
from __future__ import annotations

from typing import Optional

import numpy as np


def find_ruler(rgb: np.ndarray, min_squares: int = 5) -> Optional[dict]:
    """Cerca la stecca: quadrati gialli saturi collineari alternati a scuri.

    Ritorna {"a": (x, y), "b": (x, y), "squares": n} con le estremità agli angoli esterni
    della prima e dell'ultima tacca, oppure None.
    """
    import cv2

    h, w = rgb.shape[:2]
    scale = 1200.0 / max(h, w)
    small = cv2.resize(rgb, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_RGB2HSV)
    # giallo saturo e luminoso
    yellow = cv2.inRange(hsv, (18, 90, 90), (42, 255, 255))
    yellow = cv2.morphologyEx(yellow, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))

    n, labels, stats, centroids = cv2.connectedComponentsWithStats(yellow, 8)
    boxes = []
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if area < 25 or area > small.shape[0] * small.shape[1] * 0.02:
            continue
        ratio = max(bw, bh) / max(1, min(bw, bh))
        if ratio > 4:            # i quadrati della stecca sono ~quadrati
            continue
        boxes.append((centroids[i][0], centroids[i][1], max(bw, bh), area))
    if len(boxes) < max(3, min_squares // 2 + 1):
        return None

    # gruppo collineare più numeroso: RANSAC su coppie di centri
    pts = np.array([(b[0], b[1]) for b in boxes], np.float32)
    sizes = np.array([b[2] for b in boxes], np.float32)
    best_idx: list[int] = []
    rng = np.random.default_rng(0)
    trials = min(300, len(boxes) * (len(boxes) - 1))
    for _ in range(trials):
        i, j = rng.choice(len(pts), 2, replace=False)
        p, q = pts[i], pts[j]
        d = q - p
        norm = np.hypot(*d)
        if norm < 1:
            continue
        normal = np.array([-d[1], d[0]]) / norm
        dist = np.abs((pts - p) @ normal)
        tol = np.median(sizes) * 0.8
        idx = np.where(dist < tol)[0]
        if len(idx) > len(best_idx):
            best_idx = list(idx)
    if len(best_idx) < max(3, min_squares // 2 + 1):
        return None

    line_pts = pts[best_idx]
    line_sizes = sizes[best_idx]
    size_med = float(np.median(line_sizes))
    # le tacche di una stecca hanno tutte la stessa misura
    if len(line_sizes) >= 3 and float(np.std(line_sizes)) / max(size_med, 1e-6) > 0.5:
        return None
    # ordina lungo l'asse principale
    center = line_pts.mean(axis=0)
    d = line_pts - center
    axis = np.linalg.svd(d, full_matrices=False)[2][0]
    t = d @ axis
    order = np.argsort(t)
    line_pts = line_pts[order]
    t = t[order]

    # le tacche gialle sono alternate: fra due gialle consecutive c'è una nera della stessa misura
    gaps = np.diff(t)
    if len(gaps) < 2:
        return None
    step = float(np.median(gaps))
    if step <= 1:
        return None
    # ...e sono equispaziate: punti gialli a caso non lo sono
    if float(np.std(gaps)) / step > 0.35:
        return None
    # e il passo è paragonabile alla misura delle tacche (giallo ogni 2 tacche)
    if not (0.8 <= step / max(size_med, 1e-6) <= 4.0):
        return None
    yellow_n = len(line_pts)
    total_squares = int(round((t[-1] - t[0]) / (step / 2))) + 1 if step else yellow_n * 2 - 1

    # estremità: mezzo quadrato oltre il primo/ultimo centro giallo
    half = step / 2 / 2  # metà tacca
    a = line_pts[0] - axis * (step / 4 + half)
    b = line_pts[-1] + axis * (step / 4 + half)
    a = (float(a[0] / scale), float(a[1] / scale))
    b = (float(b[0] / scale), float(b[1] / scale))
    if total_squares < min_squares:
        return None
    return {"a": a, "b": b, "squares": int(total_squares)}
