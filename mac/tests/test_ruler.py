import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from photo3d_server import ruler


def synthetic(n_squares=13, square=24, angle_deg=0, size=(900, 700)):
    """Tavolo grigio con una stecca giallo/nera di n_squares tacche."""
    img = np.full((size[1], size[0], 3), 180, np.uint8)
    x0, y0 = 120, 300
    import math
    ca, sa = math.cos(math.radians(angle_deg)), math.sin(math.radians(angle_deg))
    for i in range(n_squares):
        color = (250, 210, 20) if i % 2 == 0 else (25, 25, 25)
        for dx in range(square):
            for dy in range(square):
                x = int(x0 + (i * square + dx) * ca - dy * sa)
                y = int(y0 + (i * square + dx) * sa + dy * ca)
                if 0 <= x < size[0] and 0 <= y < size[1]:
                    img[y, x] = color
    start = (x0, y0 + square / 2)
    end = (x0 + n_squares * square * ca, y0 + square / 2 + n_squares * square * sa)
    return img, start, end


def test_finds_straight_ruler():
    img, start, end = synthetic()
    r = ruler.find_ruler(img)
    assert r is not None
    assert abs(r["squares"] - 13) <= 2
    for got, want in [(r["a"], start), (r["b"], end)]:
        assert abs(got[0] - want[0]) < 40 and abs(got[1] - want[1]) < 40


def test_finds_tilted_ruler():
    img, start, end = synthetic(angle_deg=25)
    r = ruler.find_ruler(img)
    assert r is not None
    assert abs(r["squares"] - 13) <= 3


def test_no_ruler_returns_none():
    img = np.full((700, 900, 3), 170, np.uint8)
    assert ruler.find_ruler(img) is None


def test_scattered_yellow_is_not_a_ruler():
    rng = np.random.default_rng(1)
    img = np.full((700, 900, 3), 170, np.uint8)
    for _ in range(8):
        x, y = rng.integers(50, 800), rng.integers(50, 600)
        img[y:y+20, x:x+20] = (250, 210, 20)
    r = ruler.find_ruler(img)
    # o niente, o comunque non deve inventare una stecca lunga
    assert r is None or r["squares"] < 5
