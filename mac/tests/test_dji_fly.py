"""Il KMZ dentro DJI Fly: trovare la cartella dei waypoint, leggere le missioni fittizie, copiare
ogni tratta al posto di una di loro col nome giusto, o preparare le cartelle da trascinare."""
import io
from pathlib import Path
import sys
import zipfile

import pytest

from photo3d_server import dji_fly, piano_volo as pv
from photo3d_server.dji_fly import ErroreDjiFly


def test_la_cartella_dei_waypoint_si_trova_da_qualunque_livello(dispositivo_dji, tmp_path):
    radice, waypoint = dispositivo_dji["radice"], dispositivo_dji["waypoint"]
    assert dji_fly.normalizza(str(radice)) == waypoint
    assert dji_fly.normalizza(str(radice / "Android")) == waypoint
    assert dji_fly.normalizza(str(radice / "Android" / "data" / "dji.go.v5")) == waypoint
    assert dji_fly.normalizza(str(waypoint) + " ") == waypoint
    with pytest.raises(ErroreDjiFly):
        dji_fly.normalizza(str(tmp_path / "non-esiste"))
    with pytest.raises(ErroreDjiFly):
        dji_fly.normalizza(str(tmp_path))          # esiste, ma senza la struttura di DJI Fly
    assert isinstance(dji_fly.candidati(), list)   # dipende dalla macchina: basta che non esploda


def test_le_missioni_fittizie_si_leggono_dalla_piu_recente(dispositivo_dji):
    m = dji_fly.missioni(dispositivo_dji["waypoint"])
    assert [x.cartella for x in m] == [dispositivo_dji["uuid1"], dispositivo_dji["uuid2"]]   # nell'ordine di creazione
    assert all(x.punti == 2 and x.autore == "Photo3D" and x.dimensione > 0 for x in m)
    assert m[0].json()["cartella"] == dispositivo_dji["uuid1"]
    assert dji_fly.punti_del_kmz(b"non sono uno zip") == (None, None)


def test_ogni_tratta_finisce_al_posto_della_sua_missione_col_nome_giusto(dispositivo_dji, piano_di_prova):
    waypoint, u1, u2 = dispositivo_dji["waypoint"], dispositivo_dji["uuid1"], dispositivo_dji["uuid2"]
    tratte = pv.kmz_per_tratta(piano_di_prova)
    assert len(tratte) >= 2
    due = tratte[:2]
    esiti = dji_fly.copia(waypoint, due, [u2, u1])
    assert [e["contenitore"] for e in esiti] == [u2, u1]
    # stesso contenuto (punti, autore), ma con l'ora di creazione della fittizia
    for u, (nome, dati) in ((u2, due[0]), (u1, due[1])):
        scritto = (waypoint / u / f"{u}.kmz").read_bytes()
        assert dji_fly.info_kmz(scritto)[:2] == dji_fly.info_kmz(dati)[:2] and dji_fly.info_kmz(scritto)[2] != dji_fly.info_kmz(dati)[2]
    assert sorted(p.name for p in (waypoint / u1).iterdir()) == [f"{u1}.kmz"]   # nessun file in più
    riletta = next(m for m in dji_fly.missioni(waypoint) if m.cartella == u2)
    assert riletta.punti == dji_fly.punti_del_kmz(due[0][1])[0] and riletta.punti > 2
    # gli errori parlano chiaro: contenitori pochi, doppi, inesistenti, nomi strani
    with pytest.raises(ErroreDjiFly, match="servono 2 contenitori"):
        dji_fly.copia(waypoint, due, [u1])
    with pytest.raises(ErroreDjiFly, match="due tratte"):
        dji_fly.copia(waypoint, due, [u1, u1])
    with pytest.raises(ErroreDjiFly, match="non c'è la missione"):
        dji_fly.copia(waypoint, due, [u1, "spuria-che-non-esiste"])
    with pytest.raises(ErroreDjiFly, match="non valido"):
        dji_fly.copia(waypoint, due, [u1, "../fuori"])
    with pytest.raises(ErroreDjiFly, match="nessuna tratta"):
        dji_fly.copia(waypoint, [], [])


def test_le_cartelle_pronte_da_trascinare(dispositivo_dji, piano_di_prova):
    u1, u2 = dispositivo_dji["uuid1"], dispositivo_dji["uuid2"]
    tratte = pv.kmz_per_tratta(piano_di_prova)[:2]
    dati = dji_fly.zip_contenitori(tratte, [u1, u2])
    with zipfile.ZipFile(io.BytesIO(dati)) as z:
        assert sorted(z.namelist()) == sorted([f"{u1}/{u1}.kmz", f"{u2}/{u2}.kmz", "LEGGIMI.txt"])
        assert z.read(f"{u1}/{u1}.kmz") == tratte[0][1]
        assert "waypoint" in z.read("LEGGIMI.txt").decode()


def test_i_dispositivi_mtp_esistono_solo_su_windows():
    assert dji_fly.e_mtp("mtp://DJI RC 2/Internal shared storage") and not dji_fly.e_mtp("/Volumes/SD")
    if not sys.platform.startswith("win"):
        assert dji_fly.dispositivi_mtp() == []


def test_la_copia_rilegge_e_verifica(dispositivo_dji):
    waypoint, u1 = dispositivo_dji["waypoint"], dispositivo_dji["uuid1"]
    esiti = dji_fly.copia(waypoint, [("a.kmz", b"x" * 100)], [u1])
    assert esiti[0]["byte"] == 100 and esiti[0]["letti"] == 100 and esiti[0]["verificato"] is True


