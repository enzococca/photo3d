import pytest
import numpy as np

from photo3d_server.open_pipeline import sfm, dense, scala, pulizia, esporta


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


def test_texture_senza_seam_leveling_sui_reperti_scuri():
    """Su una ciotola quasi nera il livellamento di OpenMVS esplode (verificato dal vivo):
    bordi saturi e patch schiacciate a nero. Va spento in entrambe le forme."""
    o = dense.opzioni_texture("medium")
    assert o[o.index("--global-seam-leveling") + 1] == "0"
    assert o[o.index("--local-seam-leveling") + 1] == "0"
    assert o[o.index("--empty-color") + 1] == "2105376"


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


def test_densifica_usa_lo_spazio_undistorto_senza_image_folder(monkeypatch, tmp_path):
    """InterfaceCOLMAP legge images/ e sparse/ dentro lo spazio: niente --image-folder."""
    spazio = tmp_path / "denso"
    spazio.mkdir()
    (spazio / "scene_dense.mvs").touch()
    chiamate = []

    class FintoProc:
        returncode = 0
        stdout = iter(())
        def wait(self): return 0

    def finto_popen(argv, **kwargs):
        chiamate.append([str(a) for a in argv])
        return FintoProc()

    monkeypatch.setattr(dense.subprocess, "Popen", finto_popen)
    openmvs = tmp_path / "openmvs"
    denso = dense.densifica(openmvs, spazio, "medium", cuda=False,
                            log=lambda r: None, avanza=lambda f, p: None)

    assert chiamate[0] == [str(openmvs / "InterfaceCOLMAP"), "-i", str(spazio),
                           "-o", str(spazio / "scene.mvs")]
    assert not any("--image-folder" in a for a in chiamate[0])
    assert chiamate[1][0] == str(openmvs / "DensifyPointCloud")
    assert "-w" in chiamate[1] and str(spazio) in chiamate[1]
    assert denso == spazio / "scene_dense.mvs"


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


# ============================================================================
# FINDING 1: Test coverage for calcola() and raggio() with duck-typed fakes
# ============================================================================

class FintaCamera:
    """Pinhole senza distorsione: cam_from_img normalizza rispetto a f e centro."""
    width, height = 100, 100
    def cam_from_img(self, punti):
        return (np.asarray(punti, dtype=float) - 50.0) / 100.0   # f=100, c=(50,50)


class FintaPosa:
    def inverse(self): return self
    translation = np.zeros(3)
    class rotation:
        @staticmethod
        def matrix(): return np.eye(3)


class FintaImmagine:
    def __init__(self, nome): self.name = nome; self.camera_id = 1
    # in pycolmap 4.1.1 cam_from_world è un metodo, non una proprietà
    def cam_from_world(self): return FintaPosa()


def test_raggio_dal_punto_principale():
    """Pixel (50, 50) è il punto principale; ray deve essere (0,0,0) + t*(0,0,1)."""
    camera = FintaCamera()
    immagine = FintaImmagine("test.jpg")
    origine, direzione = scala.raggio(camera, immagine, [50, 50])
    assert np.allclose(origine, [0, 0, 0])
    assert np.allclose(direzione, [0, 0, 1])


def test_punto_sul_raggio_con_direzione_non_unitaria():
    """Direzione (0, 0, 7.0) non unitaria deve dare lo stesso risultato che (0, 0, 1.0)."""
    origine = np.array([0.0, 0.0, 0.0])
    punti = np.array([
        [0.001, 0.0, 5.0],
        [0.002, 0.0, 2.0],
        [1.000, 0.0, 1.0],
    ])
    trovato_unitario = scala.punto_sul_raggio(punti, origine, np.array([0.0, 0.0, 1.0]), 0.01)
    trovato_non_unitario = scala.punto_sul_raggio(punti, origine, np.array([0.0, 0.0, 7.0]), 0.01)
    assert np.allclose(trovato_unitario, trovato_non_unitario)


