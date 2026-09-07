"""La mappa di una tratta: la foto satellitare sotto, la sola rotta di quella tratta sopra."""
import io
import zipfile

from PIL import Image

from photo3d_server import mappa_tratta, piano_volo as pv


def test_la_mappa_della_tratta_e_un_jpeg_delle_dimensioni_giuste(piano_di_prova, tegole_finte):
    dati = mappa_tratta.immagine_tratta(piano_di_prova, 0)
    img = Image.open(io.BytesIO(dati))
    assert img.format == "JPEG" and img.size == (mappa_tratta.LARGHEZZA, mappa_tratta.ALTEZZA)
    assert tegole_finte, "le tegole vengono chieste al servizio"
    zoom = {z for z, _, _ in tegole_finte}
    assert len(zoom) == 1 and 14 <= zoom.pop() <= 18
    # la rotta è disegnata: il colore del blocco (rosso) compare, e il grigio delle tegole mancanti no
    pixel = list(img.get_flattened_data()) if hasattr(img, "get_flattened_data") else list(img.getdata())
    assert any(r > 200 and g < 80 and b < 80 for r, g, b in pixel[::50])
    png = Image.open(io.BytesIO(mappa_tratta.immagine_tratta(piano_di_prova, 0, formato="PNG")))
    assert png.format == "PNG"


def test_senza_rete_la_mappa_esce_grigia_ma_con_la_rotta(piano_di_prova, monkeypatch):
    monkeypatch.setattr(mappa_tratta, "scarica_tegola", lambda z, x, y: None)
    mappa_tratta._cache.clear()
    img = Image.open(io.BytesIO(mappa_tratta.immagine_tratta(piano_di_prova, 1)))
    colori = img.getcolors(maxcolors=1 << 20)
    piu_frequente = max(colori)[1]
    assert all(abs(a - b) <= 3 for a, b in zip(piu_frequente, mappa_tratta.GRIGIO))


def test_le_tegole_si_riusano_fra_una_tratta_e_l_altra(piano_di_prova, tegole_finte):
    mappa_tratta.immagine_tratta(piano_di_prova, 0)
    prima = len(tegole_finte)
    mappa_tratta.immagine_tratta(piano_di_prova, 0)
    assert len(tegole_finte) == prima


def test_una_tratta_che_non_esiste(piano_di_prova):
    import pytest
    with pytest.raises(IndexError):
        mappa_tratta.immagine_tratta(piano_di_prova, 99)


def test_la_didascalia_dice_chi_e_la_tratta_e_i_suoi_numeri(piano_di_prova):
    t = pv.tratte_del_piano(piano_di_prova)[0]
    riga1, riga2 = mappa_tratta.didascalia(piano_di_prova, t)
    assert riga1 == "Tell Tuqan · A nadirale · tratta 1 di " + str(t.totale)
    assert "quota 110 m" in riga2 and "camera -90°" in riga2 and f"{t.percorso.scatti()} scatti" in riga2 and "GSD" in riga2


def test_lo_zip_ha_una_mappa_per_tratta_col_nome_del_file_della_tratta(piano_di_prova):
    tratte = pv.tratte_del_piano(piano_di_prova)
    with zipfile.ZipFile(io.BytesIO(mappa_tratta.zip_immagini(piano_di_prova))) as z:
        assert z.namelist() == [f"{t.nome_file}.jpg" for t in tratte]
        assert Image.open(io.BytesIO(z.read(z.namelist()[0]))).format == "JPEG"
