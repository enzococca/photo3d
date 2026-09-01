"""Pose e nuvola sparsa con pycolmap.

REGOLA: le maschere NON entrano qui. COLMAP le applicherebbe all'estrazione delle feature, quindi
anche al matching, e il contesto attorno all'oggetto è proprio ciò che tiene insieme le pose.
Entrano dopo il denso, come filtro (vedi pulizia.py).

`import pycolmap` sta dentro le funzioni: così i test delle parti pure girano nel venv del server,
dove pycolmap non c'è e non deve esserci.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable

SOGLIA_ESAUSTIVO = 300
LATI = {"preview": 1600, "medium": 2400, "high": 3200}


def lato_massimo(preset: str) -> int:
    return LATI.get(preset, LATI["medium"])


def modo_abbinamento(n_foto: int) -> str:
    return "esaustivo" if n_foto <= SOGLIA_ESAUSTIVO else "sequenziale"


def ricostruisci(foto_dir: Path, lavoro: Path, preset: str,
                 log: Callable[[str], None], avanza: Callable[[str, float], None]):
    """Ritorna la Reconstruction più grande. Solleva se non ne esce nessuna."""
    import pycolmap

    lavoro.mkdir(parents=True, exist_ok=True)
    db = lavoro / "database.db"
    foto = [p.name for p in sorted(foto_dir.iterdir())
            if not p.name.startswith(".") and p.suffix.lower() in
            (".jpg", ".jpeg", ".png", ".tif", ".tiff")]
    if not foto:
        raise RuntimeError("nessuna foto in %s" % foto_dir)
    avanza("addPhotos", 100.0)

    # nomi verificati contro il motore installato (pycolmap 4.1.1) il 2026-09-01:
    # extract_features vuole image_names ed extraction_options, non image_list/sift_options.
    opzioni = pycolmap.FeatureExtractionOptions()
    opzioni.max_image_size = lato_massimo(preset)
    # camera unica: lo zoom dell'app è bloccato a 1x, quindi un solo set di intrinseci per tutte.
    log("INFO %d foto, camera unica, lato massimo %d px" % (len(foto), lato_massimo(preset)))
    pycolmap.extract_features(database_path=db, image_path=foto_dir, image_names=foto,
                              camera_mode=pycolmap.CameraMode.SINGLE, extraction_options=opzioni)
    avanza("matchPhotos", 50.0)

    if modo_abbinamento(len(foto)) == "esaustivo":
        pycolmap.match_exhaustive(db)
    else:
        log("INFO oltre %d foto: abbinamento sequenziale con anelli, non esaustivo"
            % SOGLIA_ESAUSTIVO)
        pycolmap.match_sequential(db)
    avanza("matchPhotos", 100.0)

    uscita = lavoro / "sparse"
    uscita.mkdir(exist_ok=True)
    mappe = pycolmap.incremental_mapping(database_path=db, image_path=foto_dir, output_path=uscita)
    if not mappe:
        raise RuntimeError("COLMAP non è riuscito ad allineare nessuna foto")
    migliore = max(mappe.values(), key=lambda r: r.num_reg_images())
    if len(mappe) > 1:
        log("INFO ricostruzione spezzata in %d modelli: tengo il più grande (%d camere su %d)"
            % (len(mappe), migliore.num_reg_images(), len(foto)))
    if migliore.num_reg_images() < 0.6 * len(foto):
        log("INFO ATTENZIONE: allineate solo %d camere su %d"
            % (migliore.num_reg_images(), len(foto)))
    avanza("alignCameras", 100.0)
    return migliore
