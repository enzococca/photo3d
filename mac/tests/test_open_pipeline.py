import pytest
import numpy as np

from photo3d_server.open_pipeline import sfm, dense, scala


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


def test_punto_sul_raggio_prende_il_piu_vicino_alla_camera():
    """Fra i punti dentro il cilindro vince quello davanti, che è la superficie vista."""
    origine = np.array([0.0, 0.0, 0.0])
    direzione = np.array([0.0, 0.0, 1.0])
    punti = np.array([
        [0.001, 0.0, 5.0],    # sulla linea, lontano  (retro dell'oggetto)
        [0.002, 0.0, 2.0],    # sulla linea, vicino   (fronte: questo)
        [1.000, 0.0, 1.0],    # vicinissimo ma fuori dal cilindro
    ])
    trovato = scala.punto_sul_raggio(punti, origine, direzione, raggio_cilindro=0.01)
    assert np.allclose(trovato, [0.002, 0.0, 2.0])


def test_punto_sul_raggio_torna_none_se_non_c_e_niente():
    """Tocco sullo sfondo: meglio nessuna scala che una scala inventata."""
    punti = np.array([[5.0, 5.0, 5.0]])
    assert scala.punto_sul_raggio(punti, np.zeros(3), np.array([0.0, 0.0, 1.0]), 0.01) is None


def test_fattore_di_scala_su_geometria_nota():
    """Due punti a 0.05 unità dichiarati 100 mm: il fattore deve essere 2000 mm/unità."""
    a = np.array([0.0, 0.0, 1.0])
    b = np.array([0.05, 0.0, 1.0])
    assert scala.fattore(a, b, lunghezza_mm=100.0) == pytest.approx(2000.0)


def test_fattore_rifiuta_due_punti_coincidenti():
    a = np.array([1.0, 1.0, 1.0])
    with pytest.raises(ValueError):
        scala.fattore(a, a.copy(), lunghezza_mm=100.0)
