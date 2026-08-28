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
    return sorted(p for p in photos.iterdir() if p.suffix.lower() in EXT)


def make_sam_predict(weights: Path, device: Optional[str] = None, log: Callable[[str], None] = print) -> Predict:
    """Costruisce il predict basato su Ultralytics SAM2 (import pigro: serve solo se le maschere sono attive)."""
    from ultralytics import SAM  # noqa: WPS433
    import torch

    if device is None:
        device = "mps" if torch.backends.mps.is_available() else "cpu"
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


def generate_masks(
    session_dir: Path,
    object_point: Optional[dict],
    predict: Predict,
    log: Callable[[str], None] = print,
) -> dict:
    session_dir = Path(session_dir)
    masks_dir = session_dir / "masks"
    masks_dir.mkdir(exist_ok=True)
    px = float(object_point["x"]) if object_point else 0.5
    py = float(object_point["y"]) if object_point else 0.5

    photos = _photos(session_dir)
    coverage: dict[str, float] = {}
    for i, photo in enumerate(photos):
        img = Image.open(photo)
        img.load()
        o = orient.exif_orientation(img)
        up = orient.to_upright(img.convert("RGB"), o)
        W, H = up.size
        rgb = np.asarray(up)
        pos = [[int(px * (W - 1)), int(py * (H - 1))]]
        neg = [[2, 2], [W - 3, 2], [2, H - 3], [W - 3, H - 3]]
        mask = np.asarray(predict(rgb, pos, neg)).astype(np.uint8)
        if mask.shape != (H, W):
            mask = np.asarray(Image.fromarray(mask * 255).resize((W, H), Image.NEAREST)) > 127
            mask = mask.astype(np.uint8)
        up_mask = Image.fromarray((mask > 0).astype(np.uint8) * 255, "L")
        raw_mask = orient.to_raw(up_mask, o)
        raw_mask.save(masks_dir / (photo.stem + ".png"))
        cov = float((mask > 0).mean() * 100)
        coverage[photo.stem] = round(cov, 1)
        log(f"PROGRESS masks {round((i + 1) / max(len(photos), 1) * 100, 1)}")

    avg = round(sum(coverage.values()) / len(coverage), 1) if coverage else 0.0
    return {"count": len(photos), "covered": avg, "masks": coverage}
