import pytest

from photo3d_server.open_pipeline import sfm


def test_lato_massimo_per_preset():
    assert sfm.lato_massimo("preview") == 1600
    assert sfm.lato_massimo("medium") == 2400
    assert sfm.lato_massimo("high") == 3200


def test_preset_sconosciuto_cade_su_medium():
    assert sfm.lato_massimo("pippo") == 2400


def test_abbinamento_esaustivo_fino_alla_soglia():
    """L'esaustivo cresce col quadrato: 150 foto = 11.000 coppie, 400 = 80.000."""
    assert sfm.modo_abbinamento(150) == "esaustivo"
    assert sfm.modo_abbinamento(sfm.SOGLIA_ESAUSTIVO) == "esaustivo"
    assert sfm.modo_abbinamento(sfm.SOGLIA_ESAUSTIVO + 1) == "sequenziale"
