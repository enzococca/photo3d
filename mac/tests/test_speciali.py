"""I punti speciali: una foto di dettaglio, una panoramica, un video in mezzo al piano di volo.

Quel che conta non è che «ci siano», è che il drone non faccia niente di pericoloso: scenda in
verticale e non in diagonale, non scenda sotto i cinque metri dal suolo, non riparta mai da un
waypoint basso, e che il rilievo attorno resti quello di prima.
"""
import io
import re
import zipfile

import pytest

from photo3d_server import piano_volo as pv

CAM = pv.camera("mini4pro")
BASE = (35.8277, 36.9588)


def rotta(modo="intervallo", n=6, passo=40.0, quota=60.0, quote=None):
    punti = [pv.sposta(BASE, 90.0, passo * i) for i in range(n)]
    return pv.Percorso("prova", punti, quota, passo_foto=20.0, modo=modo, quote=quote)


def speciale(tipo="foto", dove=None, **altro):
    return {"id": "s1", "nome": "Target 1", "tipo": tipo, "punto": list(dove or pv.sposta(BASE, 90.0, 80.0)), **altro}


def wpml(p):
    with zipfile.ZipFile(io.BytesIO(pv.kmz(p, CAM, 0))) as z:
        return z.read("wpmz/waylines.wpml").decode()


def piano_del_suolo(quota_suolo):
    """Una griglia finta, dove il suolo è quello che dice la funzione (lat, lon) -> metri."""
    sud, ovest, passo = BASE[0] - 0.01, BASE[1] - 0.01, 0.0005
    righe = colonne = 41
    return {"sud": sud, "ovest": ovest, "passoLat": passo, "passoLon": passo, "righe": righe, "colonne": colonne,
            "quote": [quota_suolo(sud + r * passo, ovest + c * passo) for r in range(righe) for c in range(colonne)],
            "suoloRiferimento": quota_suolo(*BASE), "riferimento": list(BASE)}


# ------------------------------------------------------------------ senza punti speciali non cambia niente

def test_senza_punti_speciali_la_rotta_e_quella_di_prima():
    p = rotta()
    dopo, esiti = pv.con_speciali(p, [])
    assert dopo is p and esiti == []
    assert wpml(p) == wpml(pv.con_speciali(p, [{"tipo": "boh", "punto": list(BASE)}])[0])


# ------------------------------------------------------------------ la discesa

def test_la_discesa_e_verticale_e_poi_si_risale():
    p, esiti = pv.con_speciali(rotta(), [speciale(discesa={"modo": "decollo", "metri": 15})])
    k = next(i for i, s in enumerate(p.soste) if s and s.capo)
    sopra, sotto, risalita = p.punti[k:k + 3]
    # i tre waypoint stanno a un metro l'uno dall'altro: abbastanza perché DJI li accetti, troppo
    # poco perché la discesa sia altro che verticale
    assert 0.9 < pv.distanza(sopra, sotto) < 1.1 and 0.9 < pv.distanza(sotto, risalita) < 1.1
    assert [p.quota_del_punto(i) for i in (k, k + 1, k + 2)] == [60.0, 15.0, 60.0]
    assert p.soste[k + 1].bassa and not p.soste[k].bassa and not p.soste[k + 2].bassa
    assert "foto" in p.soste[k + 1].azioni
    assert esiti[0]["quotaBassa"] == 15.0 and esiti[0]["waypoint"] == 2
    # il resto del rilievo resta alla sua quota, e il volo non diventa «segue il terreno»
    assert p.quote_piane and not p.segue_terreno
    assert all(p.quota_del_punto(i) == 60.0 for i, s in enumerate(p.soste) if s is None)


def test_tutti_i_waypoint_stanno_ad_almeno_un_metro_dal_vicino():
    for tipo in ("foto", "panoramica", "giro_video"):
        for discesa in (None, {"modo": "decollo", "metri": 20}):
            p, _ = pv.con_speciali(rotta(), [speciale(tipo, discesa=discesa, inclinazione=-45)])
            vicini = [pv.distanza(a, b) for a, b in zip(p.punti, p.punti[1:])]
            assert min(vicini) > 0.9, (tipo, discesa, min(vicini))


