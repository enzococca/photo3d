from PIL import Image

from photo3d_server import orient


def asymmetric(w=7, h=4):
    img = Image.new("L", (w, h), 0)
    for x in range(w):
        img.putpixel((x, 0), x * 10 + 5)  # riga in alto codifica x
    img.putpixel((0, h - 1), 200)         # marca l'angolo basso-sinistra
    return img


def test_round_trip_all_orientations():
    base = asymmetric()
    for o in range(1, 9):
        up = orient.to_upright(base, o)
        back = orient.to_raw(up, o)
        assert list(back.getdata()) == list(base.getdata()), f"orientamento {o}"
        assert back.size == base.size


def test_identity_orientation_unchanged():
    base = asymmetric()
    assert list(orient.to_upright(base, 1).getdata()) == list(base.getdata())


def test_rotate_swaps_dimensions():
    base = asymmetric(7, 4)
    for o in (5, 6, 7, 8):
        assert orient.to_upright(base, o).size == (4, 7)


def test_exif_orientation_default_1():
    assert orient.exif_orientation(Image.new("RGB", (4, 4))) == 1


def test_point_to_raw_round_trip_all_orientations():
    """Un punto normalizzato nello spazio raddrizzato deve finire sul pixel raw giusto:
    trasformo l'immagine, marco il pixel, ri-raddrizzo e controllo che torni al punto."""
    from PIL import Image
    for o in range(1, 9):
        up_w, up_h = (40, 30)
        nx, ny = 0.25, 0.6
        raw_size = (up_h, up_w) if o in (5, 6, 7, 8) else (up_w, up_h)
        rx, ry = orient.point_to_raw((nx, ny), o, (up_w, up_h))
        assert 0 <= rx < raw_size[0] and 0 <= ry < raw_size[1], f"o={o} fuori: {rx},{ry}"
        raw = Image.new("L", raw_size, 0)
        raw.putpixel((rx, ry), 255)
        up = orient.to_upright(raw, o)
        px, py = round(nx * (up_w - 1)), round(ny * (up_h - 1))  # stesso arrotondamento dell'implementazione
        assert up.getpixel((px, py)) == 255, f"orientamento {o}"
