"""Il punto toccato vale per la foto di riferimento; girando attorno all'oggetto l'inquadratura
cambia, quindi il punto va inseguito (centroide della maschera precedente) e servono ripieghi."""
import numpy as np
from PIL import Image

from photo3d_server import masks


def photo(path, size=(60, 40)):
    Image.new("RGB", size, (30, 30, 30)).save(path)


def blob_at(shape, cx, cy, r=6):
    m = np.zeros(shape, np.uint8)
    ys, xs = np.ogrid[: shape[0], : shape[1]]
    m[(xs - cx) ** 2 + (ys - cy) ** 2 <= r * r] = 1
    return m


def test_uses_previous_mask_centroid_for_next_photo(tmp_path):
    (tmp_path / "photos").mkdir()
    for n in range(2):
        photo(tmp_path / "photos" / f"IMG_{n}.jpg")
    seen = []

    def predict(rgb, pos, neg):
        seen.append(tuple(pos[0]))
        # l'oggetto sta a sinistra, lontano dal centro
        return blob_at(rgb.shape[:2], 12, 20)

    masks.generate_masks(tmp_path, {"x": 0.2, "y": 0.5}, predict)
    assert seen[0] == (11, 19)          # primo tentativo: il punto toccato
    assert abs(seen[1][0] - 12) <= 1    # secondo: centroide della maschera precedente
    assert abs(seen[1][1] - 20) <= 1


def test_falls_back_to_probe_grid_when_point_misses(tmp_path):
    (tmp_path / "photos").mkdir()
    photo(tmp_path / "photos" / "IMG_0.jpg")
    tried = []

    def predict(rgb, pos, neg):
        tried.append(tuple(pos[0]))
        if len(tried) < 3:
            return np.zeros(rgb.shape[:2], np.uint8)   # il punto non prende nulla
        return blob_at(rgb.shape[:2], 20, 20)

    res = masks.generate_masks(tmp_path, {"x": 0.5, "y": 0.5}, predict)
    assert len(tried) >= 3
    assert res["failed"] == []
    arr = np.asarray(Image.open(tmp_path / "masks" / "IMG_0.png"))
    assert arr.max() == 255 and arr.mean() < 200   # maschera vera, non tutta bianca


def test_never_writes_an_all_black_mask(tmp_path):
    """Maschera tutta nera = foto scartata da Metashape. Meglio non mascherare quella foto."""
    (tmp_path / "photos").mkdir()
    photo(tmp_path / "photos" / "IMG_0.jpg")
    res = masks.generate_masks(tmp_path, None, lambda rgb, pos, neg: np.zeros(rgb.shape[:2], np.uint8))
    arr = np.asarray(Image.open(tmp_path / "masks" / "IMG_0.png"))
    assert arr.min() == 255                 # tutta bianca: foto usata senza maschera
    assert res["failed"] == ["IMG_0"]


def test_rejects_masks_that_cover_almost_everything(tmp_path):
    (tmp_path / "photos").mkdir()
    photo(tmp_path / "photos" / "IMG_0.jpg")
    res = masks.generate_masks(tmp_path, None, lambda rgb, pos, neg: np.ones(rgb.shape[:2], np.uint8))
    assert res["failed"] == ["IMG_0"]       # copre tutto: non è una segmentazione utile


def test_rejects_regions_far_from_reference_size(tmp_path):
    """Un frammento scuro (un palo) ha il colore giusto ma un'area 10 volte più piccola: va scartato."""
    (tmp_path / "photos").mkdir()
    for n in (0, 1):
        photo(tmp_path / "photos" / f"IMG_{n}.jpg", size=(80, 60))
    calls = []

    def predict(rgb, pos, neg):
        calls.append(tuple(pos[0]))
        h, w = rgb.shape[:2]
        if len(calls) == 1:
            return blob_at((h, w), 40, 30, r=18)     # riferimento: oggetto grande
        if len(calls) == 2:
            return blob_at((h, w), 40, 30, r=3)      # frammento: stessa zona, area minuscola
        return blob_at((h, w), 20, 30, r=16)         # sonda successiva: oggetto vero
    res = masks.generate_masks(tmp_path, {"x": 0.5, "y": 0.5}, predict, object_photo="IMG_0.jpg")
    assert res["failed"] == []
    assert len(calls) >= 3                            # ha scartato il frammento e continuato a cercare
    assert res["masks"]["IMG_1"] > 5                  # ha preso l'oggetto, non il frammento


def test_refine_removes_background_seen_through_holes(tmp_path):
    """Il tavolo chiaro visto attraverso il foro del frammento non deve restare nella maschera."""
    h, w = 60, 60
    rgb = np.full((h, w, 3), 230, np.uint8)          # sfondo chiaro
    rgb[10:50, 10:50] = 40                            # oggetto scuro
    rgb[25:35, 25:35] = 225                           # foro: si vede il tavolo
    mask = np.zeros((h, w), np.uint8)
    mask[10:50, 10:50] = 1                            # SAM riempie il foro
    out = masks.refine_mask(rgb, mask, object_color=np.array([40, 40, 40.0]),
                            background_color=np.array([230, 230, 230.0]))
    assert out[30, 30] == 0                           # foro rimosso
    assert out[15, 15] == 1                           # oggetto intatto
    assert out.sum() < mask.sum()


def test_refine_keeps_mask_when_it_would_destroy_it(tmp_path):
    """Se il criterio colore toglierebbe quasi tutto (oggetto simile allo sfondo), non tocca nulla."""
    rgb = np.full((40, 40, 3), 200, np.uint8)
    mask = np.zeros((40, 40), np.uint8); mask[5:35, 5:35] = 1
    out = masks.refine_mask(rgb, mask, object_color=np.array([40, 40, 40.0]),
                            background_color=np.array([200, 200, 200.0]))
    assert (out == mask).all()


def test_refine_noop_without_colors():
    mask = np.ones((10, 10), np.uint8)
    rgb = np.zeros((10, 10, 3), np.uint8)
    assert (masks.refine_mask(rgb, mask, None, None) == mask).all()


def test_generate_refines_hole_with_real_flow(tmp_path):
    (tmp_path / "photos").mkdir()
    from PIL import Image as PILImage
    rgb = np.full((60, 60, 3), 230, np.uint8)
    rgb[10:50, 10:50] = 40
    rgb[25:35, 25:35] = 225
    PILImage.fromarray(rgb).save(tmp_path / "photos" / "IMG_0.jpg")

    def disk_predict(arr, pos, neg):
        m = np.zeros(arr.shape[:2], np.uint8)
        m[10:50, 10:50] = 1
        return m

    res = masks.generate_masks(tmp_path, {"x": 0.3, "y": 0.3}, disk_predict)
    out = np.asarray(PILImage.open(tmp_path / "masks" / "IMG_0.png"))
    assert out[30, 30] == 0 and out[15, 15] == 255
    assert res["failed"] == []