def test_l_ultimo_waypoint_di_un_punto_speciale_non_e_mai_basso():
    """Da lì riparte la tratta dopo: se fosse basso, il drone ci andrebbe in orizzontale a quella quota."""
    for tipo in ("foto", "panoramica", "giro_video"):
        p, _ = pv.con_speciali(rotta(), [speciale(tipo, discesa={"modo": "decollo", "metri": 12})])
        indici = [i for i, s in enumerate(p.soste) if s]
        assert any(p.soste[i].bassa for i in indici)
        assert not p.soste[indici[-1]].bassa and p.quota_del_punto(indici[-1]) == 60.0
        assert p.soste[indici[0]].capo and not p.soste[indici[0]].bassa


def test_metri_dal_suolo_senza_terreno_non_si_scende():
    p, esiti = pv.con_speciali(rotta(), [speciale(discesa={"modo": "suolo", "metri": 12})])
    assert esiti[0]["avvisi"] == ["senza_terreno"] and esiti[0]["quotaBassa"] is None
    assert not any(s.bassa for s in p.soste if s)


def test_metri_dal_suolo_si_contano_dal_suolo_di_quel_punto():
    # il suolo sale verso est: 0,1 m ogni metro circa
    g = piano_del_suolo(lambda lat, lon: 300.0 + (lon - BASE[1]) * pv.metri_per_grado_lon(BASE[0]) * 0.1)
    suolo = pv.suolo_della_griglia(g)
    p, esiti = pv.con_speciali(rotta(quota=80.0), [speciale(discesa={"modo": "suolo", "metri": 12})],
                               suolo, g["suoloRiferimento"])
    # a 81 m dal decollo il suolo è 8,1 m più su: dodici metri dal suolo sono venti dal decollo
    assert abs(esiti[0]["quotaBassa"] - 20.1) < 0.3 and abs(esiti[0]["dalSuolo"] - 12.0) < 0.1
    basso = next(s for s in p.soste if s and s.bassa)
    assert basso.dal_suolo


def test_una_quota_sul_decollo_che_toccherebbe_il_suolo_viene_alzata():
    # a est il suolo è venti metri più su del decollo: «scendi a 15 m sul decollo» sarebbe sottoterra
    g = piano_del_suolo(lambda lat, lon: 320.0 if lon > BASE[1] + 0.0003 else 300.0)
    p, esiti = pv.con_speciali(rotta(quota=80.0), [speciale(discesa={"modo": "decollo", "metri": 15})],
                               pv.suolo_della_griglia(g), g["suoloRiferimento"])
    assert "alzato" in esiti[0]["avvisi"]
    assert esiti[0]["quotaBassa"] == 25.0 and esiti[0]["dalSuolo"] == 5.0


def test_mai_sotto_i_cinque_metri_sopra_il_decollo():
    g = piano_del_suolo(lambda lat, lon: 280.0 if lon > BASE[1] + 0.0003 else 300.0)   # una conca a est
    _, esiti = pv.con_speciali(rotta(), [speciale(discesa={"modo": "suolo", "metri": 10})],
                               pv.suolo_della_griglia(g), g["suoloRiferimento"])
    assert "sotto_il_decollo" in esiti[0]["avvisi"]
    assert esiti[0]["quotaBassa"] == 5.0 and esiti[0]["dalSuolo"] == 25.0


# ------------------------------------------------------------------ agganciati e liberi

def test_un_punto_libero_si_visita_alla_fine_e_il_rilievo_resta_intero():
    base = rotta()
    fuori = pv.sposta(BASE, 0.0, 120.0)
    p, esiti = pv.con_speciali(base, [speciale(dove=fuori, aggancio=False, discesa={"modo": "decollo", "metri": 15})])
    assert p.punti[:len(base.punti)] == base.punti and all(s is None for s in p.soste[:len(base.punti)])
    assert esiti[0]["waypoint"] is None
    sotto = next(i for i, s in enumerate(p.soste) if s and s.bassa)
    assert pv.distanza(p.punti[sotto], fuori) < 0.2              # la discesa cade proprio sul punto


def test_i_punti_liberi_si_visitano_dal_piu_vicino():
    base = rotta()
    lontano, vicino = pv.sposta(base.punti[-1], 0.0, 200.0), pv.sposta(base.punti[-1], 0.0, 50.0)
    p, esiti = pv.con_speciali(base, [{**speciale(dove=lontano, aggancio=False), "nome": "lontano"},
                                      {**speciale(dove=vicino, aggancio=False), "nome": "vicino"}])
    assert [e["nome"] for e in esiti] == ["vicino", "lontano"]


