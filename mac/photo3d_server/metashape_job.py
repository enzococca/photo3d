"""Pipeline di fotogrammetria eseguita DENTRO Metashape Pro (Python 3.9).

Uso (dal server):  PHOTO3D_SESSION_DIR=<dir> PHOTO3D_PRESET=<preset> MetashapePro -r metashape_job.py
Uso manuale:       MetashapePro -r metashape_job.py --session-dir <dir> --preset medium
(`--session` senza "-dir" verrebbe consumato da Qt.)

Stampa `PROGRESS <stage> <pct>` su stdout; scrive metashape/result.json.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from typing import Any, Dict, List, Optional, Tuple

PRESETS: Dict[str, Dict[str, Any]] = {
    "preview": {"match_downscale": 4, "depth_downscale": 8, "face_count": "LowFaceCount", "texture_size": 2048},
    "medium": {"match_downscale": 2, "depth_downscale": 4, "face_count": "MediumFaceCount", "texture_size": 4096},
    "high": {"match_downscale": 1, "depth_downscale": 2, "face_count": "HighFaceCount", "texture_size": 8192},
}
MIN_ALIGNED_CAMERAS = 3
CONFIDENCE_MIN = 2
MIN_ALIGNED_FRACTION = 0.25


class Progress:
    """Callback per `progress=` di Metashape: stampa al massimo una riga per punto percentuale / intervallo."""

    def __init__(self, stage: str, out=None, min_interval: float = 1.0):
        self.stage = stage
        self.out = out or sys.stdout
        self.min_interval = min_interval
        self._last_pct = -1.0
        self._last_time = 0.0

    def __call__(self, pct: float) -> None:
        now = time.monotonic()
        is_end = pct >= 100.0
        if not is_end and pct - self._last_pct < 1.0:
            return
        if not is_end and now - self._last_time < self.min_interval and self._last_pct >= 0:
            return
        self._last_pct = pct
        self._last_time = now
        # newline iniziale: Metashape lascia la riga aperta con la sua barra di asterischi
        self.out.write("\nPROGRESS %s %.1f\n" % (self.stage, pct))
        self.out.flush()


def parse_args(argv: Optional[List[str]] = None, env: Optional[Dict[str, str]] = None) -> Tuple[str, str]:
    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(prog="metashape_job")
    parser.add_argument("--session-dir")
    parser.add_argument("--preset")
    args, _unknown = parser.parse_known_args(argv)
    session_dir = env.get("PHOTO3D_SESSION_DIR") or args.session_dir
    preset = env.get("PHOTO3D_PRESET") or args.preset or "medium"
    if not session_dir:
        parser.error("manca PHOTO3D_SESSION_DIR / --session-dir")
    return session_dir, preset


def find_photos(session_dir: str) -> List[str]:
    photos_dir = os.path.join(session_dir, "photos")
    files = []
    for name in os.listdir(photos_dir) if os.path.isdir(photos_dir) else []:
        if name.lower().endswith((".jpg", ".jpeg")):
            files.append(os.path.join(photos_dir, name))
    return sorted(files)


def run(session_dir: str, preset_name: str, ms, out=None) -> Dict[str, Any]:
    out = out or sys.stdout
    if preset_name not in PRESETS:
        raise ValueError("Preset sconosciuto: %s" % preset_name)
    cfg = PRESETS[preset_name]
    photos = find_photos(session_dir)
    if not photos:
        raise RuntimeError("Nessuna foto in %s/photos" % session_dir)

    ms_dir = os.path.join(session_dir, "metashape")
    os.makedirs(ms_dir, exist_ok=True)
    project_path = os.path.join(ms_dir, "project.psx")
    model_path = os.path.join(ms_dir, "model.obj")
    cloud_path = os.path.join(ms_dir, "pointcloud.ply")
    masks_dir = os.path.join(session_dir, "masks")
    has_masks = os.path.isdir(masks_dir) and any(f.lower().endswith(".png") for f in os.listdir(masks_dir))

    gpus = ms.app.enumGPUDevices()
    if gpus:
        ms.app.gpu_mask = (1 << len(gpus)) - 1

    def P(stage: str) -> Progress:
        return Progress(stage, out=out)

    doc = ms.Document()
    doc.save(path=project_path)
    chunk = doc.addChunk()

    chunk.addPhotos(photos, progress=P("addPhotos"))
    doc.save()

    if has_masks:
        out.write("INFO applico maschere da %s\n" % masks_dir)
        chunk.generateMasks(
            path=os.path.join(masks_dir, "{filename}.png"),
            masking_mode=ms.MaskingModeFile,
            mask_operation=ms.MaskOperationReplacement,
        )

    # Le maschere servono a ricostruire il solo oggetto, NON a cercare i punti comuni: su oggetti
    # scuri e lisci, filtrando anche il matching restano pochissime feature e l'allineamento
    # fallisce (misurato: 3 camere su 96 con filtro, 162 su 192 senza). Lo sfondo è fermo insieme
    # all'oggetto, quindi usarlo per allineare è corretto; viene poi escluso dalle depth maps.
    chunk.matchPhotos(
        downscale=cfg["match_downscale"],
        generic_preselection=True,
        reference_preselection=False,
        filter_mask=False,
        progress=P("matchPhotos"),
    )
    chunk.alignCameras(progress=P("alignCameras"))
    doc.save()

    total = len(chunk.cameras)
    aligned = sum(1 for c in chunk.cameras if c.transform is not None)
    out.write("INFO camere allineate %d/%d\n" % (aligned, total))
    needed = max(MIN_ALIGNED_CAMERAS, int(total * MIN_ALIGNED_FRACTION))
    if aligned < needed:
        raise RuntimeError(
            "Solo %d foto su %d allineate (ne servono almeno %d): scatti troppo distanti tra loro, "
            "poca sovrapposizione o soggetto senza dettagli riconoscibili." % (aligned, total, needed)
        )

    chunk.buildDepthMaps(
        downscale=cfg["depth_downscale"],
        filter_mode=ms.MildFiltering,
        progress=P("buildDepthMaps"),
    )
    doc.save()

    chunk.buildPointCloud(
        source_data=ms.DepthMapsData,
        point_colors=True,
        point_confidence=True,
        progress=P("buildPointCloud"),
    )
    doc.save()

    # Pulizia: via i punti visti da poche foto (lembi di sfondo ai bordi, rumore).
    pc = getattr(chunk, "point_cloud", None)
    if pc is not None:
        pc.setConfidenceFilter(0, CONFIDENCE_MIN - 1)
        pc.removePoints(list(range(128)))
        pc.resetFilters()
        pc.compactPoints()
        out.write("INFO nuvola ripulita: tolta confidenza < %d\n" % CONFIDENCE_MIN)
        doc.save()

    chunk.exportPointCloud(
        path=cloud_path,
        source_data=ms.PointCloudData,
        format=ms.PointCloudFormatPLY,
        save_point_color=True,
        save_point_confidence=True,
        progress=P("exportPointCloud"),
    )

    # Con le maschere l'oggetto è isolato: l'interpolazione chiuderebbe i fori veri (es. l'anello
    # del frammento) con membrane colorate come lo sfondo. Senza maschere resta il default.
    interpolation = ms.DisabledInterpolation if has_masks else ms.EnabledInterpolation
    chunk.buildModel(
        source_data=ms.PointCloudData,
        interpolation=interpolation,
        surface_type=ms.Arbitrary,
        face_count=getattr(ms, cfg["face_count"]),
        build_texture=False,
        progress=P("buildModel"),
    )
    doc.save()

    # Via i pezzi staccati (frammenti di scala metrica, isole di sfondo).
    if getattr(chunk, "model", None) is not None:
        total_faces = len(chunk.model.faces)
        min_component = max(1000, total_faces // 10)
        chunk.model.removeComponents(min_component)
        out.write("INFO componenti staccati rimossi (< %d facce)\n" % min_component)
        doc.save()

    chunk.buildUV(mapping_mode=ms.GenericMapping, page_count=1, texture_size=cfg["texture_size"], progress=P("buildUV"))
    chunk.buildTexture(
        blending_mode=ms.MosaicBlending,
        texture_size=cfg["texture_size"],
        ghosting_filter=True,
        progress=P("buildTexture"),
    )
    doc.save()

    chunk.exportModel(
        path=model_path,
        format=ms.ModelFormatOBJ,
        texture_format=ms.ImageFormatJPEG,
        save_texture=True,
        progress=P("exportModel"),
    )

    faces = len(chunk.model.faces) if getattr(chunk, "model", None) is not None else 0
    result = {
        "outputs": {
            "project": project_path,
            "model": model_path,
            "pointCloud": cloud_path,
            "directory": ms_dir,
        },
        "stats": {"camerasTotal": total, "camerasAligned": aligned, "faces": faces, "masked": has_masks},
    }
    with open(os.path.join(ms_dir, "result.json"), "w") as fh:
        json.dump(result, fh, indent=2)
    out.write("RESULT %s\n" % json.dumps(result))
    out.flush()
    return result


def main(argv: Optional[List[str]] = None, env: Optional[Dict[str, str]] = None) -> int:
    session_dir, preset = parse_args(sys.argv[1:] if argv is None else argv, env)
    import Metashape  # disponibile solo dentro MetashapePro

    print("INFO Metashape %s, sessione %s, preset %s" % (Metashape.app.version, session_dir, preset), flush=True)
    try:
        run(session_dir, preset, Metashape)
    except Exception:
        traceback.print_exc(file=sys.stdout)
        sys.stdout.flush()
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
