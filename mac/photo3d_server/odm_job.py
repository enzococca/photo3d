"""Elaborazione con OpenDroneMap via NodeODM (l'alternativa gratuita a Metashape).

Gira nel venv del server (`python -m photo3d_server.odm_job`) e parla con un NodeODM
(docker run -p 3000:3000 opendronemap/nodeodm). Protocollo dalla coda: righe
"PROGRESS <fase> <pct>" su stdout e result.json nella cartella metashape/ — identico
allo script Metashape, così server e app non distinguono i due motori.

Cosa passa a ODM: foto (mai i dotfile AppleDouble), maschere SAM2 come <stem>_mask.png
(convenzione OpenSfM: nero = ignora) e, se presente, gcp_list.txt per la topografia.
La scala col tocco/target è solo Metashape: con ODM si usa il GPS delle foto o i GCP.
"""
from __future__ import annotations

import io
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import Path

POLL_SECONDS = 5.0
STATUS = {10: "in coda", 20: "in lavorazione", 30: "fallito", 40: "completato", 50: "annullato"}

# opzioni ODM per preset: qualita' delle feature/nuvola e dimensione mesh
PRESET_OPTIONS = {
    "preview": [("feature-quality", "medium"), ("pc-quality", "medium"), ("mesh-size", 100000)],
    "medium": [("feature-quality", "high"), ("pc-quality", "high"), ("mesh-size", 200000)],
    "high": [("feature-quality", "ultra"), ("pc-quality", "high"), ("mesh-size", 300000)],
}
COMMON_OPTIONS = [("texturing-single-material", True), ("skip-report", True)]
# Per un rilievo dall'alto servono anche il modello del terreno e l'ortofoto; su un oggetto
# fotografato da vicino non vogliono dire niente, e ODM ci perderebbe tempo (o si fermerebbe).
OPZIONI_RASTER = [("dsm", True), ("dtm", True), ("dem-resolution", 5), ("orthophoto-resolution", 2)]


def _http(method: str, url: str, data: bytes | None = None, headers: dict | None = None,
          timeout: float = 600.0) -> bytes:
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as e:
        detail = e.read()[:300].decode("utf-8", "replace")
        raise RuntimeError("NodeODM %s %s: HTTP %d %s" % (method, url, e.code, detail)) from e
    except urllib.error.URLError as e:
        raise RuntimeError(
            "NodeODM non raggiungibile su %s (%s). Avvia il nodo: "
            "docker run -d -p 3000:3000 opendronemap/nodeodm" % (url, e.reason)
        ) from e


def _multipart(fields: dict[str, str], file_path: Path | None = None,
               file_name: str | None = None) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    out = io.BytesIO()
    for k, v in fields.items():
        out.write(b"--" + boundary.encode() + b"\r\n")
        out.write(b'Content-Disposition: form-data; name="' + k.encode() + b'"\r\n\r\n')
        out.write(str(v).encode() + b"\r\n")
    if file_path is not None:
        fn = file_name or file_path.name
        out.write(b"--" + boundary.encode() + b"\r\n")
        out.write(b'Content-Disposition: form-data; name="images"; filename="' + fn.encode() + b'"\r\n')
        out.write(b"Content-Type: application/octet-stream\r\n\r\n")
        out.write(file_path.read_bytes())
        out.write(b"\r\n")
    out.write(b"--" + boundary.encode() + b"--\r\n")
    return out.getvalue(), "multipart/form-data; boundary=" + boundary


def _post(node: str, path: str, fields: dict[str, str] | None = None,
          file_path: Path | None = None, file_name: str | None = None) -> dict:
    body, ctype = _multipart(fields or {}, file_path, file_name)
    raw = _http("POST", node + path, body, {"Content-Type": ctype})
    try:
        data = json.loads(raw)
    except ValueError:
        data = {}
    if isinstance(data, dict) and data.get("error"):
        raise RuntimeError("NodeODM: %s" % data["error"])
    return data if isinstance(data, dict) else {}


def progress(stage: str, pct: float) -> None:
    print("\nPROGRESS %s %.1f" % (stage, pct), flush=True)


def info(msg: str) -> None:
    print("INFO " + msg, flush=True)


def find_photos(session_dir: str) -> list[Path]:
    photos = Path(session_dir) / "photos"
    out = []
    for p in sorted(photos.iterdir()):
        if p.name.startswith("."):
            continue
        if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".tif", ".tiff"):
            out.append(p)
    return out


