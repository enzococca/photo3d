"""Dal risultato voluto al piano: quota, sovrapposizioni, obliqui e volo che segue il terreno."""
import pytest

from photo3d_server import piano_volo as pv
from photo3d_server import progetta, terreno
from tests.test_terreno import tegola_finta

AREA = [(35.8240, 36.9540), (35.8240, 36.9600), (35.8300, 36.9600), (35.8300, 36.9540)]


@pytest.fixture(autouse=True)
def senza_cache():
    terreno._cache.clear()
    yield
    terreno._cache.clear()


def test_il_menu_degli_obiettivi_e_completo_e_coerente():
    ids = [o["id"] for o in progetta.OBIETTIVI]
    assert ids == ["orto", "dem", "modello3d", "ispezione", "ricognizione", "gsd"]
    for o in progetta.OBIETTIVI:
        assert o["minimo"] < o["valore"] < o["massimo"]
        assert o["nome"] and o["descrizione"] and o["unita"]
    with pytest.raises(ValueError):
        progetta.obiettivo("inventato")


def test_la_quota_e_l_inverso_del_gsd():
    cam = pv.camera("mini4pro")
    q = progetta.quota_per_gsd(cam, 2.0, alta=True)
    assert cam.gsd_cm(q, alta=True) == pytest.approx(2.0, abs=0.01)


def test_un_dem_a_5_cm_chiede_un_gsd_piu_fine_della_cella():
    assert progetta.gsd_richiesto("dem", 5.0) == pytest.approx(2.0)
    assert progetta.gsd_richiesto("orto", 2.0) == 2.0
    with pytest.raises(ValueError):
        progetta.gsd_richiesto("orto", 0)


def test_l_ortofoto_viene_un_solo_blocco_nadirale():
    r = progetta.progetta(AREA, "orto", 2.0)
    blocchi = r["piano"]["blocchi"]
    assert len(blocchi) == 1
    assert blocchi[0]["inclinazione"] == -90
    assert r["gsd"] == pytest.approx(2.0, abs=0.05)
    assert r["conti"]["totale"]["scatti"] > 0
    assert any("GSD" in m for m in r["motivi"])


def test_il_modello_3d_aggiunge_due_passate_oblique_incrociate():
    r = progetta.progetta(AREA, "modello3d", 2.0)
    blocchi = r["piano"]["blocchi"]
    assert len(blocchi) == 3
    assert [b["inclinazione"] for b in blocchi] == [-90, -45, -45]
    assert blocchi[1]["orientamento"] != blocchi[2]["orientamento"]
    assert any("oblique" in m for m in r["motivi"])


def test_un_dettaglio_impossibile_non_sfora_i_120_metri():
    r = progetta.progetta(AREA, "orto", 10.0)          # 10 cm/px chiederebbero oltre 500 m
    assert r["quota"] == progetta.QUOTA_MASSIMA
    assert any("120" in m for m in r["motivi"])
    r2 = progetta.progetta(AREA, "ispezione", 0.1)     # e nemmeno si scende sotto il minimo
    assert r2["quota"] == progetta.QUOTA_MINIMA


def test_l_area_va_chiusa_da_almeno_tre_vertici():
    with pytest.raises(ValueError):
        progetta.progetta([(35.82, 36.95), (35.83, 36.96)], "orto", 2.0)


def test_le_strisciate_seguono_il_lato_lungo():
    stretta = [(35.8240, 36.9540), (35.8240, 36.9560), (35.8340, 36.9560), (35.8340, 36.9540)]
    r = progetta.progetta(stretta, "orto", 3.0)        # il lato lungo è nord-sud
    assert r["piano"]["blocchi"][0]["orientamento"] == 0


def test_la_quota_di_ogni_punto_tiene_la_distanza_dal_suolo(monkeypatch):
    """Dove il terreno sale di 30 m il drone sale di 30 m: il GSD resta quello voluto."""
    quote = progetta.quote_che_seguono_il_terreno(
        [(35.82, 36.95)] * 3, agl=80.0, quota_decollo=250.0, quote_suolo=[250.0, 265.0, 280.0])
    assert quote == [80.0, 95.0, 110.0]
    # senza dato del terreno si resta alla quota nominale, non si inventa
    assert progetta.quote_che_seguono_il_terreno([(0, 0)], 80.0, 250.0, [None]) == [80.0]
    # e non si sfora mai il tetto né si scende troppo
    alte = progetta.quote_che_seguono_il_terreno([(0, 0), (0, 0)], 100.0, 250.0, [300.0, 100.0])
    assert alte == [progetta.QUOTA_MASSIMA, progetta.QUOTA_MINIMA]


def test_il_piano_che_segue_il_terreno_da_una_quota_a_ogni_waypoint(monkeypatch):
    def finta(z, x, y):
        return tegola_finta(250.0 + (y % 5) * 10)      # a tegole diverse, quote diverse
    monkeypatch.setattr(terreno, "scarica_tegola", finta)
    r = progetta.progetta(AREA, "orto", 3.0, segui_terreno=True)
    piano = r["piano"]
    assert piano["seguiTerreno"] is True and "quotaDecollo" in piano
    quote = piano["blocchi"][0]["quote"]
    percorso, _ = pv.percorso_da_blocco(piano["blocchi"][0], piano)
    assert len(quote) == len(percorso.punti)
    assert percorso.quote == quote
    assert any("segue il terreno" in m for m in r["motivi"])
    # e si può tornare indietro
    progetta.togli_terreno(piano)
    assert "quote" not in piano["blocchi"][0] and "seguiTerreno" not in piano


def test_senza_rete_il_piano_esce_lo_stesso_a_quota_costante(monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: None)
    r = progetta.progetta(AREA, "orto", 3.0, segui_terreno=True)
    assert "quote" not in r["piano"]["blocchi"][0]
    assert any("non disponibili" in m for m in r["motivi"])
    assert r["conti"]["totale"]["scatti"] > 0


def test_le_quote_seguono_i_punti_quando_la_rotta_si_spezza_in_tratte():
    """Il difetto che si pagherebbe in volo: dalla seconda batteria in poi le quote devono
    essere quelle dei punti di quella tratta, non le prime della lista."""
    punti = [(35.82 + i * 0.0005, 36.95) for i in range(40)]
    p = pv.Percorso(nome="lunga", punti=punti, quota=60.0, quote=[60.0 + i for i in range(40)],
                    modo="per_punto", velocita=3.0, passo_foto=10.0)
    tratte = p.tratte(minuti_batteria=1.0)
    assert len(tratte) > 1
    for t in tratte:
        assert len(t.percorso.quote) == len(t.percorso.punti)
        assert t.percorso.quote[0] == 60.0 + t.da
        assert t.percorso.quota_del_punto(0) == 60.0 + t.da
    ripresa = p.da_ripresa(10)
    assert ripresa.quote[0] == 70.0 and len(ripresa.quote) == len(ripresa.punti)


def test_i_numeri_del_blocco_dicono_fin_dove_si_sale():
    p = pv.Percorso(nome="salita", punti=[(35.82, 36.95), (35.83, 36.95)], quota=60.0, quote=[60.0, 130.0])
    dati = p.json(18.0, pv.camera("mini4pro"), alta=True)
    assert dati["seguiTerreno"] is True and dati["quotaMin"] == 60.0 and dati["quotaMax"] == 130.0
    assert "quota_oltre_120" in dati["avvisi"]          # il tetto guarda la quota più alta davvero volata
