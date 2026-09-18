"""Il DEM prodotto dai nostri voli, letto e interrogato: è quello che permette al volo dopo di
seguire il terreno com'è fatto davvero, invece che a trenta metri di maglia."""
import math

import pytest
from PIL import Image

from photo3d_server import dem_locale
from photo3d_server.dem_locale import DemLocale, ErroreDem
from photo3d_server.piano_volo import distanza


def scrivi_dem(percorso, quote, *, x0, y0, passo, epsg=4326, proiettato=False):
    x0, y0, passo = float(x0), float(y0), float(passo)
    """Un GeoTIFF float32 con la georeferenziazione minima, come i nostri."""
    righe, colonne = len(quote), len(quote[0])
    img = Image.new("F", (colonne, righe))
    img.putdata([v for riga in quote for v in riga])
    chiave_modello = 1 if proiettato else 2
    codice = (3072 if proiettato else 2048)
    geo = (1, 1, 0, 2, 1024, 0, 1, chiave_modello, codice, 0, 1, epsg)
    img.save(percorso, tiffinfo={33550: (passo, passo, 0.0),
                                 33922: (0.0, 0.0, 0.0, x0, y0, 0.0),
                                 34735: geo})
    return percorso


def test_legge_le_quote_in_gradi(tmp_path):
    # un quadratino attorno a Tell Tuqan: dieci centimetri di maglia
    passo = 0.000001                      # ~0,11 m
    quote = [[250.0 + x + 10 * y for x in range(10)] for y in range(8)]
    f = scrivi_dem(tmp_path / "dem.tif", quote, x0=36.9580, y0=35.8280, passo=passo)
    dem = DemLocale(f)
    assert dem.in_gradi and dem.epsg == 4326
    assert dem.quota(35.8280, 36.9580) == pytest.approx(250.0)      # angolo in alto a sinistra
    assert dem.quota(35.8280 - 2 * passo, 36.9580 + 3 * passo) == pytest.approx(273.0)
    assert dem.json()["magliaM"] == pytest.approx(0.111, abs=0.01)


def test_fuori_dal_raster_dice_non_so(tmp_path):
    """Il DEM del tuo volo copre il sito, non il mondo: fuori si torna alle quote libere."""
    f = scrivi_dem(tmp_path / "dem.tif", [[100.0] * 4] * 4, x0=36.95, y0=35.83, passo=0.0001)
    dem = DemLocale(f)
    assert dem.quota(35.8299, 36.9501) == 100.0
    assert dem.quota(35.90, 36.95) is None          # troppo a nord
    assert dem.quota(35.83, 37.20) is None          # troppo a est


def test_il_dato_mancante_non_diventa_una_quota(tmp_path):
    """ODM scrive -9999 e Metashape -32767 dove non sa: non sono quote."""
    quote = [[100.0, -9999.0], [-32767.0, float("nan")]]
    f = scrivi_dem(tmp_path / "dem.tif", quote, x0=36.95, y0=35.83, passo=0.0001)
    dem = DemLocale(f)
    assert dem.quota(35.83, 36.95) == 100.0
    assert dem.quota(35.83, 36.9501) is None
    assert dem.quota(35.8299, 36.95) is None
    assert dem.quota(35.8299, 36.9501) is None


def test_legge_anche_un_dem_in_utm(tmp_path):
    """ODM scrive in UTM: le coordinate si proiettano prima di cercare il pixel."""
    lat, lon = 35.8280, 36.9580
    zona = dem_locale.zona_utm(lon)
    est, nord = dem_locale.utm_da_latlon(lat, lon, zona, True)
    quote = [[300.0 + x + 5 * y for x in range(6)] for y in range(6)]
    f = scrivi_dem(tmp_path / "dem_utm.tif", quote, x0=est, y0=nord, passo=1.0,
                   epsg=32600 + zona, proiettato=True)
    dem = DemLocale(f)
    assert not dem.in_gradi and dem.zona == zona and dem.nord
    assert dem.quota(lat, lon) == pytest.approx(300.0)
    # due metri a est: due pixel più in là
    est2, nord2 = est + 2.0, nord
    lat2, lon2 = lat, lon + 2.0 / (111_320.0 * math.cos(math.radians(lat)))
    assert dem.quota(lat2, lon2) == pytest.approx(302.0, abs=1.0)
    assert dem.riquadro() is None


