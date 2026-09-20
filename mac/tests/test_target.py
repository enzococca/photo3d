"""I target a terra: il file del GNSS, i punti speciali che ne nascono, e i target del sito."""
import pytest

from photo3d_server import dem_locale, target
from photo3d_server import piano_volo as pv

SITO = (35.8277, 36.9588)


def test_da_utm_a_gradi_e_ritorno():
    for lat, lon in ((35.8277, 36.9588), (41.9, 12.5), (-33.9, 18.4), (60.1, 24.9)):
        zona = dem_locale.zona_utm(lon)
        est, nord = dem_locale.utm_da_latlon(lat, lon, zona, lat >= 0)
        lat2, lon2 = target.latlon_da_utm(est, nord, zona, lat >= 0)
        assert pv.distanza((lat, lon), (lat2, lon2)) < 0.01          # un centimetro


def test_il_numero_del_target_viene_dal_nome():
    assert [target.codice_del_nome(n) for n in ("T12", "target 3", "GCP_07", "5", "cima")] == [12, 3, 7, 5, None]


def _utm(lat, lon):
    return dem_locale.utm_da_latlon(lat, lon, 37, True)


def test_un_file_utm_senza_intestazione_si_capisce_dai_numeri():
    righe = []
    for k, (dlat, dlon) in enumerate(((0.0, 0.0), (0.001, 0.0), (0.0, 0.001)), 1):
        e, n = _utm(SITO[0] + dlat, SITO[1] + dlon)
        righe.append(f"T{k},{n:.3f},{e:.3f},{310 + k}")               # nord PRIMA dell'est, come tanti GNSS
    letti = target.leggi_csv("\n".join(righe), vicino_a=SITO)
    assert letti["crs"] == "EPSG:32637" and "zona_dedotta" in letti["avvisi"]
    assert [t["codice"] for t in letti["punti"]] == [1, 2, 3]
    assert pv.distanza((letti["punti"][0]["lat"], letti["punti"][0]["lon"]), SITO) < 0.05
    # le coordinate misurate restano quelle del file, al millimetro: sono loro i GCP
    e, n = _utm(*SITO)
    assert abs(letti["punti"][0]["est"] - e) < 0.001 and abs(letti["punti"][0]["nord"] - n) < 0.001


def test_in_gradi_a_tell_tuqan_l_ordine_si_sceglie_col_sito():
    """35,8 e 36,9 possono essere tutti e due latitudine o longitudine: decide quale mette i punti sul sito."""
    lat_lon = "A1;35,8277;36,9588;312,4\nA2;35,8290;36,9601;318,0"
    lon_lat = "A1;36,9588;35,8277;312,4\nA2;36,9601;35,8290;318,0"
    for testo in (lat_lon, lon_lat):
        letti = target.leggi_csv(testo, vicino_a=SITO)
        assert letti["crs"] == "EPSG:4326"
        assert pv.distanza((letti["punti"][0]["lat"], letti["punti"][0]["lon"]), SITO) < 1.0
        assert letti["punti"][0]["quota"] == 312.4                     # la virgola dei decimali, col punto e virgola
    assert "ordine_incerto" in target.leggi_csv(lat_lon)["avvisi"]


def test_con_l_intestazione_non_si_indovina_niente():
    letti = target.leggi_csv("name,longitude,latitude,elevation,code\ncima,36.9588,35.8277,330.5,4\n"
                             "fondo,36.9600,35.8260,305.0,9\n")
    assert [(t["nome"], t["codice"], t["quota"]) for t in letti["punti"]] == [("cima", 4, 330.5), ("fondo", 9, 305.0)]
    assert letti["punti"][0]["lat"] == 35.8277 and letti["avvisi"] == []


def test_un_file_sbagliato_lo_si_dice():
    with pytest.raises(target.ErroreTarget):
        target.leggi_csv("")
    with pytest.raises(target.ErroreTarget):
        target.leggi_csv("T1,4000000,300000,10")                       # metri, e nessuno dice di che zona
    with pytest.raises(target.ErroreTarget):
        target.leggi_csv("T1,4000000,300000,10", epsg=3003)            # Gauss-Boaga: non lo so leggere, e lo dico
    assert "senza_quota" in target.leggi_csv("T1,35.8277,36.9588", vicino_a=SITO)["avvisi"]


def _piano():
    rotta = [list(pv.sposta(SITO, 90.0, 40.0 * i)) for i in range(6)]
    return {"nome": "tell", "camera": "mini4pro", "minutiBatteria": 18,
            "blocchi": [{"nome": "b", "tipo": "percorso", "quota": 60, "punti": rotta}]}


def test_su_ogni_target_nasce_un_punto_speciale_con_la_scaletta():
    letti = target.leggi_csv("T1,35.8280,36.9590,312\nT2,35.8285,36.9600,318\nT3,35.8270,36.9595,309", vicino_a=SITO)
    piano = target.metti_nel_piano(_piano(), letti, metri=10)
    speciali = piano["blocchi"][0]["speciali"]
    assert [sp["nome"] for sp in speciali] == ["T1", "T2", "T3"]
    assert all(sp["scaletta"] and not sp["aggancio"] and sp["inclinazione"] == -90 for sp in speciali)
    # rimetterli non li raddoppia, e toglierli lascia il piano com'era
    target.metti_nel_piano(piano, letti)
    assert len(piano["blocchi"][0]["speciali"]) == 3
    target.togli_dal_piano(piano)
    assert "speciali" not in piano["blocchi"][0] and "target" not in piano


def test_alla_sessione_arrivano_solo_i_target_che_possono_fare_da_gcp(tmp_path):
    letti = target.leggi_csv("T1,35.8280,36.9590,312\ncima,35.8285,36.9600,318\nT3,35.8270,36.9595", vicino_a=SITO)
    assert target.scrivi_nella_sessione(tmp_path, letti) == 1          # «cima» non ha numero, T3 non ha quota
    assert (tmp_path / target.FILE_DELLA_SESSIONE).exists()
    assert target.scrivi_nella_sessione(tmp_path, None) == 0 and not (tmp_path / target.FILE_DELLA_SESSIONE).exists()


def test_i_target_del_sito_sono_quelli_sotto_le_foto():
    letti = target.leggi_csv("T1,35.8280,36.9590,312\nT2,35.8285,36.9600,318\nT3,35.8270,36.9595,309", vicino_a=SITO)
    qui = {"nome": "tell", "target": {"crs": letti["crs"], "punti": letti["punti"]}}
    altrove = {"nome": "roma", "target": {"crs": "EPSG:4326", "punti": [
        {"nome": f"R{k}", "codice": k, "lat": 41.9 + k * 1e-4, "lon": 12.5, "est": 12.5, "nord": 41.9, "quota": 20.0}
        for k in range(1, 5)]}}
    foto = [pv.sposta(SITO, g, 150.0) for g in (0, 90, 180, 270)]
    assert target.del_sito([altrove, qui], foto) is qui["target"]
    assert target.del_sito([altrove], foto) is None and target.del_sito([qui], []) is None
