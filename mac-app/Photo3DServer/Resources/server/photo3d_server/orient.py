"""Orientamento EXIF: raddrizza le immagini per SAM2 e ri-orienta le maschere per Metashape.

Metashape applica l'orientamento EXIF sia alla foto che alla maschera file-based, quindi le
maschere vanno salvate in pixel RAW. Il tocco dell'utente è nello spazio raddrizzato: si
raddrizza la foto (to_upright), si calcola la maschera dritta, poi la si riporta a RAW (to_raw).
"""
from __future__ import annotations

from PIL import Image

# op[orientation] = trasposizione PIL che porta i pixel RAW a dritti (come exif_transpose)
_TO_UPRIGHT = {
    1: None,
    2: Image.FLIP_LEFT_RIGHT,
    3: Image.ROTATE_180,
    4: Image.FLIP_TOP_BOTTOM,
    5: Image.TRANSPOSE,
    6: Image.ROTATE_270,
    7: Image.TRANSVERSE,
    8: Image.ROTATE_90,
}
# inversa: da dritto a RAW
_TO_RAW = {
    1: None,
    2: Image.FLIP_LEFT_RIGHT,
    3: Image.ROTATE_180,
    4: Image.FLIP_TOP_BOTTOM,
    5: Image.TRANSPOSE,
    6: Image.ROTATE_90,
    7: Image.TRANSVERSE,
    8: Image.ROTATE_270,
}


def exif_orientation(img: Image.Image) -> int:
    try:
        exif = img.getexif()
        value = int(exif.get(0x0112, 1))
    except Exception:
        return 1
    return value if value in _TO_UPRIGHT else 1


def to_upright(img: Image.Image, orientation: int) -> Image.Image:
    op = _TO_UPRIGHT.get(orientation)
    return img if op is None else img.transpose(op)


def to_raw(img: Image.Image, orientation: int) -> Image.Image:
    op = _TO_RAW.get(orientation)
    return img if op is None else img.transpose(op)