def test_la_copia_temporanea_di_idroid_non_e_il_telecomando(tmp_path, piano_di_prova):
    import pytest
    finto = tmp_path / "Library/Containers/com.leonboettger.idroid/Data/tmp/waypoint"
    (finto / "AAA").mkdir(parents=True)
    (finto / "AAA" / "AAA.kmz").write_bytes(b"x")
    assert dji_fly.e_copia_locale(finto) and not dji_fly.e_copia_locale(tmp_path / "DJI RC 2/Android/data/dji.go.v5/files/waypoint")
    with pytest.raises(dji_fly.ErroreDjiFly, match="iDroid"):
        dji_fly.copia(finto, [("a.kmz", b"x")], ["AAA"])


def test_le_anteprime_finiscono_in_map_preview_e_nello_zip(dispositivo_dji):
    import io as io_, zipfile as zf
    waypoint, u1, u2 = dispositivo_dji["waypoint"], dispositivo_dji["uuid1"], dispositivo_dji["uuid2"]
    due = [("a.kmz", b"x" * 10), ("b.kmz", b"y" * 20)]
    esiti = dji_fly.copia(waypoint, due, [u1, u2], [b"JPG1", None])
    assert (waypoint / "map_preview" / u1 / f"{u1}.jpg").read_bytes() == b"JPG1"
    assert esiti[0]["anteprima"].endswith(f"{u1}.jpg") and "anteprima" not in esiti[1]
    assert not (waypoint / "map_preview" / u2).exists()
    with zf.ZipFile(io_.BytesIO(dji_fly.zip_contenitori(due, [u1, u2], [b"JPG1", b"JPG2"]))) as z:
        nomi = z.namelist()
        assert f"{u1}/{u1}.kmz" in nomi and f"map_preview/{u1}/{u1}.jpg" in nomi and f"map_preview/{u2}/{u2}.jpg" in nomi
        assert "map_preview" in z.read("LEGGIMI.txt").decode()


def test_il_nome_in_dji_fly_e_l_ora_di_creazione_del_template(dispositivo_dji):
    m = dji_fly.missioni(dispositivo_dji["waypoint"])
    assert all(x.creata and x.nome_dji for x in m)
    import re
    assert re.fullmatch(r"\d\d/\d\d/\d{4} \d\d:\d\d:\d\d", m[0].nome_dji) and m[0].json()["nomeDji"] == m[0].nome_dji
    assert dji_fly.info_kmz(b"non sono uno zip") == (None, None, None)


def test_la_copia_di_idroid_si_elenca_ma_solo_per_leggere(tmp_path, monkeypatch, dispositivo_dji):
    finto = tmp_path / "Library/Containers/com.leonboettger.idroid/Data/tmp/waypoint"
    finto.mkdir(parents=True)
    u1 = dispositivo_dji["uuid1"]
    (finto / u1).mkdir(); (finto / u1 / f"{u1}.kmz").write_bytes(dispositivo_dji["fittizia"])
    monkeypatch.setattr(dji_fly, "COPIE_IDROID", [str(finto)])
    monkeypatch.setattr(dji_fly, "_modelli_percorso", lambda: [])
    assert dji_fly.candidati() == [finto] and dji_fly.e_copia_locale(finto)
    assert [m.cartella for m in dji_fly.missioni(finto)] == [u1]


def test_il_kmz_scritto_nella_fittizia_ne_eredita_l_ora_di_creazione(dispositivo_dji, piano_di_prova):
    waypoint, u1 = dispositivo_dji["waypoint"], dispositivo_dji["uuid1"]
    prima = dji_fly.info_kmz((waypoint / u1 / f"{u1}.kmz").read_bytes())[2]
    assert prima
    nostro = pv.kmz_per_tratta(piano_di_prova)[0]
    assert dji_fly.info_kmz(nostro[1])[2] != prima
    dji_fly.copia(waypoint, [nostro], [u1])
    dopo = (waypoint / u1 / f"{u1}.kmz").read_bytes()
    assert dji_fly.info_kmz(dopo) == (len(pv.tratte_del_piano(piano_di_prova)[0].percorso.punti), "Photo3D", prima)
    # anche nel template ci sono createTime e updateTime, allineati
    import zipfile as zf, io as io_, re
    with zf.ZipFile(io_.BytesIO(dopo)) as z:
        testo = z.read("wpmz/template.kml").decode()
    assert re.search(r"<wpml:createTime>(\d+)<", testo).group(1) == re.search(r"<wpml:updateTime>(\d+)<", testo).group(1) == str(int(round(prima * 1000)))
    # con l'ora data esplicitamente, e nello zip
    esplicita = 1_700_000_000.0
    dji_fly.copia(waypoint, [nostro], [u1], None, [esplicita])
    assert dji_fly.info_kmz((waypoint / u1 / f"{u1}.kmz").read_bytes())[2] == esplicita
    with zf.ZipFile(io_.BytesIO(dji_fly.zip_contenitori([nostro], [u1], None, [esplicita]))) as z:
        assert dji_fly.info_kmz(z.read(f"{u1}/{u1}.kmz"))[2] == esplicita
    assert dji_fly.con_create_time(b"non sono uno zip", 1.0) == b"non sono uno zip"


def test_sul_mac_solo_volumes_e_un_dispositivo(tmp_path, monkeypatch):
    monkeypatch.setattr(dji_fly, "SOLO_VOLUMI", True)
    assert dji_fly.e_copia_locale(tmp_path / "Downloads/waypoint")
    assert not dji_fly.e_copia_locale(Path("/Volumes/SD/Android/data/dji.go.v5/files/waypoint"))
    monkeypatch.setattr(dji_fly, "SOLO_VOLUMI", False)
    assert not dji_fly.e_copia_locale(tmp_path / "Downloads/waypoint")