def upload_all(node: str, task_uuid: str, session_dir: str) -> tuple[int, int, bool]:
    photos = find_photos(session_dir)
    if not photos:
        raise RuntimeError("nessuna foto in " + session_dir)
    masks_dir = Path(session_dir) / "masks"
    # le maschere passano a ODM solo se l'utente ha ISOLATO un oggetto col tocco:
    # su un rilievo (drone) maschere nate per sbaglio bucherebbero la superficie
    want_masks = True
    try:
        sess = json.load(open(os.path.join(session_dir, "session.json")))
        want_masks = bool(sess.get("useMasks")) and sess.get("objectPoint") is not None
    except (OSError, ValueError):
        pass
    n_masks = 0
    for i, photo in enumerate(photos):
        _post(node, "/task/new/upload/" + task_uuid, file_path=photo)
        mask = masks_dir / (photo.stem + ".png")
        if want_masks and mask.is_file():
            _post(node, "/task/new/upload/" + task_uuid, file_path=mask,
                  file_name=photo.stem + "_mask.png")
            n_masks += 1
        progress("upload", (i + 1) * 100.0 / len(photos))
    gcp = Path(session_dir) / "gcp_list.txt"
    has_gcp = gcp.is_file()
    if has_gcp:
        _post(node, "/task/new/upload/" + task_uuid, file_path=gcp, file_name="gcp_list.txt")
        info("GCP: gcp_list.txt inviato a ODM")
    return len(photos), n_masks, has_gcp


def wait_done(node: str, task_uuid: str) -> None:
    last = -1.0
    while True:
        raw = _http("GET", node + "/task/" + task_uuid + "/info")
        data = json.loads(raw)
        code = (data.get("status") or {}).get("code")
        pct = float(data.get("progress") or 0.0)
        if pct != last:
            progress("odm", pct)
            last = pct
        if code == 40:
            return
        if code in (30, 50):
            raise RuntimeError("ODM %s: %s" % (STATUS.get(code, code),
                                               (data.get("status") or {}).get("errorMessage", "")))
        time.sleep(POLL_SECONDS)


def foto_georiferite(cartella: Path, quante: int = 5) -> bool:
    """Le foto portano le coordinate GPS? Si guardano le prime, che basta e avanza.

    Serve a decidere se chiedere a ODM anche DEM e ortofoto: su un oggetto ripreso da vicino non
    vogliono dire niente e allungherebbero il lavoro per un file inutile.
    """
    try:
        from PIL import Image, ExifTags
    except ImportError:
        return False
    gps = next((k for k, v in ExifTags.TAGS.items() if v == "GPSInfo"), 34853)
    for foto in sorted(cartella.glob("*.[jJ][pP]*[gG]"))[:quante]:
        try:
            with Image.open(foto) as img:
                exif = img.getexif()
                dati = exif.get(gps) if exif else None
                if dati:
                    return True
        except Exception:  # noqa: BLE001 - una foto illeggibile non decide per tutte
            continue
    return False


def _texture_to_jpg(out_dir: Path, mtl_path: Path) -> None:
    """Il visore dell'app carica model.jpg: se la texture e' una sola, la converto e
    riscrivo l'.mtl; con piu' texture lascio tutto com'e'."""
    lines = mtl_path.read_text().splitlines()
    maps = [ln.split(None, 1)[1].strip() for ln in lines if ln.strip().lower().startswith("map_kd")]
    if len(set(maps)) != 1:
        info("texture multiple (%d): lascio i nomi ODM" % len(set(maps)))
        return
    src = out_dir / maps[0]
    if not src.is_file():
        return
    from PIL import Image

    Image.open(src).convert("RGB").save(out_dir / "model.jpg", quality=92)
    mtl_path.write_text("\n".join(
        ("map_Kd model.jpg" if ln.strip().lower().startswith("map_kd") else ln) for ln in lines) + "\n")


