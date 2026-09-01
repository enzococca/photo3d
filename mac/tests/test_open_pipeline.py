import pytest

from photo3d_server.open_pipeline import sfm, dense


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


def test_percentuale_letta_dalle_righe_di_openmvs():
    assert dense.percentuale("Estimated depth-maps 42%  (00m12s)") == 42.0
    assert dense.percentuale("Fusing depth-maps 100%") == 100.0
    assert dense.percentuale("Loading scene...") is None


def test_percentuale_ignora_i_numeri_fuori_scala():
    """Una riga con '250%' non è un avanzamento: meglio niente che una barra impazzita."""
    assert dense.percentuale("scene has 250% more points than expected") is None


def test_opzioni_densificazione_per_preset():
    assert "--resolution-level" in dense.opzioni_densificazione("medium", cuda=False)
    livello = dense.opzioni_densificazione("preview", cuda=False)
    assert livello[livello.index("--resolution-level") + 1] == "3"
    assert dense.opzioni_densificazione("high", cuda=False)[1] == "1"


def test_texture_piu_piccola_solo_in_anteprima():
    assert dense.opzioni_texture("preview")[1] == "4096"
    assert dense.opzioni_texture("medium")[1] == "8192"
    assert dense.opzioni_texture("high")[1] == "8192"


def test_senza_cuda_niente_uso_della_gpu():
    assert "--cuda-device" not in dense.opzioni_densificazione("high", cuda=False)
    assert "--cuda-device" in dense.opzioni_densificazione("high", cuda=True)


def test_esegui_traduce_le_percentuali_in_progress(monkeypatch, tmp_path):
    """Lo stdout di OpenMVS diventa PROGRESS per la coda, senza inventare bande globali."""
    righe = ["Loading scene...", "Estimated depth-maps 10%", "Estimated depth-maps 90%", "done"]
    avanzamenti = []

    class FintoProc:
        returncode = 0
        stdout = iter(r + "\n" for r in righe)
        def wait(self): return 0

    monkeypatch.setattr(dense.subprocess, "Popen", lambda *a, **k: FintoProc())
    dense.esegui(tmp_path / "DensifyPointCloud", [], "buildDepthMaps",
                 log=lambda r: None, avanza=lambda f, p: avanzamenti.append((f, p)))
    assert avanzamenti == [("buildDepthMaps", 10.0), ("buildDepthMaps", 90.0)]