def test_calcola_con_metodo_targets_dice_non_supportati():
    """Metodo 'targets' (marker codificati) deve tornare None e loggare 'supportati'."""
    scale_json = {
        "method": "targets",
        "photo": "test",
        "a": [50, 50],
        "b": [60, 60],
        "lengthMM": 100.0,
    }
    logs = []
    risultato = scala.calcola(scale_json, None, np.array([[0, 0, 0]]), log=logs.append)
    assert risultato is None
    assert any("supportati" in l for l in logs)


def test_calcola_foto_non_allineata_torna_none():
    """Foto non fra quelle allineate → None + log menzionando lo stem."""
    class FintaRicostruzione:
        images = {}
        cameras = {}

    scale_json = {
        "method": "tap",
        "photo": "missing",
        "a": [50, 50],
        "b": [60, 60],
        "lengthMM": 100.0,
    }
    logs = []
    risultato = scala.calcola(scale_json, FintaRicostruzione(), np.array([[0, 0, 0]]), log=logs.append)
    assert risultato is None
    assert any("missing" in l and "allineate" in l for l in logs)


def test_calcola_misura_una_distanza_nota():
    """Cloud sintetico con due punti a distanza nota, camera e tap misurati e controllati.

    Setup:
    - Camera a origine, guardando giù +z con focale 100, centro (50, 50).
    - Tap ai pixel (50, 50) e (100, 50) per raggi divergenti:
      * Raggio 1: origin (0,0,0), direction (0,0,1)
      * Raggio 2: origin (0,0,0), direction (0.447, 0, 0.894) normalizzato
    - Cloud: due punti su raggi a z=1.0: (0, 0, 1) e (0.5, 0, 1)
    - Distanza 3D: 0.5 unità
    - Dichiarata 50 mm → fattore = 50 / 0.5 = 100 mm/unità.
    """
    class FintaRicostruzione:
        images = {"test.jpg": FintaImmagine("test.jpg")}
        cameras = {1: FintaCamera()}

    # Cloud: due punti su raggi divergenti + padding per geometria
    punti = np.array([
        [0.0, 0.0, 1.0],    # su raggio 1 a z=1
        [0.5, 0.0, 1.0],    # su raggio 2 a z=1, distanza 0.5
        [-1.0, -1.0, 0.0],  # padding
        [1.5, 1.0, 2.0],    # padding
    ])

    scale_json = {
        "method": "tap",
        "photo": "test",
        "a": [50, 50],      # pixel principale → raggio 1
        "b": [100, 50],     # pixel divergente → raggio 2
        "lengthMM": 50.0,
    }
    logs = []
    risultato = scala.calcola(scale_json, FintaRicostruzione(), punti, log=logs.append)

    assert risultato is not None
    assert risultato["method"] == "tap"
    assert risultato["factor"] == pytest.approx(100.0)
    assert risultato["lengthMM"] == 50.0
    assert risultato["photo"] == "test"
    assert set(risultato.keys()) == {"method", "factor", "lengthMM", "photo"}
    assert any("fattore" in l for l in logs)


def test_calcola_tocco_nel_vuoto_lascia_senza_scala():
    """Punti lontani dai raggi → None + log 'senza scala'."""
    class FintaRicostruzione:
        images = {"test.jpg": FintaImmagine("test.jpg")}
        cameras = {1: FintaCamera()}

    # Cloud lontano dai raggi
    punti = np.array([
        [10.0, 10.0, 10.0],
    ])

    scale_json = {
        "method": "tap",
        "photo": "test",
        "a": [50, 50],
        "b": [60, 50],
        "lengthMM": 50.0,
    }
    logs = []
    risultato = scala.calcola(scale_json, FintaRicostruzione(), punti, log=logs.append)

    assert risultato is None
    assert any("senza scala" in l for l in logs)


# ============================================================================
# pulizia.py: RANSAC plane removal, DBSCAN seed cluster, outlier removal
# ============================================================================