def test_la_proiezione_utm_conserva_le_distanze():
    """Prova indipendente: fra due punti a 500 m, i metri UTM devono dare la stessa distanza
    della formula sferica, entro un paio di metri."""
    lat, lon = 35.8280, 36.9580
    zona = dem_locale.zona_utm(lon)
    for dlat, dlon in ((0.0045, 0.0), (0.0, 0.0055), (0.003, 0.004)):
        a = (lat, lon)
        b = (lat + dlat, lon + dlon)
        x1, y1 = dem_locale.utm_da_latlon(a[0], a[1], zona, True)
        x2, y2 = dem_locale.utm_da_latlon(b[0], b[1], zona, True)
        piana = math.hypot(x2 - x1, y2 - y1)
        assert piana == pytest.approx(distanza(a, b), abs=2.0)
    # la zona è quella giusta: Tell Tuqan sta nella 37, Roma nella 33
    assert dem_locale.zona_utm(36.9588) == 37
    assert dem_locale.zona_utm(12.4964) == 33
    assert dem_locale.zona_utm(-74.0) == 18          # New York


def test_un_file_senza_georeferenziazione_si_rifiuta_dicendolo(tmp_path):
    f = tmp_path / "senza.tif"
    Image.new("F", (4, 4)).save(f)
    with pytest.raises(ErroreDem, match="dove sta nel mondo"):
        DemLocale(f)
    with pytest.raises(ErroreDem, match="non trovato"):
        DemLocale(tmp_path / "manca.tif")


def test_un_sistema_di_riferimento_strano_si_dice(tmp_path):
    f = scrivi_dem(tmp_path / "strano.tif", [[1.0] * 3] * 3, x0=0.0, y0=0.0, passo=1.0,
                   epsg=3003, proiettato=True)      # Monte Mario, italiano ma non gestito
    with pytest.raises(ErroreDem, match="EPSG 3003"):
        DemLocale(f)


# ---- il DEM del tuo volo dentro il piano

def test_il_dem_tuo_vince_sulle_tegole_e_il_resto_si_allinea(tmp_path, monkeypatch):
    """Dove il DEM del volo arriva comanda lui; fuori si usano le tegole libere, spostate dello
    scarto misurato — le tegole danno quote sul mare, il DEM del volo le prende dal GPS."""
    from photo3d_server import progetta, terreno
    from tests.test_terreno import tegola_finta
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_finta(200.0))
    terreno._cache.clear()
    # DEM piccolo attorno al primo angolo dell'area, venti metri più alto delle tegole
    passo = 0.0002
    quote = [[220.0 for _ in range(20)] for _ in range(20)]
    f = scrivi_dem(tmp_path / "dem.tif", quote, x0=36.9540, y0=35.8260, passo=passo)
    dem = DemLocale(f)
    area = [(35.8240, 36.9540), (35.8240, 36.9600), (35.8300, 36.9600), (35.8300, 36.9540)]
    piano = {"nome": "prova", "camera": "mini4pro", "alta": False, "minutiBatteria": 18,
             "blocchi": [{"tipo": "griglia", "nome": "A", "area": [list(p) for p in area], "quota": 30,
                          "inclinazione": -90, "avanti": 80, "lato": 70, "orientamento": 0,
                          "velocita": 5, "modo": "per_punto", "seguiTerreno": True}]}
    esito = progetta.applica_terreno(piano, dem=dem)
    assert esito["dem"]["file"].endswith("dem.tif")
    assert esito["scartoM"] == pytest.approx(20.0, abs=0.5)      # il salto fra le due sorgenti
    # terreno piatto in tutte e due le sorgenti, una volta tolto lo scarto: quote tutte uguali
    q = piano["blocchi"][0]["quote"]
    assert max(q) - min(q) < 0.6
    terreno._cache.clear()


def test_senza_sovrapposizione_non_si_inventa_nessuno_scarto(tmp_path, monkeypatch):
    from photo3d_server import progetta, terreno
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: None)   # niente rete
    terreno._cache.clear()
    f = scrivi_dem(tmp_path / "dem.tif", [[100.0] * 4] * 4, x0=36.95, y0=35.83, passo=0.0001)
    dem = DemLocale(f)
    punti = [(35.8299, 36.9501), (35.8298, 36.9502)]
    assert progetta.scarto_fra_sorgenti(punti, dem, 13) is None
    # e le quote del suolo restano quelle del DEM dove c'è, None dove non c'è niente
    quote = progetta.quote_del_suolo(punti + [(35.90, 36.95)], dem, 13, None)
    assert quote[0] == 100.0 and quote[1] == 100.0 and quote[2] is None
    terreno._cache.clear()