def extract_outputs(zip_path: Path, out_dir: Path) -> dict:
    names_obj = ("odm_texturing/odm_textured_model_geo.obj", "odm_texturing/odm_textured_model.obj")
    with zipfile.ZipFile(zip_path) as z:
        names = set(z.namelist())
        obj_name = next((n for n in names_obj if n in names), None)
        if obj_name is None:
            raise RuntimeError("l'archivio ODM non contiene il modello testurizzato")
        base = obj_name.rsplit("/", 1)[0] + "/"
        for n in sorted(names):
            if n.startswith(base) and not n.endswith("/"):
                target = out_dir / Path(n).name
                with z.open(n) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
        ply = next((n for n in ("odm_filterpoints/point_cloud.ply",
                                "odm_georeferencing/odm_georeferenced_model.laz") if n in names), None)
        if ply:
            with z.open(ply) as src, open(out_dir / ("pointcloud" + Path(ply).suffix), "wb") as dst:
                shutil.copyfileobj(src, dst)
        # il modello del terreno e l'ortofoto, se ODM li ha fatti: coi nomi che usa il resto del
        # programma, gli stessi che scrive Metashape, così l'app non deve sapere chi ha elaborato
        raster = {"dem": ("odm_dem/dsm.tif", "odm_dem/dtm.tif"),
                  "orthophoto": ("odm_orthophoto/odm_orthophoto.tif",)}
        for nome, candidati in raster.items():
            dentro = next((c for c in candidati if c in names), None)
            if dentro:
                with z.open(dentro) as src, open(out_dir / (nome + ".tif"), "wb") as dst:
                    shutil.copyfileobj(src, dst)
    obj = out_dir / Path(obj_name).name
    model = out_dir / "model.obj"
    obj.rename(model)
    mtl = out_dir / (Path(obj_name).stem + ".mtl")
    if mtl.is_file():
        new_mtl = out_dir / "model.mtl"
        mtl.rename(new_mtl)
        text = model.read_text()
        model.write_text(text.replace("mtllib " + mtl.name, "mtllib model.mtl"))
        _texture_to_jpg(out_dir, new_mtl)
    faces = 0
    with open(model) as fh:
        for line in fh:
            if line.startswith("f "):
                faces += 1
    outputs = {"model": str(model), "directory": str(out_dir)}
    pc = next(iter(out_dir.glob("pointcloud.*")), None)
    if pc:
        outputs["pointCloud"] = str(pc)
    for nome in ("dem", "orthophoto"):
        f = out_dir / (nome + ".tif")
        if f.is_file():
            outputs[nome] = str(f)
    return {"outputs": outputs, "faces": faces}


def run(session_dir: str, preset: str, node: str) -> None:
    out_dir = Path(session_dir) / "metashape"   # nome storico: l'app e il server leggono qui
    out_dir.mkdir(exist_ok=True)
    if (Path(session_dir) / "scale.json").is_file():
        info("scala col tocco/target: solo Metashape. Con ODM usa il GPS delle foto o i GCP.")
    raster = foto_georiferite(Path(session_dir) / "photos")
    scelte = PRESET_OPTIONS[preset] + COMMON_OPTIONS + (OPZIONI_RASTER if raster else [])
    info("DEM e ortofoto: %s" % ("sì, le foto hanno le coordinate" if raster
                                 else "no, le foto non hanno coordinate (rilievo ravvicinato)"))
    opts = [{"name": n, "value": v} for n, v in scelte]
    init = _post(node, "/task/new/init", fields={
        "name": Path(session_dir).name,
        "options": json.dumps(opts),
    })
    task_uuid = init.get("uuid")
    if not task_uuid:
        raise RuntimeError("NodeODM non ha restituito lo uuid del task: %s" % init)
    info("task ODM %s (preset %s)" % (task_uuid, preset))
    n_photos, n_masks, has_gcp = upload_all(node, task_uuid, session_dir)
    info("caricate %d foto, %d maschere%s" % (n_photos, n_masks, ", GCP" if has_gcp else ""))
    _post(node, "/task/new/commit/" + task_uuid)
    wait_done(node, task_uuid)
    progress("download", 0.0)
    zip_path = out_dir / "odm_all.zip"
    data = _http("GET", node + "/task/" + task_uuid + "/download/all.zip", timeout=3600.0)
    zip_path.write_bytes(data)
    progress("download", 100.0)
    res = extract_outputs(zip_path, out_dir)
    zip_path.unlink(missing_ok=True)
    result = {
        "outputs": res["outputs"],
        "stats": {
            "camerasTotal": n_photos,
            "camerasAligned": n_photos,
            "faces": res["faces"],
            "masked": n_masks > 0,
            "engine": "odm",
            "gcp": has_gcp,
        },
    }
    (out_dir / "result.json").write_text(json.dumps(result, indent=2))
    info("modello ODM pronto: %d facce" % res["faces"])


def main() -> int:
    session_dir = os.environ.get("PHOTO3D_SESSION_DIR")
    preset = os.environ.get("PHOTO3D_PRESET", "medium")
    node = os.environ.get("PHOTO3D_ODM_NODE", "http://127.0.0.1:3000").rstrip("/")
    if not session_dir:
        print("PHOTO3D_SESSION_DIR mancante", file=sys.stderr)
        return 2
    try:
        run(session_dir, preset, node)
    except Exception as exc:  # noqa: BLE001 - il messaggio finisce nell'errore di sessione
        print("ERRORE: %s" % exc, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