def test_grappolo_del_seme_non_e_il_piu_grande():
    """La lezione della ciotola: 'il grappolo più grande' sbaglia quando il tavolo è enorme."""
    punti = np.array([[0.0, 0, 0], [0.1, 0, 0], [0.2, 0, 0],   # tavolo, grappolo 0
                      [5.0, 0, 0], [5.1, 0, 0]])                # oggetto, grappolo 1
    etichette = np.array([0, 0, 0, 1, 1])
    seme = np.array([5.05, 0.0, 0.0])
    assert pulizia.grappolo_del_seme(etichette, punti, seme) == 1


def test_grappolo_del_seme_ignora_il_rumore():
    """DBSCAN marca il rumore con -1: un seme finito lì non deve scegliere il rumore."""
    punti = np.array([[0.0, 0, 0], [5.0, 0, 0], [5.1, 0, 0]])
    etichette = np.array([-1, 1, 1])
    assert pulizia.grappolo_del_seme(etichette, punti, np.array([0.01, 0.0, 0.0])) == 1


def test_la_pulizia_si_tira_indietro_se_toglie_troppo():
    """Il guscio visivo al 96% aveva cancellato tutto: da qui in poi non può più succedere."""
    righe = []
    assert pulizia.applica_o_rinuncia(10_000, 9_000, righe.append) is True
    assert pulizia.applica_o_rinuncia(10_000, 500, righe.append) is False
    assert any("tiro indietro" in r for r in righe)


def test_soglia_di_rinuncia_al_novanta_per_cento():
    assert pulizia.SOGLIA_RINUNCIA == pytest.approx(0.10)
    assert pulizia.applica_o_rinuncia(1000, 100, lambda r: None) is True
    assert pulizia.applica_o_rinuncia(1000, 99, lambda r: None) is False


def test_dentro_maschera_legge_bianco_come_oggetto():
    maschera = np.zeros((10, 20), dtype=np.uint8)
    maschera[2:6, 3:9] = 255
    uv = np.array([[5.0, 3.0],      # dentro il bianco
                   [15.0, 8.0],     # sul nero
                   [-1.0, 4.0],     # fuori dall'immagine
                   [19.0, 9.0]])
    dentro = pulizia.dentro_maschera(maschera, uv)
    assert dentro.tolist() == [True, False, False, False]


def test_guscio_scarta_solo_chi_e_fuori_in_troppe_viste():
    """Le maschere sono imperfette: un punto perso in una vista su dieci deve restare."""
    visto_dentro = np.array([9, 1])       # punto 0 dentro in 9 viste, punto 1 in 1 vista
    visto_totale = np.array([10, 10])
    tenuti = pulizia.decide_guscio(visto_dentro, visto_totale, frazione_minima=0.6)
    assert tenuti.tolist() == [True, False]


def test_guscio_tiene_i_punti_che_nessuna_maschera_vede():
    """Senza informazione non si butta: è la regola che ha salvato la ciotola."""
    tenuti = pulizia.decide_guscio(np.array([0]), np.array([0]), frazione_minima=0.6)
    assert tenuti.tolist() == [True]


def test_nomi_uscita_sono_quelli_che_le_app_si_aspettano(tmp_path):
    nomi = esporta.nomi_uscita(tmp_path)
    assert nomi["model"].name == "model.obj"
    assert nomi["pointCloud"].name == "nuvola.ply"
    assert nomi["model"].parent == tmp_path


def test_applica_fattore_scala_attorno_all_origine():
    punti = np.array([[1.0, 0.0, 0.0], [0.0, 2.0, 0.0]])
    scalati = esporta.applica_fattore_ai_punti(punti, 10.0)
    assert np.allclose(scalati, [[10.0, 0, 0], [0, 20.0, 0]])


def test_fattore_none_lascia_i_punti_come_sono():
    punti = np.array([[1.0, 2.0, 3.0]])
    assert np.allclose(esporta.applica_fattore_ai_punti(punti, None), punti)
