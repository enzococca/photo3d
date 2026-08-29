"""Maschere SAM2: tengono solo l'oggetto (bianco) togliendo lo sfondo (nero).

Il punto positivo arriva dall'app (tocco sull'oggetto), normalizzato nello spazio
raddrizzato EXIF. Per ogni foto: raddrizza → SAM2(punto) → maschera dritta → riporta a RAW
(vedi orient.py) → salva masks/<stem>.png alla risoluzione della foto.
La chiamata SAM2 è dietro `predict` così la logica è testabile senza torch.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Callable, Optional

import numpy as np
from PIL import Image

from . import orient

Predict = Callable[[np.ndarray, list, list], np.ndarray]
EXT = {".jpg", ".jpeg", ".png"}


def _photos(session_dir: Path) -> list[Path]:
    photos = session_dir / "photos"
    if not photos.is_dir():
        return []
    return sorted(p for p in photos.iterdir() if p.suffix.lower() in EXT and not p.name.startswith('.'))


def make_sam_predict(weights: Path, device: Optional[str] = None, log: Callable[[str], None] = print) -> Predict:
    """Costruisce il predict basato su Ultralytics SAM2 (import pigro: serve solo se le maschere sono attive)."""
    from ultralytics import SAM  # noqa: WPS433
    import torch

    if device is None:
        if torch.backends.mps.is_available():
            device = "mps"          # Apple Silicon
        elif torch.cuda.is_available():
            device = "cuda"         # Windows/Linux con NVIDIA
        else:
            device = "cpu"
    # i pesi si caricano dal path assoluto; ultralytics li vuole come nome nel cwd, quindi ci spostiamo
    weights = Path(weights)
    cwd = os.getcwd()
    os.chdir(weights.parent)
    try:
        model = SAM(weights.name)
    finally:
        os.chdir(cwd)
    log(f"SAM2 caricato ({weights.name}, device={device})")

    def predict(rgb: np.ndarray, pos: list, neg: list) -> np.ndarray:
        points = pos + neg
        labels = [1] * len(pos) + [0] * len(neg)
        try:
            res = model(rgb, points=[points], labels=[labels], device=device, verbose=False)
        except Exception:
            res = model(rgb, points=[points], labels=[labels], device="cpu", verbose=False)
        cand = res[0].masks.data.cpu().numpy().astype(np.uint8)
        px, py = pos[0]
        best, best_score = None, -1.0
        for m in cand:
            hit = float(m[min(py, m.shape[0] - 1), min(px, m.shape[1] - 1)])
            score = hit * 10 + m.mean()
            if score > best_score:
                best, best_score = m, score
        return best if best is not None else np.zeros(rgb.shape[:2], np.uint8)

    return predict


def refine_mask(
    rgb: np.ndarray,
    mask: np.ndarray,
    object_color: Optional[np.ndarray],
    background_color: Optional[np.ndarray],
    ratio: float = 1.3,
    max_removed: float = 0.6,
) -> np.ndarray:
    """Toglie dalla maschera i pixel molto più simili allo sfondo che all'oggetto.

    SAM riempie i buchi: il tavolo visto ATTRAVERSO il foro del frammento resterebbe
    nella ricostruzione. Stesso criterio per i lembi di sfondo attaccati ai bordi.
    Se il criterio toglierebbe più del 60%% (oggetto troppo simile allo sfondo), non tocca nulla.
    """
    if object_color is None or background_color is None:
        return mask
    px = rgb.astype(np.float32)
    d_obj = np.linalg.norm(px - np.asarray(object_color, np.float32), axis=2)
    d_bg = np.linalg.norm(px - np.asarray(background_color, np.float32), axis=2)
    bg_like = d_bg * ratio < d_obj
    refined = (mask.astype(bool) & ~bg_like).astype(np.uint8)
    before = int(mask.astype(bool).sum())
    if before == 0 or (before - int(refined.sum())) / before > max_removed:
        return mask
    return refined


def _corner_color(rgb: np.ndarray, patch: int = 24) -> np.ndarray:
    h, w = rgb.shape[:2]
    corners = np.concatenate([
        rgb[:patch, :patch].reshape(-1, 3),
        rgb[:patch, w - patch:].reshape(-1, 3),
        rgb[h - patch:, :patch].reshape(-1, 3),
        rgb[h - patch:, w - patch:].reshape(-1, 3),
    ])
    return np.median(corners, axis=0)


def _probe_points() -> list:
    """Griglia di sonde nella zona centrale, per ritrovare l'oggetto quando il punto lo manca."""
    return [(x, y) for y in (0.5, 0.35, 0.65) for x in (0.5, 0.3, 0.7)]


def _centroid(mask: np.ndarray) -> Optional[tuple]:
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return None
    h, w = mask.shape
    return (float(xs.mean()) / max(w - 1, 1), float(ys.mean()) / max(h - 1, 1))


def _mean_color(rgb: np.ndarray, mask: np.ndarray) -> Optional[np.ndarray]:
    sel = mask > 0
    if not sel.any():
        return None
    return rgb[sel].reshape(-1, rgb.shape[2]).mean(axis=0)


def _upright(photo: Path):
    img = Image.open(photo)
    img.load()
    o = orient.exif_orientation(img)
    return orient.to_upright(img.convert("RGB"), o), o


