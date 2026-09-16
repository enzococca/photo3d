"""L'AI che consiglia il volo: la chiave registrata una volta, e le scelte che passano dal calcolo."""
import json
import urllib.error

import pytest

from photo3d_server import consiglio, piano_volo as pv, progetta, terreno
from tests.test_terreno import tegola_finta

AREA = [(35.8240, 36.9540), (35.8240, 36.9600), (35.8300, 36.9600), (35.8300, 36.9540)]
RISPOSTA = {"obiettivo": "dem", "valore": 4.0, "alta": True, "seguiTerreno": True,
            "avanti": 82, "lato": 72, "velocita": 4.0,
            "spiegazione": "Il tell è mosso: meglio seguire il terreno.", "avvertenze": ["Vento sopra i 100 m."]}


@pytest.fixture(autouse=True)
def casa_finta(tmp_path, monkeypatch):
    """La chiave dei test sta in una cartella temporanea: quella vera dell'utente non si tocca."""
    monkeypatch.setenv("PHOTO3D_CASA", str(tmp_path))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    terreno._cache.clear()
    yield
    terreno._cache.clear()


def test_la_chiave_si_registra_una_volta_e_resta():
    assert consiglio.stato()["pronta"] is False
    s = consiglio.salva_chiave("sk-ant-api03-DEMO-1234567890abcdef")
    assert s["pronta"] and s["origine"] == "registrata" and s["coda"] == "cdef"
    assert consiglio.chiave() == "sk-ant-api03-DEMO-1234567890abcdef"
    assert consiglio.file_chiave().read_text().strip().startswith("sk-ant-")
    assert oct(consiglio.file_chiave().stat().st_mode)[-3:] == "600"      # la legge solo l'utente
    assert consiglio.dimentica_chiave()["pronta"] is False


def test_una_chiave_sbagliata_si_rifiuta_subito():
    for k in ("", "   ", "la-mia-chiave", "sk-ant-corta"):
        with pytest.raises(consiglio.ErroreAI):
            consiglio.salva_chiave(k)
    assert not consiglio.file_chiave().exists()


def test_lo_stato_non_mostra_mai_la_chiave_intera():
    consiglio.salva_chiave("sk-ant-api03-SEGRETISSIMA-0000zzzz")
    testo = json.dumps(consiglio.stato())
    assert "SEGRETISSIMA" not in testo and "zzzz" in testo


def test_la_chiave_dell_ambiente_viene_prima(monkeypatch):
    consiglio.salva_chiave("sk-ant-api03-REGISTRATA-1111aaaa")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-api03-AMBIENTE-2222bbbb")
    assert consiglio.chiave().endswith("bbbb")
    assert consiglio.stato()["origine"] == "ambiente"


def test_il_json_si_legge_anche_dentro_un_blocco_di_codice():
    assert consiglio._json_dalla_risposta('```json\n{"obiettivo": "orto"}\n```')["obiettivo"] == "orto"
    assert consiglio._json_dalla_risposta('Ecco: {"valore": 2} spero vada bene')["valore"] == 2
    with pytest.raises(consiglio.ErroreAI):
        consiglio._json_dalla_risposta("mi dispiace, non saprei")


def test_senza_chiave_lo_dice_in_italiano_senza_andare_in_rete():
    with pytest.raises(consiglio.ErroreAI, match="Manca la chiave"):
        consiglio._chiedi_a_claude("s", "d")


def test_la_chiave_rifiutata_dal_servizio_si_spiega(monkeypatch):
    consiglio.salva_chiave("sk-ant-api03-DEMO-1234567890abcdef")

    def errore(*a, **k):
        raise urllib.error.HTTPError("u", 401, "Unauthorized", {}, None)

    monkeypatch.setattr(consiglio.urllib.request, "urlopen", errore)
    with pytest.raises(consiglio.ErroreAI, match="Chiave rifiutata"):
        consiglio._chiedi_a_claude("s", "d")


def test_se_il_servizio_non_risponde_si_ritenta_una_volta_sola(monkeypatch):
    consiglio.salva_chiave("sk-ant-api03-DEMO-1234567890abcdef")
    tentativi = []

    def caduta(*a, **k):
        tentativi.append(1)
        raise urllib.error.URLError("rete assente")

    monkeypatch.setattr(consiglio.urllib.request, "urlopen", caduta)
    monkeypatch.setattr(consiglio.time, "sleep", lambda s: None)
    with pytest.raises(consiglio.ErroreAI, match="senza AI"):
        consiglio._chiedi_a_claude("s", "d")
    assert len(tentativi) == 2


def test_il_consiglio_diventa_un_piano_vero(monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_finta(250.0 + (y % 5) * 6))
    monkeypatch.setattr(consiglio, "_chiedi_a_claude", lambda s, d, **k: json.dumps(RISPOSTA))
    r = consiglio.consiglia(AREA, "voglio un DEM a 4 cm", minuti_batteria=18)
    piano = r["piano"]
    assert piano["obiettivo"]["id"] == "dem"
    assert r["gsd"] == pytest.approx(progetta.gsd_richiesto("dem", 4.0), abs=0.2)
    assert piano["blocchi"][0]["avanti"] == 82 and piano["blocchi"][0]["lato"] == 72
    assert piano["blocchi"][0]["velocita"] == 4.0
    assert piano["seguiTerreno"] is True and piano["blocchi"][0]["quote"]
    assert r["ai"]["spiegazione"].startswith("Il tell")
    assert r["motivi"][0] == r["ai"]["spiegazione"] and "Vento sopra i 100 m." in r["motivi"]
    assert r["conti"]["totale"]["scatti"] > 0
    assert r["terreno"]["dislivello"] >= 0
    # e il piano è davvero volabile: ne escono i KMZ delle tratte
    nomi = [n for n, _ in pv.kmz_per_tratta(piano)]
    assert nomi and all(n.endswith(".kmz") for n in nomi)


def test_le_scelte_strambe_dell_ai_restano_dentro_i_limiti(monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", lambda z, x, y: tegola_finta(250.0))
    strana = dict(RISPOSTA, obiettivo="fantasia", valore=-3, avanti=200, lato="molto", velocita=99)
    monkeypatch.setattr(consiglio, "_chiedi_a_claude", lambda s, d, **k: json.dumps(strana))
    r = consiglio.consiglia(AREA, "qualcosa")
    b = r["piano"]["blocchi"][0]
    assert r["piano"]["obiettivo"]["id"] == "orto"          # obiettivo inventato: si torna all'ortofoto
    assert 60 <= b["avanti"] <= 90 and 60 <= b["lato"] <= 90
    assert 2 <= b["velocita"] <= 8
    assert progetta.QUOTA_MINIMA <= r["quota"] <= progetta.QUOTA_MASSIMA


def test_senza_area_non_si_chiama_nemmeno_l_ai(monkeypatch):
    monkeypatch.setattr(consiglio, "_chiedi_a_claude", lambda *a, **k: pytest.fail("non doveva chiamare"))
    with pytest.raises(consiglio.ErroreAI, match="Disegna prima l'area"):
        consiglio.consiglia([(35.82, 36.95)], "tutto")
