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

    chunk.matchPhotos(
        downscale=cfg["match_downscale"],
        generic_preselection=True,
        reference_preselection=False,
        filter_mask=has_masks,
        mask_tiepoints=True,
        progress=P("matchPhotos"),
    )
    chunk.alignCameras(progress=P("alignCameras"))
    doc.save()

    total = len(chunk.cameras)
    aligned = sum(1 for c in chunk.cameras if c.transform is not None)
    out.write("INFO camere allineate %d/%d\n" % (aligned, total))
    if aligned < MIN_ALIGNED_CAMERAS:
        raise RuntimeError(
            "Solo %d foto su %d allineate: servono più scatti con maggiore sovrapposizione" % (aligned, total)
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
    chunk.exportPointCloud(
        path=cloud_path,
        source_data=ms.PointCloudData,
        format=ms.PointCloudFormatPLY,
        save_point_color=True,
        save_point_confidence=True,
        progress=P("exportPointCloud"),
    )

    chunk.buildModel(
        source_data=ms.DepthMapsData,
        surface_type=ms.Arbitrary,
        face_count=getattr(ms, cfg["face_count"]),
        build_texture=False,
        progress=P("buildModel"),
    )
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