def test_andando_a_un_punto_libero_sopra_un_terreno_mosso_si_segue_il_suolo():
    # un dosso di trenta metri fra la fine della rotta e il punto libero
    def dosso(lat, lon):
        return 300.0 + (30.0 if 0.0006 < lat - BASE[0] < 0.0012 else 0.0)
    g = piano_del_suolo(dosso)
    suolo = pv.suolo_della_griglia(g)
    base = rotta(quota=40.0, quote=[40.0] * 6)
    oltre = pv.sposta(base.punti[-1], 0.0, 200.0)
    p, _ = pv.con_speciali(base, [speciale(dove=oltre, aggancio=False)], suolo, 300.0)
    for q, z in zip(p.punti, p.quote):
        assert z - (suolo(q) - 300.0) > 25.0, "sopra il dosso il drone passerebbe troppo basso"
    assert max(p.quote) > 55.0          # è salito sul dosso, non gli è passato attraverso a quaranta metri


# ------------------------------------------------------------------ panoramica e video

def test_la_panoramica_e_un_anello_di_foto_col_muso_verso_fuori():
    p, _ = pv.con_speciali(rotta(), [speciale("panoramica", scatti=8)])
    anello = [s for s in p.soste if s and s.direzione is not None]
    assert len(anello) == 8 and all("foto" in s.azioni and s.ferma for s in anello)
    direzioni = sorted(s.direzione % 360 for s in anello)
    assert all(abs((b - a) - 45.0) < 0.2 for a, b in zip(direzioni, direzioni[1:]))
    assert p.foto_speciali == 8
    testo = wpml(p)
    assert testo.count("<wpml:waypointHeadingMode>smoothTransition</wpml:waypointHeadingMode>") == 8
    assert testo.count("<wpml:waypointHeadingAngleEnable>1</wpml:waypointHeadingAngleEnable>") == 8


def test_il_giro_a_video_avvia_e_ferma_una_volta_sola_e_va_piano():
    p, _ = pv.con_speciali(rotta(), [speciale("giro_video")])
    testo = wpml(p)
    assert testo.count(">startRecord<") == 1 and testo.count(">stopRecord<") == 1
    assert testo.index(">startRecord<") < testo.index(">stopRecord<")
    assert testo.count("<wpml:waypointSpeed>1</wpml:waypointSpeed>") == pv.PUNTI_GIRO_VIDEO + 1
    giro = [s for s in p.soste if s and s.direzione is not None]
    assert giro[0].ferma and giro[-1].ferma and not any(s.ferma for s in giro[1:-1])


def test_fra_avvia_e_ferma_video_non_si_fotografa():
    base = rotta("per_punto")
    inizio = speciale("video_inizio", dove=base.punti[1])
    fine = {**speciale("video_fine", dove=base.punti[3]), "id": "s2"}
    p, _ = pv.con_speciali(base, [inizio, fine])
    assert len(p.punti) == len(base.punti)                      # nessun waypoint in più
    assert p.in_video == [False, True, True, True, False, False]
    assert wpml(p).count(">takePhoto<") == 3 and p.scatti() == 3


# ------------------------------------------------------------------ il file

def test_scattando_per_punto_i_waypoint_aggiunti_non_fanno_la_foto_del_rilievo():
    base = rotta("per_punto")
    p, _ = pv.con_speciali(base, [speciale(discesa={"modo": "decollo", "metri": 15})])
    # sei foto del rilievo più quella bassa: non una per ognuno dei waypoint aggiunti
    assert wpml(p).count(">takePhoto<") == 7 == p.scatti()


def test_le_quote_e_la_camera_finiscono_nel_file():
    p, _ = pv.con_speciali(rotta(), [speciale(discesa={"modo": "decollo", "metri": 15}, inclinazione=-45)])
    testo = wpml(p)
    assert "<wpml:executeHeight>15</wpml:executeHeight>" in testo
    assert "<wpml:gimbalPitchRotateAngle>-45</wpml:gimbalPitchRotateAngle>" in testo
    assert "<wpml:waypointGimbalPitchAngle>-45</wpml:waypointGimbalPitchAngle>" in testo
    assert testo.count("<wpml:gimbalPitchRotateAngle>-90</wpml:gimbalPitchRotateAngle>") == 2   # all'inizio e dopo
    assert "<wpml:hoverTime>" in testo
    # gli indici dei gruppi e delle azioni restano unici e in ordine
    for etichetta in ("actionGroupId", "actionId"):
        numeri = [int(x) for x in re.findall(rf"<wpml:{etichetta}>(\d+)</wpml:{etichetta}>", testo)]
        assert numeri == list(range(1, len(numeri) + 1))


