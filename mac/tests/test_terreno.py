"""Le quote del terreno: decodifica delle tegole, ritaglio sul poligono, statistiche."""
import io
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


def tegola_a_gradini(quota_base: float, passo: float = 4.0):
    """Una tegola che sale da ovest a est: serve a vedere le isoipse messe in fila."""
    img = Image.new("RGB", (256, 256))
    pixel = img.load()
    for x in range(256):
        q = quota_base + (x / 256.0) * passo * 10
        v = int(round((q + 32768.0) * 256))
        for y in range(256):
            pixel[x, y] = ((v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF)
    return img


def test_la_griglia_delle_quote_ritaglia_il_poligono(monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_a_gradini(200.0))
    # un triangolo: agli angoli fuori dal poligono non ci deve essere nessuna quota
    g = terreno.griglia_quote([(35.820, 36.950), (35.830, 36.950), (35.825, 36.960)], lato=40)
    assert g["righe"] > 5 and g["colonne"] > 5
    dentro = [q for riga in g["quote"] for q in riga if q is not None]
    fuori = [q for riga in g["quote"] for q in riga if q is None]
    assert dentro and fuori                      # una parte dentro e una parte fuori
    assert g["quote"][0][-1] is None             # l'angolo a nord-est sta fuori dal triangolo
    assert g["passoM"] > 0


def test_il_rilievo_diventa_un_png_trasparente_fuori(monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_a_gradini(200.0))
    g = terreno.griglia_quote([(35.820, 36.950), (35.830, 36.950), (35.825, 36.960)], lato=40)
    png = terreno.immagine_rilievo(g)
    img = Image.open(io.BytesIO(png))
    assert img.mode == "RGBA" and img.size == (g["colonne"], g["righe"])
    assert img.getpixel((g["colonne"] - 1, 0))[3] == 0    # angolo fuori dall'area: trasparente
    dentro = [img.getpixel((c, r)) for r, riga in enumerate(g["quote"]) for c, q in enumerate(riga) if q is not None]
    assert all(p[3] == 255 for p in dentro)
    assert len({p[:3] for p in dentro}) > 3      # il terreno sale: più di un colore


def test_i_colori_vanno_dal_verde_al_bianco():
    assert terreno.colore(100, 100, 200) == terreno.SCALA[0][1]
    assert terreno.colore(200, 100, 200) == terreno.SCALA[-1][1]
    assert terreno.colore(150, 100, 200) == terreno.SCALA[2][1]
    assert terreno.colore(150, 150, 150) == terreno.SCALA[2][1]      # terreno piatto: niente divisione per zero


def test_il_passo_delle_isoipse_e_un_numero_tondo():
    assert terreno.passo_isoipse(20.0) == 2.0
    assert terreno.passo_isoipse(200.0) == 20.0
    assert terreno.passo_isoipse(3.0) == 1.0
    assert terreno.passo_isoipse(100000.0) == 1000.0


def test_le_isoipse_seguono_il_terreno_che_sale(monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_a_gradini(200.0, passo=6.0))
    area = [(35.820, 36.950), (35.820, 36.962), (35.830, 36.962), (35.830, 36.950)]
    g = terreno.griglia_quote(area, lato=48)
    iso = terreno.isoipse(g)
    assert iso["curve"], "su un terreno inclinato le curve di livello ci devono essere"
    quote = [c["quota"] for c in iso["curve"]]
    assert quote == sorted(quote)
    assert all(iso["minima"] <= q <= iso["massima"] for q in quote)
    # il terreno sale verso est: ogni curva è una linea che attraversa l'area da nord a sud
    for c in iso["curve"]:
        for linea in c["linee"]:
            assert len(linea) >= 2
            assert all(len(p) == 2 for p in linea)
    # le curve sono quote tonde, distanziate del passo scelto
    assert all(abs(q / iso["passo"] - round(q / iso["passo"])) < 1e-6 for q in quote)


def test_su_un_terreno_piatto_non_si_inventano_curve(monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_finta(250.0))
    area = [(35.820, 36.950), (35.820, 36.958), (35.828, 36.958), (35.828, 36.950)]
    iso = terreno.isoipse(terreno.griglia_quote(area, lato=32))
    assert iso["curve"] == []
    assert iso["minima"] == iso["massima"] == 250.0


def test_i_dettagli_dicono_quanto_fitto_si_legge():
    """Normale, fine, finissimo: zoom diversi, maglia diversa. Non inventano terreno dove il dato
    non ce l'ha, ma tolgono i gradini fra un waypoint e l'altro."""
    assert terreno.DETTAGLI == {"normale": 13, "fine": 14, "finissimo": 15}
    assert terreno.zoom_del_dettaglio("fine") == 14
    assert terreno.zoom_del_dettaglio("FINISSIMO") == 15
    assert terreno.zoom_del_dettaglio(None) == terreno.ZOOM
    assert terreno.zoom_del_dettaglio("inventato") == terreno.ZOOM
    # a Tell Tuqan: 15 m, 8 m, 4 m di maglia
    maglie = [round(terreno.metri_per_pixel(z, 35.83)) for z in terreno.DETTAGLI.values()]
    assert maglie == [15, 8, 4]
    # più vicino all'equatore la maglia è più larga
    assert terreno.metri_per_pixel(13, 0.0) > terreno.metri_per_pixel(13, 60.0)


def test_il_dettaglio_cambia_le_tegole_che_si_chiedono(monkeypatch):
    chieste = []
    monkeypatch.setattr(terreno, "scarica_tegola",
                        lambda z, x, y: chieste.append(z) or tegola_finta(250.0))
    terreno.quota(35.8277, 36.9588, terreno.zoom_del_dettaglio("normale"))
    terreno.quota(35.8277, 36.9588, terreno.zoom_del_dettaglio("finissimo"))
    assert chieste == [13, 15]