class _Segmenter:
    """Sceglie, fra i punti candidati, la maschera che somiglia di più all'oggetto di riferimento.

    La sola copertura non basta: un punto che cade sul muro dà comunque una maschera "di misura
    giusta" ma sbagliata. Il colore medio dell'oggetto, imparato sulla foto toccata dall'utente,
    distingue l'oggetto dallo sfondo.
    """

    def __init__(self, predict: Predict, min_coverage: float, max_coverage: float, max_color_distance: float):
        self.predict = predict
        self.min_coverage = min_coverage
        self.max_coverage = max_coverage
        self.max_color_distance = max_color_distance
        self.reference_color: Optional[np.ndarray] = None
        self.reference_coverage: Optional[float] = None
        # l'oggetto può avvicinarsi/allontanarsi, ma non cambiare di ordini di grandezza
        self.area_ratio = 4.0

    def _mask_for(self, rgb: np.ndarray, point: tuple) -> Optional[np.ndarray]:
        H, W = rgb.shape[:2]
        pos = [[int(point[0] * (W - 1)), int(point[1] * (H - 1))]]
        neg = [[2, 2], [W - 3, 2], [2, H - 3], [W - 3, H - 3]]
        mask = np.asarray(self.predict(rgb, pos, neg)).astype(np.uint8)
        if mask.shape != (H, W):
            resized = Image.fromarray((mask > 0).astype(np.uint8) * 255).resize((W, H), Image.NEAREST)
            mask = (np.asarray(resized) > 127).astype(np.uint8)
        cov = float((mask > 0).mean())
        if not (self.min_coverage <= cov <= self.max_coverage):
            return None
        if self.reference_coverage is not None:
            lo = self.reference_coverage / self.area_ratio
            hi = self.reference_coverage * self.area_ratio
            if not (lo <= cov <= hi):
                return None
        return mask

    def best(self, rgb: np.ndarray, candidates: list) -> Optional[np.ndarray]:
        best_mask, best_distance = None, None
        for point in candidates:
            mask = self._mask_for(rgb, point)
            if mask is None:
                continue
            if self.reference_color is None:
                return mask  # riferimento non ancora noto: prima maschera sensata
            color = _mean_color(rgb, mask)
            if color is None:
                continue
            distance = float(np.linalg.norm(color - self.reference_color))
            if distance <= self.max_color_distance and (best_distance is None or distance < best_distance):
                best_mask, best_distance = mask, distance
                if distance < self.max_color_distance / 3:
                    break  # somiglianza netta: inutile provare altri punti
        return best_mask


def generate_masks(
    session_dir: Path,
    object_point: Optional[dict],
    predict: Predict,
    log: Callable[[str], None] = print,
    object_photo: Optional[str] = None,
    min_coverage: float = 0.005,
    max_coverage: float = 0.9,
    max_color_distance: float = 90.0,
) -> dict:
    """Una maschera per foto (bianco = oggetto).

    Il punto toccato vale per la foto di riferimento: da lì si impara il colore medio dell'oggetto e
    si procede a ventaglio (avanti e indietro), inseguendo il centroide della maschera precedente —
    girando attorno all'oggetto l'inquadratura cambia foto per foto. Se nessun candidato somiglia
    all'oggetto, quella foto resta senza maschera (tutta bianca): una maschera tutta nera la
    escluderebbe del tutto dalla ricostruzione.
    """
    session_dir = Path(session_dir)
    masks_dir = session_dir / "masks"
    masks_dir.mkdir(exist_ok=True)
    tapped = (float(object_point["x"]), float(object_point["y"])) if object_point else (0.5, 0.5)
    photos = _photos(session_dir)
    if not photos:
        return {"count": 0, "covered": 0.0, "failed": [], "masks": {}}

    names = [p.name for p in photos]
    ref = names.index(object_photo) if object_photo in names else len(photos) // 2
    seg = _Segmenter(predict, min_coverage, max_coverage, max_color_distance)

    coverage: dict[str, float] = {}
    failed: list[str] = []
    done = 0

    def handle(index: int, last: Optional[tuple]) -> Optional[tuple]:
        nonlocal done
        photo = photos[index]
        up, o = _upright(photo)
        rgb = np.asarray(up)
        candidates = []
        for cand in ([last] if last else []) + [tapped] + _probe_points():
            if cand and cand not in candidates:
                candidates.append(cand)
        mask = seg.best(rgb, candidates)
        if mask is None:
            mask = np.ones(rgb.shape[:2], np.uint8)
            failed.append(photo.stem)
            log(f"INFO maschera non riuscita per {photo.stem}: foto lasciata senza maschera")
            new_last = last
        else:
            if seg.reference_color is None:
                seg.reference_color = _mean_color(rgb, mask)
                seg.reference_coverage = float((mask > 0).mean())
            mask = refine_mask(rgb, mask, seg.reference_color, _corner_color(rgb))
            new_last = _centroid(mask) or last
        Image.fromarray((mask > 0).astype(np.uint8) * 255, "L")
        up_mask = Image.fromarray((mask > 0).astype(np.uint8) * 255, "L")
        orient.to_raw(up_mask, o).save(masks_dir / (photo.stem + ".png"))
        coverage[photo.stem] = round(float((mask > 0).mean() * 100), 1)
        done += 1
        log(f"PROGRESS masks {round(done / len(photos) * 100, 1)}")
        return new_last

    # la foto di riferimento per prima: fissa il colore dell'oggetto
    last = handle(ref, tapped)
    forward = last
    for i in range(ref + 1, len(photos)):
        forward = handle(i, forward)
    backward = last
    for i in range(ref - 1, -1, -1):
        backward = handle(i, backward)

    ok = [v for k, v in coverage.items() if k not in failed]
    avg = round(sum(ok) / len(ok), 1) if ok else 0.0
    return {"count": len(photos), "covered": avg, "failed": failed, "masks": coverage}
