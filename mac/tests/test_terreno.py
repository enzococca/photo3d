"""Le quote del terreno: decodifica delle tegole, ritaglio sul poligono, statistiche."""
import math

import pytest
from PIL import Image

from photo3d_server import terreno


def tegola_finta(quota_m: float):
    """Una tegola tutta alla stessa quota, codificata come vuole il formato terrarium."""
    v = int(round((quota_m + 32768.0) * 256))
    r, g, b = (v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF
    return Image.new("RGB", (256, 256), (r, g, b))


@pytest.fixture(autouse=True)
def niente_rete(monkeypatch):
    terreno._cache.clear()
    yield
    terreno._cache.clear()


def test_legge_la_quota_dalla_tegola(monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_finta(246.5))
    assert terreno.quota(35.8277, 36.9588) == pytest.approx(246.5, abs=0.01)


def test_senza_rete_dice_che_non_ci_sono(monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: None)
    assert terreno.quota(35.8, 36.9) is None
    with pytest.raises(terreno.ErroreTerreno):
        terreno.statistiche([(35.8, 36.9), (35.8, 36.91), (35.81, 36.91)], passo_m=50)


def test_le_tegole_si_riusano(monkeypatch):
    chieste = []
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: chieste.append((z, x, y)) or tegola_finta(100.0))
    terreno.quota(35.8277, 36.9588)
    terreno.quota(35.8278, 36.9589)
    assert len(chieste) == 1


def test_statistiche_su_un_terreno_inclinato(monkeypatch):
    # una tegola per quota: più a nord, più alto
    def finta(z, x, y):
        return tegola_finta(200.0 + y % 7)
    monkeypatch.setattr(terreno, "scarica_tegola", finta)
    poligono = [(35.820, 36.950), (35.820, 36.960), (35.830, 36.960), (35.830, 36.950)]
    s = terreno.statistiche(poligono, passo_m=50)
    assert s["campioni"] > 10
    assert s["minima"] <= s["mediana"] <= s["massima"]
    assert s["dislivello"] == round(s["massima"] - s["minima"], 1)
    assert s["ettari"] > 0 and s["riquadroM"][0] > 900          # ~1,1 km di lato nord-sud
    assert s["fonte"].startswith("Quote:")


def test_quote_dei_punti(monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_finta(310.0))
    q = terreno.quote_dei_punti([(35.82, 36.95), (35.83, 36.96)])
    assert q == [pytest.approx(310.0, abs=0.01), pytest.approx(310.0, abs=0.01)]


def test_una_tegola_vuota_non_e_un_terreno_a_meno_32768(monkeypatch):
    """Il buco nel dato è un'immagine tutta nera: su Tell Tuqan capita proprio allo zoom 14.
    Va riconosciuto, o il volo che segue il terreno partirebbe da quote assurde."""
    chieste = []

    def finta(z, x, y):
        chieste.append(z)
        return Image.new("RGB", (256, 256), (0, 0, 0)) if z == terreno.ZOOM else tegola_finta(248.2)

    monkeypatch.setattr(terreno, "scarica_tegola", finta)
    q = terreno.quota(35.828, 36.959)
    assert q == pytest.approx(248.2, abs=0.01)
    assert chieste[0] == terreno.ZOOM and len(chieste) > 1      # ha riprovato con un altro zoom
    # e se il dato non c'è a nessuno zoom, si dice che non c'è invece di inventarlo
    terreno._cache.clear()
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: Image.new("RGB", (256, 256), (0, 0, 0)))
    assert terreno.quota(35.828, 36.959) is None


def test_la_pendenza_si_misura_fra_nodi_vicini():
    """Ordinare le quote direbbe solo quanto sono sparpagliate: la pendenza sta fra chi si tocca."""
    passo = 20.0
    piano = {(i, j): (0.0, 0.0, 100.0) for i in range(5) for j in range(5)}
    assert terreno.pendenza_media(piano, passo) == 0.0
    # una rampa che sale di 20 m ogni 20 m di passo: 45 gradi
    rampa = {(i, j): (0.0, 0.0, 100.0 + i * 20.0) for i in range(5) for j in range(5)}
    assert terreno.pendenza_media(rampa, passo) == pytest.approx(45.0, abs=1.5)
    assert terreno.pendenza_media({}, passo) == 0.0
