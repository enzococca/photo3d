import numpy as np
from PIL import Image

from photo3d_server import masks


def save_photo(path, size=(40, 30), orientation=1):
    img = Image.new("RGB", size, (10, 10, 10))
    for x in range(size[0] // 2):  # metà sinistra chiara = "oggetto" a sinistra
        for y in range(size[1]):
            img.putpixel((x, y), (200, 200, 200))
    exif = img.getexif()
    exif[0x0112] = orientation
    img.save(path, exif=exif)


def rect_predict(rgb, pos, neg):
    """Maschera finta: rettangolo attorno al punto positivo."""
    h, w = rgb.shape[:2]
    m = np.zeros((h, w), np.uint8)
    px, py = pos[0]
    m[max(0, py - 5):py + 5, max(0, px - 5):px + 5] = 1
    return m


def test_generates_one_mask_per_photo(tmp_path):
    (tmp_path / "photos").mkdir()
    for n in range(3):
        save_photo(tmp_path / "photos" / f"IMG_{n}.jpg")
    res = masks.generate_masks(tmp_path, {"x": 0.25, "y": 0.5}, rect_predict)
    assert res["count"] == 3
    pngs = sorted((tmp_path / "masks").glob("*.png"))
    assert [p.stem for p in pngs] == ["IMG_0", "IMG_1", "IMG_2"]
    assert res["covered"] > 0


def test_mask_matches_raw_photo_size_when_rotated(tmp_path):
    (tmp_path / "photos").mkdir()
    save_photo(tmp_path / "photos" / "R.jpg", size=(40, 30), orientation=6)  # ruotata
    masks.generate_masks(tmp_path, {"x": 0.5, "y": 0.5}, rect_predict)
    m = Image.open(tmp_path / "masks" / "R.png")
    assert m.size == (40, 30)  # raw, non raddrizzata


def test_default_object_point_is_center(tmp_path):
    (tmp_path / "photos").mkdir()
    save_photo(tmp_path / "photos" / "C.jpg", size=(40, 40))
    captured = {}

    def spy(rgb, pos, neg):
        captured["pos"] = pos
        return rect_predict(rgb, pos, neg)

    masks.generate_masks(tmp_path, None, spy)
    assert captured["pos"][0] == [19, 19]  # centro di 40x40 (indice 0-based)


def test_mask_is_white_object_on_black(tmp_path):
    (tmp_path / "photos").mkdir()
    save_photo(tmp_path / "photos" / "W.jpg", size=(40, 40))
    masks.generate_masks(tmp_path, {"x": 0.5, "y": 0.5}, rect_predict)
    arr = np.asarray(Image.open(tmp_path / "masks" / "W.png"))
    assert set(np.unique(arr)) <= {0, 255} and arr.max() == 255
