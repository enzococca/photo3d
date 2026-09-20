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
    # Il terreno sale di 50 m: per restare a 100 m DAL SUOLO servono 150 m sopra il decollo, e si
    # danno. Tagliare a 120 vorrebbe dire volare a 70 m dal suolo invece di 100 — e su una salita
    # più forte finire sotto il livello del terreno. In basso invece si resta sopra il minimo:
    # volare più alti del voluto non fa danni.
    alte = progetta.quote_che_seguono_il_terreno([(0, 0), (0, 0)], 100.0, 250.0, [300.0, 100.0])
    assert alte == [150.0, progetta.QUOTA_MINIMA]
    # il solo tetto è quello tecnico del drone
    assert progetta.quote_che_seguono_il_terreno([(0, 0)], 100.0, 0.0, [900.0]) == [progetta.TETTO_SUL_DECOLLO]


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
    # seguendo il terreno la distanza dal suolo è quella voluta: l'avviso non è «oltre la legge»
    # ma «il drone di serie non sale così»
    assert "terreno_oltre_120" in dati["avvisi"] and "quota_oltre_120" not in dati["avvisi"]


# ---- i decolli per tratta e il terreno

def _tegola_che_sale_a_nord(z, x, y):
    """Più a nord, più alto: venti metri fra il fondo e la cima dell'area."""
    from PIL import Image
    img = Image.new("RGB", (256, 256))
    pixel = img.load()
    for riga in range(256):
        q = 270.0 - riga * 0.2                      # la riga 0 è il nord
        v = int(round((q + 32768.0) * 256))
        for col in range(256):
            pixel[col, riga] = ((v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF)
    return img


def test_la_tratta_che_decolla_dalla_cima_vola_piu_bassa_rispetto_al_suo_decollo(monkeypatch):
    """Le quote del file si misurano da dove il drone decolla davvero. Se una tratta parte dalla
    cima del tell e il piano era riferito alla piana, le sue quote vanno abbassate del dislivello,
    o volerebbe più alta del voluto — e dall'altra parte, più bassa."""
    monkeypatch.setattr(terreno, "scarica_tegola", _tegola_che_sale_a_nord)
    sud, nord = (35.8240, 36.9570), (35.8300, 36.9570)
    piano = {"nome": "tell", "camera": "mini4pro", "alta": False, "minutiBatteria": 18,
             "decollo": list(sud),
             "blocchi": [{"tipo": "griglia", "nome": "A", "area": [list(p) for p in AREA], "quota": 60,
                          "inclinazione": -90, "avanti": 80, "lato": 70, "orientamento": 0,
                          "velocita": 5, "modo": "per_punto", "seguiTerreno": True}]}
    progetta.applica_terreno(piano)
    base = pv.tratte_del_piano(piano)[0]
    # ora la stessa tratta decolla dalla cima, a nord
    piano["decolli"] = {base.chiave: list(nord)}
    assert progetta.decolli_da_rimisurare(piano) is True
    progetta.rinfresca_terreno(piano)
    assert progetta.decolli_da_rimisurare(piano) is False
    dalla_cima = pv.tratte_del_piano(piano)[0]
    dislivello = piano["suoloDecolli"][base.chiave]["suolo"] - piano["quotaDecollo"]
    assert dislivello > 3.0                          # la cima sta più in alto
    differenze = [a - b for a, b in zip(base.percorso.quote, dalla_cima.percorso.quote)]
    dentro = [d for d, a, b in zip(differenze, base.percorso.quote, dalla_cima.percorso.quote)
              if 10.0 < b < 120.0 and 10.0 < a < 120.0]
    assert dentro and all(abs(d - dislivello) < 0.2 for d in dentro)


def test_senza_decollo_suo_la_tratta_resta_com_e(monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", _tegola_che_sale_a_nord)
    piano = {"nome": "tell", "camera": "mini4pro", "alta": False, "minutiBatteria": 18,
             "blocchi": [{"tipo": "griglia", "nome": "A", "area": [list(p) for p in AREA], "quota": 60,
                          "inclinazione": -90, "avanti": 80, "lato": 70, "orientamento": 0,
                          "velocita": 5, "modo": "per_punto", "seguiTerreno": True}]}
    progetta.applica_terreno(piano)
    t = pv.tratte_del_piano(piano)[0]
    assert t.percorso.quote == piano["blocchi"][0]["quote"][:len(t.percorso.punti)]
    assert progetta.decolli_da_rimisurare(piano) is False


def test_un_decollo_spostato_dopo_non_si_usa_finche_non_e_rimisurato(monkeypatch):
    """Se il punto salvato non è più quello, la correzione non si applica: meglio nessuna che una
    sbagliata, e al salvataggio si rimisura."""
    monkeypatch.setattr(terreno, "scarica_tegola", _tegola_che_sale_a_nord)
    piano = {"nome": "tell", "camera": "mini4pro", "alta": False, "minutiBatteria": 18,
             "decollo": [35.8240, 36.9570], "decolli": {"0-1": [35.8300, 36.9570]},
             "blocchi": [{"tipo": "griglia", "nome": "A", "area": [list(p) for p in AREA], "quota": 60,
                          "inclinazione": -90, "avanti": 80, "lato": 70, "orientamento": 0,
                          "velocita": 5, "modo": "per_punto", "seguiTerreno": True}]}
    progetta.applica_terreno(piano)
    corretta = pv.tratte_del_piano(piano)[0].percorso.quote
    piano["decolli"]["0-1"] = [35.8270, 36.9570]          # spostato a metà costa
    non_toccata = pv.tratte_del_piano(piano)[0].percorso.quote
    assert non_toccata == piano["blocchi"][0]["quote"][:len(non_toccata)]
    assert non_toccata != corretta
    assert progetta.decolli_da_rimisurare(piano) is True


def test_se_il_piano_sale_oltre_il_limite_di_serie_lo_si_dice_coi_numeri():
    """Un DJI di serie si ferma a 120 m sopra il decollo. Se il piano chiede di più va detto, e va
    detto quanto resterebbe dal suolo lasciando il limite com'è."""
    # terreno che sale di 80 m, distanza voluta 60: servono 140 m sul decollo
    avvisi = progetta.avvisi_di_quota([60.0, 100.0, 140.0], [250.0, 290.0, 330.0], 250.0)
    assert len(avvisi) == 1
    a = avvisi[0]
    assert a["tipo"] == "oltre_limite_di_serie" and a["quotaMassima"] == 140.0
    assert a["dalSuoloSeNonAlzi"] == 40.0          # a 120 m sul decollo, lassù resterebbero 40 m dal suolo
    assert a["pericolo"] is False
    # una salita di 130 m: a 120 sul decollo si sarebbe SOTTO il terreno
    grave = progetta.avvisi_di_quota([60.0, 190.0], [250.0, 380.0], 250.0)[0]
    assert grave["dalSuoloSeNonAlzi"] == -10.0 and grave["pericolo"] is True
    # sotto il limite non si dice niente
    assert progetta.avvisi_di_quota([60.0, 95.0], [250.0, 285.0], 250.0) == []
    assert progetta.avvisi_di_quota([], [], 250.0) == []


# ---- il piano si porta dietro il terreno

def test_il_piano_porta_con_se_il_terreno_per_il_telefono(monkeypatch):
    """Le quote si contano da dove il drone decolla davvero. Con la griglia dentro il piano il
    telefono legge il suolo sotto il drone, senza rete, e riporta le quote a quel punto."""
    import html
    import json
    import re
    monkeypatch.setattr(terreno, "scarica_tegola", _tegola_che_sale_a_nord)
    piano = {"nome": "tell", "camera": "mini4pro", "alta": False, "minutiBatteria": 18,
             "decollo": [35.8240, 36.9570],
             "blocchi": [{"tipo": "griglia", "nome": "A", "area": [list(p) for p in AREA], "quota": 60,
                          "inclinazione": -90, "avanti": 80, "lato": 70, "orientamento": 0,
                          "velocita": 5, "modo": "per_punto", "seguiTerreno": True}]}
    progetta.applica_terreno(piano)
    g = piano["terreno"]
    assert g["righe"] * g["colonne"] == len(g["quote"]) <= progetta.NODI_MASSIMI
    assert g["riferimento"] == [35.824, 36.957] and g["suoloRiferimento"] == piano["quotaDecollo"]
    # copre l'area con un margine, così si può decollare anche un po' fuori
    assert g["sud"] < min(p[0] for p in AREA) and g["ovest"] < min(p[1] for p in AREA)
    assert g["sud"] + g["righe"] * g["passoLat"] > max(p[0] for p in AREA)
    # e viaggia dentro il KML che scarica il telefono, senza rompere il file per gli altri
    kml = pv.kml_del_piano(piano)
    m = re.search(r'<Data name="photo3d:terreno"><value>(.*?)</value>', kml, re.S)
    assert m and json.loads(html.unescape(m.group(1)))["righe"] == g["righe"]
    import xml.etree.ElementTree as ET
    ET.fromstring(kml)
    letto = pv.leggi_kml("tell", kml, pv.camera("mini4pro"))
    assert letto.percorsi[0].quote                      # le rotte si rileggono come prima


def test_un_area_grande_allarga_la_maglia_invece_di_gonfiare_il_file(monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", _tegola_che_sale_a_nord)
    grande = [(35.80, 36.93), (35.80, 36.99), (35.85, 36.99), (35.85, 36.93)]        # ~5 x 5 km
    piano = {"nome": "grande", "camera": "mini4pro", "alta": False, "minutiBatteria": 18,
             "blocchi": [{"tipo": "griglia", "nome": "A", "area": [list(p) for p in grande], "quota": 110,
                          "inclinazione": -90, "avanti": 80, "lato": 70, "orientamento": 0,
                          "velocita": 5, "modo": "intervallo", "seguiTerreno": True}]}
    progetta.applica_terreno(piano)
    g = piano["terreno"]
    assert g["righe"] * g["colonne"] <= progetta.NODI_MASSIMI
    assert g["passoM"] > progetta.PASSO_GRIGLIA_M


def test_spegnendo_il_terreno_il_piano_lo_lascia_a_casa(monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", _tegola_che_sale_a_nord)
    piano = {"nome": "tell", "camera": "mini4pro", "alta": False, "minutiBatteria": 18,
             "blocchi": [{"tipo": "griglia", "nome": "A", "area": [list(p) for p in AREA], "quota": 60,
                          "inclinazione": -90, "avanti": 80, "lato": 70, "orientamento": 0,
                          "velocita": 5, "modo": "per_punto", "seguiTerreno": True}]}
    progetta.applica_terreno(piano)
    assert "terreno" in piano
    progetta.togli_terreno(piano)
    assert "terreno" not in piano and "suoloDecolli" not in piano
    assert pv.DATO_TERRENO not in pv.kml_del_piano(piano)


def test_un_piano_salvato_prima_prende_il_terreno_al_primo_salvataggio(monkeypatch):
    """Il caso del campo: test6 risalvato con la versione prima — quote in ordine, ma senza la
    griglia. Niente risultava «vecchio», e il telefono restava senza terreno."""
    monkeypatch.setattr(terreno, "scarica_tegola", _tegola_che_sale_a_nord)
    piano = {"nome": "tell", "camera": "mini4pro", "alta": False, "minutiBatteria": 18,
             "blocchi": [{"tipo": "griglia", "nome": "A", "area": [list(p) for p in AREA], "quota": 60,
                          "inclinazione": -90, "avanti": 80, "lato": 70, "orientamento": 0,
                          "velocita": 5, "modo": "per_punto", "seguiTerreno": True}]}
    progetta.applica_terreno(piano)
    quote = list(piano["blocchi"][0]["quote"])
    for chiave in ("terreno", "puntoDecollo", "suoloDecolli"):      # com'era un piano della 1.9.26
        piano.pop(chiave, None)
    assert progetta.blocchi_con_quote_vecchie(piano) == []
    assert progetta.decolli_da_rimisurare(piano) is True
    esito = progetta.rinfresca_terreno(piano)
    assert esito["rifatti"] == [0] and "terreno" in piano
    assert piano["blocchi"][0]["quote"] == quote                     # le quote restano quelle
    assert progetta.decolli_da_rimisurare(piano) is False


# ---- il terreno per i punti speciali, anche quando nessun blocco lo segue

def _piano_piatto_con_un_punto_speciale(discesa, decollo=(35.8240, 36.9570), dove=(35.8290, 36.9570)):
    return {"nome": "tell", "camera": "mini4pro", "alta": False, "minutiBatteria": 18, "decollo": list(decollo),
            "blocchi": [{"tipo": "griglia", "nome": "A", "area": [list(p) for p in AREA], "quota": 60,
                         "inclinazione": -90, "avanti": 80, "lato": 70, "orientamento": 0, "velocita": 5,
                         "modo": "per_punto",
                         "speciali": [{"id": "s1", "nome": "Target", "tipo": "foto", "punto": list(dove),
                                       "aggancio": False, "discesa": discesa}]}]}


def test_un_punto_speciale_che_scende_fa_misurare_il_suolo_anche_a_un_volo_piano(monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", _tegola_che_sale_a_nord)
    piano = _piano_piatto_con_un_punto_speciale({"modo": "suolo", "metri": 12})
    assert pv.esiti_degli_speciali(piano["blocchi"][0], piano)[0]["avvisi"] == ["senza_terreno"]
    assert progetta.decolli_da_rimisurare(piano) is True
    assert progetta.rinfresca_terreno(piano).get("suolo") is True
    assert progetta.decolli_da_rimisurare(piano) is False
    # il blocco NON è diventato un volo che segue il terreno: ha solo imparato dov'è il suolo
    assert not piano["blocchi"][0].get("seguiTerreno") and not piano["blocchi"][0].get("quote")
    esito = pv.esiti_degli_speciali(piano["blocchi"][0], piano)[0]
    assert esito["avvisi"] == [] and abs(esito["dalSuolo"] - 12.0) < 0.1
    # il punto sta a nord, più in alto del decollo: dodici metri dal suolo sono di più sul decollo
    assert esito["quotaBassa"] > 15.0
    volato = pv.percorsi_del_piano(piano)[0]
    assert volato.quote_piane and not volato.segue_terreno


def test_un_punto_speciale_messo_fuori_dal_terreno_noto_lo_fa_rimisurare(monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", _tegola_che_sale_a_nord)
    piano = _piano_piatto_con_un_punto_speciale({"modo": "suolo", "metri": 12})
    progetta.rinfresca_terreno(piano)
    piano["blocchi"][0]["speciali"][0]["punto"] = [35.8400, 36.9570]        # un chilometro più a nord
    assert progetta.decolli_da_rimisurare(piano) is True
    progetta.rinfresca_terreno(piano)
    assert progetta.decolli_da_rimisurare(piano) is False


def test_in_un_volo_piano_il_decollo_della_tratta_sposta_solo_le_quote_contate_dal_suolo(monkeypatch):
    """Un volo a quota fissa vale da qualunque decollo; la discesa «a dodici metri dal suolo» no:
    decollando dalla cima, più in alto, quella quota va abbassata del dislivello."""
    monkeypatch.setattr(terreno, "scarica_tegola", _tegola_che_sale_a_nord)
    piano = _piano_piatto_con_un_punto_speciale({"modo": "suolo", "metri": 12})
    progetta.rinfresca_terreno(piano)
    prima = pv.tratte_del_piano(piano)[-1]
    piano["decolli"] = {prima.chiave: [35.8300, 36.9570]}
    progetta.rinfresca_terreno(piano)
    dopo = pv.tratte_del_piano(piano)[-1]
    dislivello = piano["suoloDecolli"][prima.chiave]["suolo"] - piano["quotaDecollo"]
    assert dislivello > 3.0
    for i, (a, b) in enumerate(zip(prima.percorso.quote, dopo.percorso.quote)):
        s = dopo.percorso.sosta(i)
        if s and s.dal_suolo:
            assert abs((a - b) - dislivello) < 0.2
        else:
            assert a == b == 60.0


def test_spegnendo_il_terreno_resta_quello_che_serve_ai_punti_speciali(monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", _tegola_che_sale_a_nord)
    piano = _piano_piatto_con_un_punto_speciale({"modo": "suolo", "metri": 12})
    piano["blocchi"][0]["seguiTerreno"] = True
    progetta.applica_terreno(piano)
    progetta.togli_terreno(piano)
    assert piano.get("terreno") and not piano["blocchi"][0].get("quote")


def test_decollando_piu_in_basso_la_discesa_sul_decollo_non_finisce_nel_suolo(monkeypatch):
    """«Scendi a 12 m sul decollo» è contato dal decollo vero: se la tratta decolla più in basso del
    previsto quel punto scende con lei, e va rialzato fino a cinque metri dal suolo."""
    monkeypatch.setattr(terreno, "scarica_tegola", _tegola_che_sale_a_nord)
    # si progetta decollando dalla cima (nord), col punto speciale lì vicino: 12 m sul decollo vanno bene
    piano = _piano_piatto_con_un_punto_speciale({"modo": "decollo", "metri": 12}, decollo=(35.8300, 36.9570),
                                                dove=(35.8295, 36.9570))
    progetta.rinfresca_terreno(piano)
    prima = pv.tratte_del_piano(piano)[-1]
    esito = pv.esiti_degli_speciali(piano["blocchi"][0], piano)[0]
    assert esito["quotaBassa"] == 12.0 and "alzato" not in esito["avvisi"]
    # …ma quella tratta poi decolla dal fondo, una ventina di metri più giù
    piano["decolli"] = {prima.chiave: [35.8240, 36.9570]}
    progetta.rinfresca_terreno(piano)
    dopo = pv.tratte_del_piano(piano)[-1].percorso
    suolo = pv.suolo_della_griglia(piano["terreno"])
    k = next(i for i, s in enumerate(dopo.soste) if s and s.bassa)
    dal_suolo = dopo.quote[k] - (suolo(dopo.punti[k]) - piano["suoloDecolli"][prima.chiave]["suolo"])
    assert dopo.quote[k] > 12.0 and abs(dal_suolo - 5.0) < 0.3
    assert all(q == 60.0 for i, q in enumerate(dopo.quote) if dopo.sosta(i) is None)


# ---- un decollo rimasto in un'altra regione

def _piano_col_decollo_altrove(monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", _tegola_che_sale_a_nord)
    return {"nome": "altrove", "camera": "mini4pro", "alta": False, "minutiBatteria": 18,
            "decollo": [40.17532, 15.03920],                       # Acciaroli: il volo è a Tell Tuqan
            "blocchi": [{"tipo": "griglia", "nome": "A", "area": [list(p) for p in AREA], "quota": 40,
                         "inclinazione": -90, "avanti": 80, "lato": 70, "orientamento": 0,
                         "velocita": 5, "modo": "per_punto", "seguiTerreno": True}]}


def test_un_decollo_a_chilometri_dal_volo_non_fa_da_riferimento(monkeypatch):
    """Campo, 2026-09-20 (piano «test7»): il decollo era rimasto a 136 km, da un altro piano, e 500 m
    più in basso. Ogni waypoint finiva al tetto di 500 m, qualunque quota si scrivesse."""
    piano = _piano_col_decollo_altrove(monkeypatch)
    assert pv.decollo_lontano(piano) > 1_000_000
    progetta.applica_terreno(piano)
    quote = piano["blocchi"][0]["quote"]
    assert max(quote) < 80 and min(quote) >= 10                   # quote da rilievo, non il tetto
    assert pv.calcola(piano)["decolloLontanoM"] > 1_000_000
    # si ricorda il decollo dichiarato: «è stato spostato?» non deve rispondere sempre sì
    assert piano["puntoDecollo"] == piano["decollo"] and progetta.decolli_da_rimisurare(piano) is False
    assert pv.distanza(tuple(piano["riferimentoQuote"]), tuple(piano["blocchi"][0]["area"][0])) < 2000
    # e la griglia resta attorno al sito, con la sua maglia fitta
    assert piano["terreno"]["passoM"] <= 25.0


def test_con_il_decollo_al_suo_posto_non_cambia_niente(monkeypatch):
    piano = _piano_col_decollo_altrove(monkeypatch)
    piano["decollo"] = [35.8240, 36.9570]
    assert pv.decollo_lontano(piano) is None and pv.calcola(piano)["decolloLontanoM"] is None
    progetta.applica_terreno(piano)
    assert "riferimentoQuote" not in piano and piano["puntoDecollo"] == piano["decollo"]


def test_quote_tutte_al_tetto_sono_un_pericolo_da_dire():
    avvisi = progetta.avvisi_di_quota([500.0] * 12, [594.0] * 12, 85.0)
    assert avvisi[0]["alTetto"] is True and avvisi[0]["pericolo"] is True


def test_un_decollo_di_tratta_lontano_non_sposta_le_quote(monkeypatch):
    monkeypatch.setattr(terreno, "scarica_tegola", _tegola_che_sale_a_nord)
    piano = _piano_col_decollo_altrove(monkeypatch)
    piano["decollo"] = [35.8240, 36.9570]
    progetta.applica_terreno(piano)
    prima = pv.tratte_del_piano(piano)[0]
    piano["decolli"] = {prima.chiave: [40.17532, 15.03920]}
    progetta.rinfresca_terreno(piano)
    assert pv.tratte_del_piano(piano)[0].percorso.quote == prima.percorso.quote
    assert piano["terreno"]["passoM"] <= 25.0
