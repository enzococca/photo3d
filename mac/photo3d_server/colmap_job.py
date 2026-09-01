"""Elaborazione con COLMAP + OpenMVS + Open3D — il motore gratuito per gli oggetti.

Gira nell'interprete del motore (`engines/open/py/.venv`), non in quello del server, perché
Open3D non pubblica la wheel per Python 3.13. Parla lo stesso protocollo degli altri motori:
righe "PROGRESS <fase> <pct>" su stdout e metashape/result.json alla fine, così server e app
non distinguono i tre motori.

La percentuale è PER FASE, da 0 a 100 dentro ogni passo: è il nome della fase a dire a che punto
siamo, come fa Metashape.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

ESTENSIONI = (".jpg", ".jpeg", ".png", ".tif", ".tiff")
# la densificazione scrive mappe di profondità e nuvole intermedie: circa 40 MB per foto,
# misurato su sessioni da 12 MP, più 2 GB di margine per mesh e texture.
MB_PER_FOTO = 40
MARGINE_BYTE = 2 * 1024**3


def progress(fase: str, pct: float) -> None:
    print("PROGRESS %s %.1f" % (fase, pct), flush=True)


def info(msg: str) -> None:
    # i moduli della pipeline a volte passano righe gia' prefissate: niente "INFO INFO"
    print(msg if msg.startswith(("INFO ", "COMANDO ")) else "INFO " + msg, flush=True)


def comando(argv: list[str]) -> None:
    """Ogni comando esterno si stampa prima di eseguirlo: è ciò che rende il registro leggibile."""
    print("COMANDO " + " ".join(str(a) for a in argv), flush=True)


def trova_foto(session_dir: Path) -> list[Path]:
    foto = []
    for p in sorted((Path(session_dir) / "photos").iterdir()):
        if p.name.startswith("."):      # gli AppleDouble ._* degli exFAT
            continue
        if p.suffix.lower() in ESTENSIONI:
            foto.append(p)
    return foto


def usa_maschere(session_dir: Path) -> bool:
    """Come per ODM: le maschere valgono solo se l'utente ha isolato un oggetto col tocco."""
    try:
        sess = json.loads((Path(session_dir) / "session.json").read_text())
    except (OSError, ValueError):
        return False
    return bool(sess.get("useMasks")) and sess.get("objectPoint") is not None


def spazio_sufficiente(session_dir: Path, n_foto: int) -> tuple[bool, str]:
    """(basta, ragione se no). Fermarsi ora costa un secondo; scoprirlo a metà notte costa la notte."""
    servono = n_foto * MB_PER_FOTO * 1024**2 + MARGINE_BYTE
    libero = shutil.disk_usage(session_dir).free
    if libero >= servono:
        return True, ""
    return False, ("spazio insufficiente: servono circa %.1f GB, liberi %.1f GB"
                   % (servono / 1024**3, libero / 1024**3))


def scrivi_risultato(ms_dir: Path, outputs: dict, stats: dict, scala: dict | None) -> dict:
    result: dict = {"outputs": outputs, "stats": stats}
    if scala:
        result["scale"] = scala
    (Path(ms_dir) / "result.json").write_text(json.dumps(result, indent=2))
    print("RESULT " + json.dumps(result), flush=True)
    return result