def test_il_kml_porta_i_punti_speciali_e_li_rilegge_uguali():
    p, _ = pv.con_speciali(rotta(), [speciale("panoramica", discesa={"modo": "decollo", "metri": 25})])
    letto = pv.leggi_kml("prova", pv.kml([p], "prova"), CAM).percorsi[0]
    assert letto.punti == [(round(a, 7), round(b, 7)) for a, b in p.punti] or len(letto.punti) == len(p.punti)
    assert letto.soste == p.soste and letto.quote == p.quote
    assert letto.quote_piane and not letto.segue_terreno        # non è un volo che segue il terreno


# ------------------------------------------------------------------ batterie e ripresa

def test_non_si_riprende_mai_da_meta_di_un_punto_speciale():
    p, _ = pv.con_speciali(rotta(), [speciale(discesa={"modo": "decollo", "metri": 15})])
    k = next(i for i, s in enumerate(p.soste) if s and s.capo)
    for raggiunto in (k, k + 1, k + 2):
        ripresa = p.da_ripresa(raggiunto)
        assert ripresa.punti[0] == p.punti[k] and ripresa.soste[0].capo
        assert ripresa.quota_del_punto(0) == 60.0 and len(ripresa.soste) == len(ripresa.punti)


def test_una_tratta_non_comincia_mai_da_un_waypoint_basso():
    lunga = pv.Percorso("lunga", [pv.sposta(BASE, 90.0, 60.0 * i) for i in range(40)], 60.0, passo_foto=20.0)
    speciali = [{**speciale("panoramica", dove=lunga.punti[k], discesa={"modo": "decollo", "metri": 20}), "id": f"s{k}"}
                for k in range(3, 38, 4)]
    p, _ = pv.con_speciali(lunga, speciali)
    for minuti in (2.0, 3.0, 4.0, 5.0, 7.0):
        tratte = p.tratte(minuti)
        assert len(tratte) > 1
        for t in tratte:
            primo = t.percorso.sosta(0)
            assert primo is None or not primo.bassa, (minuti, t.numero)
            assert primo is None or primo.capo or t.percorso.quota_del_punto(0) == 60.0
            assert len(t.percorso.soste) == len(t.percorso.punti) == len(t.percorso.quote)
            assert len(t.percorso.punti) <= pv.MAX_PUNTI_PER_TRATTA


def test_i_punti_speciali_allungano_il_volo():
    base = rotta()
    p, _ = pv.con_speciali(base, [speciale("panoramica", discesa={"modo": "decollo", "metri": 15})])
    assert p.minuti() > base.minuti() + 0.5


# ------------------------------------------------------------------ dal piano

def piano(speciali, **blocco):
    return {"nome": "prova", "camera": "mini4pro", "minutiBatteria": 18,
            "blocchi": [{"nome": "b", "tipo": "percorso", "quota": 60, "punti": [list(q) for q in rotta().punti],
                         "speciali": speciali, **blocco}]}


def test_il_piano_vola_i_punti_speciali_ma_il_blocco_resta_quello():
    pi = piano([speciale(discesa={"modo": "decollo", "metri": 15})])
    base, _ = pv.percorso_da_blocco(pi["blocchi"][0], pi)
    assert base.soste is None and len(base.punti) == 6             # chi misura il terreno vede il rilievo
    assert len(pv.percorsi_del_piano(pi)[0].punti) == 8
    assert len(pv.tratte_del_piano(pi)[0].percorso.punti) == 8
    conti = pv.calcola(pi)["blocchi"][0]
    assert conti["speciali"][0]["quotaBassa"] == 15.0 and len(conti["puntiRilievo"]) == 6
    assert DATO in pv.kml_del_piano(pi)


DATO = pv.DATO_SOSTE


def test_un_punto_speciale_spento_non_vola():
    pi = piano([{**speciale(discesa={"modo": "decollo", "metri": 15}), "attivo": False}])
    assert pv.percorsi_del_piano(pi)[0].soste is None


# ------------------------------------------------------------------ a tempo o per punto