def main() -> int:
    import numpy as np
    import open3d as o3d

    from .open_pipeline import dense, esporta, pulizia, scala as scala_mod, sfm

    session_dir = Path(os.environ["PHOTO3D_SESSION_DIR"])
    preset = os.environ.get("PHOTO3D_PRESET", "medium")
    openmvs = Path(os.environ["PHOTO3D_OPENMVS"])
    ms_dir = session_dir / "metashape"
    ms_dir.mkdir(exist_ok=True)
    lavoro = ms_dir / "open"
    lavoro.mkdir(exist_ok=True)
    cuda = os.environ.get("PHOTO3D_CUDA") == "1"

    foto = trova_foto(session_dir)
    basta, motivo = spazio_sufficiente(session_dir, len(foto))
    if not basta:
        raise RuntimeError(motivo)
    info("motore open, preset %s, %d foto, cuda %s" % (preset, len(foto), cuda))

    ricostruzione = sfm.ricostruisci(session_dir / "photos", lavoro, preset, info, progress)
    modello = lavoro / "modello"
    modello.mkdir(exist_ok=True)
    ricostruzione.write(str(modello))

    # OpenMVS vuole immagini pinhole non distorte: COLMAP le produce con undistort_images,
    # che scrive uno spazio a sé (images/ + sparse/) su cui InterfaceCOLMAP lavora coi suoi
    # default, senza bisogno di --image-folder.
    progress("buildDepthMaps", 0.0)
    spazio = lavoro / "denso"
    info("undistorco le immagini per OpenMVS (spazio %s)" % spazio.name)
    import pycolmap  # locale, come gli altri: il venv del server non ce l'ha
    pycolmap.undistort_images(output_path=str(spazio), input_path=str(modello),
                              image_path=str(session_dir / "photos"))

    denso = dense.densifica(openmvs, spazio, preset, cuda, info, progress)
    nuvola_ply = denso.with_suffix(".ply")
    nuvola = o3d.io.read_point_cloud(str(nuvola_ply))
    if len(nuvola.points) == 0:
        raise RuntimeError("nuvola densa vuota o non trovata: atteso %s" % nuvola_ply)
    punti = np.asarray(nuvola.points)
    progress("buildPointCloud", 30.0)

    # 1) la scala PRIMA della pulizia: la stecca sta sul tavolo, non sull'oggetto
    scala_info = None
    percorso_scala = session_dir / "scale.json"
    if percorso_scala.is_file():
        scala_info = scala_mod.calcola(json.loads(percorso_scala.read_text()),
                                       ricostruzione, punti, info)
    fattore = scala_info["factor"] if scala_info else None
    progress("buildPointCloud", 55.0)

    # 2) la pulizia, col seme preso dal tocco
    if usa_maschere(session_dir):
        sess = json.loads((session_dir / "session.json").read_text())
        tocco = sess["objectPoint"]
        nome = sess.get("objectPhoto") or foto[0].name
        stem = nome.rsplit(".", 1)[0]
        immagine = next((im for im in ricostruzione.images.values()
                         if im.name.rsplit(".", 1)[0] == stem), None)
        seme = None
        if immagine is not None:
            camera = ricostruzione.cameras[immagine.camera_id]
            px = [tocco["x"] * camera.width, tocco["y"] * camera.height]
            origine, direzione = scala_mod.raggio(camera, immagine, px)
            diagonale = float(np.linalg.norm(punti.max(axis=0) - punti.min(axis=0)))
            seme = scala_mod.punto_sul_raggio(punti, origine, direzione, diagonale * 0.01)
        if seme is None:
            info("il punto toccato non si ritrova nella nuvola: salto la pulizia")
        else:
            nuvola = pulizia.pulisci(
                nuvola, seme, fattore, info,
                maschere={"ricostruzione": ricostruzione, "cartella": session_dir / "masks"})
    progress("buildPointCloud", 100.0)

    uscite = esporta.nomi_uscita(ms_dir)
    esporta.applica_fattore(nuvola, fattore)
    o3d.io.write_point_cloud(str(uscite["pointCloud"]), nuvola)
    progress("exportPointCloud", 100.0)

    # nomi di uscita espliciti con -o, verificati dal vivo su OpenMVS 2.4.0 il 2026-09-01 —
    # ReconstructMesh altrimenti scrive scene_dense_mesh.ply, non un .mvs.
    mesh_ply = spazio / "mesh_grezza.ply"
    dense.esegui(openmvs / "ReconstructMesh", [denso, "-w", spazio, "-o", mesh_ply],
                 "buildModel", info, progress)
    if not mesh_ply.is_file():
        raise RuntimeError("ReconstructMesh non ha prodotto %s" % mesh_ply.name)
    if cuda and preset != "preview":
        raffinata = spazio / "mesh_raffinata.ply"
        dense.esegui(openmvs / "RefineMesh", [denso, "-m", mesh_ply, "-w", spazio, "-o", raffinata],
                     "buildModel", info, progress)
        if not raffinata.is_file():
            raise RuntimeError("RefineMesh non ha prodotto %s" % raffinata.name)
        mesh_ply = raffinata
    obj_prodotto = spazio / "modello_texture.obj"
    dense.esegui(openmvs / "TextureMesh",
                 [denso, "-m", mesh_ply, "-w", spazio, "-o", obj_prodotto,
                  "--export-type", "obj", *dense.opzioni_texture(preset)],
                 "buildTexture", info, progress)
    if not obj_prodotto.is_file():
        raise RuntimeError("TextureMesh non ha prodotto %s" % obj_prodotto.name)

    mesh = o3d.io.read_triangle_mesh(str(obj_prodotto), enable_post_processing=True)
    esporta.applica_fattore(mesh, fattore)
    o3d.io.write_triangle_mesh(str(uscite["model"]), mesh, write_triangle_uvs=True)
    progress("exportModel", 100.0)

    scrivi_risultato(
        ms_dir,
        outputs={"model": str(uscite["model"]), "pointCloud": str(uscite["pointCloud"]),
                 "directory": str(ms_dir)},
        stats={"camerasTotal": len(foto), "camerasAligned": ricostruzione.num_reg_images(),
               "faces": len(mesh.triangles), "masked": usa_maschere(session_dir)},
        scala=scala_info,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