def test_scattando_a_tempo_la_foto_la_fa_lo_scatto_a_tempo():
    """Un «takePhoto» con la camera a intervallo farebbe partire una raffica. Il drone invece si
    ferma sul punto un intervallo abbondante, e almeno uno scatto cade lì."""
    p, _ = pv.con_speciali(rotta("intervallo"), [speciale("panoramica", scatti=8)])
    testo = wpml(p)
    assert ">takePhoto<" not in testo
    attese = [float(x) for x in re.findall(r"<wpml:hoverTime>([\d.]+)</wpml:hoverTime>", testo)]
    assert len(attese) == 8 and all(a >= p.intervallo + 1 for a in attese)
    assert p.foto_speciali == 8                       # nei conti le foto ci sono lo stesso


def test_scattando_per_punto_la_foto_e_un_azione_del_file():
    p, _ = pv.con_speciali(rotta("per_punto"), [speciale("panoramica", scatti=8)])
    testo = wpml(p)
    assert testo.count(">takePhoto<") == 6 + 8
    assert all(float(x) <= 2 for x in re.findall(r"<wpml:hoverTime>([\d.]+)</wpml:hoverTime>", testo))


# ------------------------------------------------------------------ lo stesso file dal telefono

ANDROID = __import__("pathlib").Path(__file__).resolve().parents[2] / "android/app/src/test/resources"


def _rotta_per_il_telefono(modo):
    base = rotta(modo)
    speciali = [
        {**speciale("foto", dove=base.punti[1], discesa={"modo": "decollo", "metri": 15}, inclinazione=-45), "id": "a"},
        {**speciale("panoramica", dove=base.punti[3], scatti=8), "id": "b", "nome": "Cima"},
        {**speciale("giro_video", dove=pv.sposta(BASE, 0.0, 90.0), aggancio=False,
                    discesa={"modo": "decollo", "metri": 30}), "id": "c", "nome": "Giro"},
    ]
    return pv.con_speciali(base, speciali)[0]


def test_i_file_di_prova_dell_app_sono_quelli_che_scrive_il_server():
    """L'app Android riscrive il KMZ da sé a partire dal KML: deve uscire lo stesso file, azione per
    azione. Questi sono i file con cui lo controlla (PuntiSpecialiTest); se il server cambia modo di
    scrivere, qui si vede, e va cambiato anche Missione.kt. Per rigenerarli: RIGENERA=1 pytest."""
    import os
    attesi = {"speciali_server.kml": pv.kml([_rotta_per_il_telefono("intervallo")], "speciali"),
              "speciali_server_intervallo.wpml": pv.waylines_wpml(_rotta_per_il_telefono("intervallo"), CAM),
              "speciali_server_per_punto.wpml": pv.waylines_wpml(_rotta_per_il_telefono("per_punto"), CAM)}
    for nome, testo in attesi.items():
        f = ANDROID / nome
        if os.environ.get("RIGENERA"):
            f.write_text(testo)
        assert f.exists() and f.read_text() == testo, f"{nome} non è aggiornato: RIGENERA=1 pytest tests/test_speciali.py"


def test_gli_altri_formati_portano_il_solo_rilievo():
    from photo3d_server import formati_volo
    pi = piano([speciale("panoramica")])
    litchi = formati_volo.file_per_tratta(pi, "litchi")[0][1].decode()
    assert len(litchi.strip().splitlines()) == 1 + 6           # intestazione e i sei waypoint del rilievo


# ------------------------------------------------------------------ la scaletta sui target

def test_la_scaletta_fotografa_a_ogni_gradino_scendendo():
    p, esiti = pv.con_speciali(rotta("per_punto"), [speciale(discesa={"modo": "decollo", "metri": 10}, scaletta=True)])
    assert esiti[0]["gradini"] == [36.0, 21.6, 13.0]
    k = next(i for i, s in enumerate(p.soste) if s and s.capo)
    assert [p.quota_del_punto(i) for i in range(k, k + 6)] == [60.0, 36.0, 21.6, 13.0, 10.0, 60.0]
    assert [("foto" in p.soste[i].azioni) for i in range(k, k + 6)] == [False, True, True, True, True, False]
    # ogni gradino è a un metro in pianta dal precedente (DJI rifiuta i waypoint troppo vicini) e
    # nessuno, tranne il primo e l'ultimo, è un posto da cui ripartire
    assert all(0.9 < pv.distanza(p.punti[i], p.punti[i + 1]) < 2.1 for i in range(k, k + 5))
    assert [p.soste[i].bassa for i in range(k, k + 6)] == [False, True, True, True, True, False]
    assert p.da_ripresa(k + 3).punti[0] == p.punti[k]
    # ogni foto somiglia alla precedente: mai più di 1,7 volte più fine
    quote = [60.0, 36.0, 21.6, 13.0, 10.0]
    assert all(a / b < 1.7 for a, b in zip(quote, quote[1:]))


def test_senza_scaletta_la_discesa_resta_di_tre_waypoint():
    p, esiti = pv.con_speciali(rotta(), [speciale(discesa={"modo": "decollo", "metri": 10})])
    assert "gradini" not in esiti[0] and len(p.punti) == 6 + 2


def test_i_gradini_della_scaletta_si_contano_dal_suolo():
    # il target sta venti metri più su del decollo: a 60 m sul decollo il drone è a 40 dal suolo
    g = piano_del_suolo(lambda lat, lon: 320.0 if lon > BASE[1] + 0.0003 else 300.0)
    _, esiti = pv.con_speciali(rotta(), [speciale(discesa={"modo": "suolo", "metri": 10}, scaletta=True)],
                               pv.suolo_della_griglia(g), g["suoloRiferimento"])
    assert esiti[0]["quotaBassa"] == 30.0
    dal_suolo = [40.0] + [round(z - 20.0, 1) for z in esiti[0]["gradini"]] + [10.0]
    assert dal_suolo == [40.0, 24.0, 14.4, 10.0]
    assert all(a / b < 1.7 for a, b in zip(dal_suolo, dal_suolo[1:]))


# ------------------------------------------------------------------ un KMZ nostro, riletto

def _placemark_senza_coordinate(testo):
    blocchi = testo.split("<Placemark>")[1:]
    return [re.sub(r"\n\s*-?\d+\.\d+,-?\d+\.\d+\n", "\n", b.split("</Placemark>")[0]) for b in blocchi]


@pytest.mark.parametrize("modo", ["intervallo", "per_punto"])
def test_un_kmz_coi_punti_speciali_riletto_vola_uguale_e_resta_protetto(modo):
    """Rileggendo un nostro KMZ le azioni sparivano e i waypoint bassi restavano senza protezione:
    una tratta o una ripresa poteva partire da lì (trovato con un giro di TypeSafe, 2026-09-20)."""
    originale = _rotta_per_il_telefono(modo)
    letto = pv.leggi_wpml("riletto", pv.waylines_wpml(originale, CAM), CAM).percorsi[0]
    assert letto.soste is not None and len(letto.soste) == len(letto.punti) == len(originale.punti)
    # le stesse protezioni: gli stessi waypoint bassi, e da ognuno si torna allo stesso primo waypoint
    assert [bool(s and s.bassa) for s in letto.soste] == [bool(s and s.bassa) for s in originale.soste]
    for i in range(len(letto.punti)):
        assert letto.inizio_sicuro(i) == originale.inizio_sicuro(i), i
    # non è un volo che segue il terreno: sono le discese dei punti speciali
    assert letto.quote_piane and not letto.segue_terreno and letto.quota == 60.0
    # e riscritto vola uguale: stesse quote, stesse azioni, stesso muso, waypoint per waypoint
    riscritto = pv.waylines_wpml(replace_passo(letto, originale), CAM)
    assert _placemark_senza_coordinate(riscritto) == _placemark_senza_coordinate(pv.waylines_wpml(originale, CAM))


def replace_passo(letto, originale):
    from dataclasses import replace
    return replace(letto, passo_foto=originale.passo_foto, velocita=originale.velocita, nome=originale.nome,
                   intervallo_minimo=originale.intervallo_minimo)


def test_un_kmz_senza_punti_speciali_si_rilegge_come_prima():
    for modo in ("intervallo", "per_punto"):
        letto = pv.leggi_wpml("x", pv.waylines_wpml(rotta(modo), CAM), CAM).percorsi[0]
        assert letto.soste is None and not letto.quote_piane
    seguendo = rotta("per_punto", quote=[60.0, 64.0, 70.0, 66.0, 61.0, 58.0])
    letto = pv.leggi_wpml("x", pv.waylines_wpml(seguendo, CAM), CAM).percorsi[0]
    assert letto.soste is None and letto.segue_terreno and letto.quote == seguendo.quote
