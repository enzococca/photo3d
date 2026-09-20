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
import re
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


def load_merge(session_dir):
    path = os.path.join(session_dir, "merge.json")
    if not os.path.isfile(path):
        return None
    try:
        return json.load(open(path))
    except ValueError:
        return None


def check_groups_aligned(chunk, groups, out):
    """Ogni posizione deve agganciarsi: se un gruppo resta a terra, meglio fermarsi con
    un messaggio utile che consegnare due metà sovrapposte a caso."""
    for prefix in sorted(groups):
        cams = [c for c in chunk.cameras if c.label.startswith(prefix + "_")]
        aligned = sum(1 for c in cams if c.transform is not None)
        out.write("INFO gruppo %s: %d/%d camere allineate\n" % (prefix, aligned, len(cams)))
        # la soglia non può superare la dimensione del gruppo (gruppi piccoli nei test o nei raccordi)
        needed = min(len(cams), max(MIN_ALIGNED_CAMERAS, int(len(cams) * MIN_ALIGNED_FRACTION)))
        if aligned < needed:
            raise RuntimeError(
                "Fusione: il gruppo %s ha solo %d camere su %d allineate. "
                "Le due posizioni non si agganciano (superficie troppo uniforme?): "
                "riprova con più foto di raccordo o col metodo 'Allinea i chunk'." % (prefix, aligned, len(cams))
            )


MIN_BRIDGE_TRACKS = 100


def check_groups_bridged(chunk, groups, out):
    """Camere tutte allineate non bastano: senza track visti da ENTRAMBI i gruppi le due
    posizioni possono galleggiare ognuna nel suo pezzo. Conteggio come in vaso_pipeline2."""
    tie_points = getattr(chunk, "tie_points", None)
    projections = getattr(tie_points, "projections", None)
    if projections is None:
        out.write("INFO track ponte: tie point non disponibili, verifica saltata\n")
        return
    seen = {}
    for cam in chunk.cameras:
        if cam.transform is None:
            continue
        prefix = cam.label.split("_", 1)[0]
        try:
            proj = projections[cam]
        except (KeyError, TypeError):
            continue
        for pr in proj:
            seen.setdefault(pr.track_id, set()).add(prefix)
    bridged = sum(1 for gs in seen.values() if len(gs) >= 2)
    out.write("INFO track ponte fra i gruppi: %d\n" % bridged)
    if bridged < MIN_BRIDGE_TRACKS:
        raise RuntimeError(
            "Fusione: solo %d punti in comune fra le posizioni (ne servono almeno %d). "
            "Le due meta' non si agganciano davvero: servono foto di raccordo che "
            "inquadrino le stesse zone dell'oggetto in entrambe le posizioni." % (bridged, MIN_BRIDGE_TRACKS)
        )


MIN_OBJECT_POINTS = 300      # tie point sull'oggetto per posizione (unisci_lati)
MAX_CENTROID_OFFSET = 0.5    # scarto baricentri / taglia oggetto oltre cui l'aggancio e' falso


def _tie_xyz(chunk):
    """Coordinate dei tie point validi, o None se l'API non li espone (fake nei test)."""
    tp = getattr(chunk, "tie_points", None) or getattr(chunk, "point_cloud", None)
    pts = getattr(tp, "points", None)
    if pts is None:
        return None
    out = []
    for pt in pts:
        try:
            if pt.valid:
                out.append((pt.coord.x, pt.coord.y, pt.coord.z))
        except AttributeError:
            return None
    return out


def _world_pts(ms, chunk, pts):
    T = getattr(getattr(chunk, "transform", None), "matrix", None)
    if T is None:
        return pts
    out = []
    for a, b, c in pts:
        q = T * ms.Vector([a, b, c, 1])
        out.append((q.x, q.y, q.z))
    return out


def object_only_points(chunk, ms, masks_dir, P, out):
    """Ricetta unisci_lati (Lagoi): camere FERME, tie point rifatti dentro le maschere.
    Triangolare pochi punti con pose note e' facile; risolvere le pose da pochi punti no."""
    chunk.generateMasks(
        path=os.path.join(masks_dir, "{filename}.png"),
        masking_mode=ms.MaskingModeFile,
        mask_operation=ms.MaskOperationReplacement,
    )
    chunk.matchPhotos(
        downscale=1,
        generic_preselection=True,
        reference_preselection=False,
        filter_mask=True,
        mask_tiepoints=True,
        keypoint_limit=80000,
        tiepoint_limit=0,
        reset_matches=True,
        progress=P("matchPhotos"),
    )
    done = False
    for name in ("triangulateTiePoints", "triangulatePoints"):
        f = getattr(chunk, name, None)
        if f is None:
            continue
        try:
            f()
            done = True
            break
        except Exception as e:
            out.write("INFO %s fallito: %s\n" % (name, e))
    if not done:
        chunk.alignCameras(reset_alignment=False, progress=P("alignCameras"))
    return _tie_xyz(chunk)


def build_chunks_merge(doc, ms, photos, masks_dir, cfg, P, out, merge):
    """Ibrido di unisci_lati (Lagoi): LE POSE DAL CONTESTO, I PUNTI DALL'OGGETTO.

    Dentro ogni posizione lo sfondo e' rigido, quindi il matching NON mascherato allinea
    tutte le camere; poi, a camere ferme, si rifanno i tie point dentro le maschere cosi'
    alignChunks point-based vede solo l'oggetto e non puo' agganciare il tavolo. Il chunk
    unico mascherato ('masked') resta per oggetti ben testurizzati: su superfici scure e
    uniformi da solo crolla (misurato: 0/170 sul Dragon Jar, 12%%-7%% nei tentativi Lagoi).
    """
    groups = sorted(merge["groups"])
    has_masks = os.path.isdir(masks_dir)
    chunks, group_pts = [], {}
    for prefix in groups:
        group_photos = [p_ for p_ in photos if os.path.basename(p_).startswith(prefix + "_")]
        chunk = doc.addChunk()
        try:
            chunk.label = "gruppo %s" % prefix
        except Exception:
            pass
        chunk.addPhotos(group_photos, progress=P("addPhotos"))
        chunk.matchPhotos(
            downscale=cfg["match_downscale"],
            generic_preselection=True,
            reference_preselection=False,
            filter_mask=False,
            progress=P("matchPhotos"),
        )
        chunk.alignCameras(progress=P("alignCameras"))
        aligned = sum(1 for c in chunk.cameras if c.transform is not None)
        out.write("INFO gruppo %s: %d/%d camere allineate (contesto)\n" % (prefix, aligned, len(chunk.cameras)))
        needed = min(len(chunk.cameras), max(MIN_ALIGNED_CAMERAS, int(len(chunk.cameras) * MIN_ALIGNED_FRACTION)))
        if aligned < needed:
            raise RuntimeError(
                "Fusione: la posizione %s allinea solo %d foto su %d gia' da sola: "
                "il problema non e' l'unione, ricontrolla gli scatti di quella sessione." % (prefix, aligned, len(chunk.cameras))
            )
        if has_masks:
            pts = object_only_points(chunk, ms, masks_dir, P, out)
            if pts is not None:
                out.write("INFO gruppo %s: %d tie point sul solo oggetto\n" % (prefix, len(pts)))
                if len(pts) < MIN_OBJECT_POINTS:
                    raise RuntimeError(
                        "Fusione: solo %d punti sull'oggetto nella posizione %s (minimo %d). "
                        "L'oggetto e' troppo uniforme per agganciare le due posizioni: aggiungi "
                        "riferimenti (etichette, gessetti) o piu' foto ravvicinate." % (len(pts), prefix, MIN_OBJECT_POINTS)
                    )
                group_pts[prefix] = pts
        chunks.append(chunk)
    doc.save()

    out.write("INFO alignChunks fra %d gruppi (point-based sui punti oggetto)\n" % len(groups))
    keys = [getattr(c, "key", None) for c in chunks]
    attempts = []
    if has_masks:
        if all(k is not None for k in keys):
            attempts.append(dict(chunks=keys, reference=keys[0], method=0, downscale=1,
                                 generic_preselection=True, filter_mask=True, keypoint_limit=80000))
            attempts.append(dict(chunks=keys, reference=keys[0], method=0, downscale=2,
                                 generic_preselection=True, filter_mask=True, keypoint_limit=80000))
        attempts.append(dict(chunks=chunks, reference=chunks[0], method=0, filter_mask=True))
    attempts.append(dict())
    ok = False
    for i, kw in enumerate(attempts, 1):
        try:
            doc.alignChunks(**kw)
        except Exception as e:
            out.write("INFO alignChunks tentativo %d fallito: %s\n" % (i, e))
            continue
        # "na": i fake dei test non espongono transform; nel dubbio ci si fida di alignChunks
        if all(getattr(c, "transform", "na") is not None for c in chunks[1:]):
            ok = True
            out.write("INFO alignChunks riuscito al tentativo %d\n" % i)
            break
        out.write("INFO alignChunks tentativo %d: un gruppo resta senza trasformazione\n" % i)
    if not ok:
        raise RuntimeError(
            "Fusione: alignChunks non aggancia le posizioni. Servono piu' punti in comune "
            "sull'oggetto: foto di raccordo che inquadrino le stesse zone in entrambe le posizioni."
        )

    # guardia unisci_lati: i baricenti dell'oggetto devono sovrapporsi, altrimenti si e'
    # agganciato qualcos'altro (il tavolo, la stanza).
    if len(group_pts) == len(groups) and len(groups) >= 2:
        try:
            worlds = [_world_pts(ms, c, group_pts[g]) for g, c in zip(groups, chunks)]
            baris = [tuple(sum(pt[k] for pt in w) / len(w) for k in range(3)) for w in worlds]
            size = max(max(pt[k] for pt in worlds[0]) - min(pt[k] for pt in worlds[0]) for k in range(3))
            worst = 0.0
            for b in baris[1:]:
                d = sum((b[k] - baris[0][k]) ** 2 for k in range(3)) ** 0.5
                worst = max(worst, d / max(size, 1e-9))
            out.write("INFO scarto baricentri oggetto: %.2f della taglia (max %.1f)\n" % (worst, MAX_CENTROID_OFFSET))
            if worst > MAX_CENTROID_OFFSET:
                raise RuntimeError(
                    "Fusione: le due posizioni non si sovrappongono dopo l'aggancio "
                    "(scarto %.2f della taglia dell'oggetto): allineamento rifiutato." % worst
                )
        except RuntimeError:
            raise
        except Exception as e:
            out.write("INFO guardia baricentri saltata: %s\n" % e)

    try:
        if all(k is not None for k in keys):
            doc.mergeChunks(chunks=keys)
        else:
            doc.mergeChunks()
    except Exception:
        doc.mergeChunks()
    doc.save()
    doc_chunks = getattr(doc, "chunks", None)
    merged = doc_chunks[-1] if doc_chunks else doc.chunk
    return merged


MIN_TARGETS_FOR_GCP = 3        # con meno di tre punti misurati un modello non si orienta


def _switch_crs(chunk, ms, crs_label):
    """Porta il progetto nel sistema dei punti misurati (EPSG) SENZA rovinare il GPS delle foto.

    Le foto di un drone — e di un telefono — portano latitudine e longitudine in gradi. Cambiando
    solo `chunk.crs` quei numeri verrebbero letti come metri nel sistema nuovo: 36,9 e 35,8
    diventerebbero un punto a quattromila chilometri dai GCP, e con centinaia di foto contro pochi
    marker la trasformazione andrebbe dietro alle foto. Si dice prima a Metashape che le camere
    restano nel sistema di prima (`camera_crs`), poi si cambia quello del progetto.
    Torna True se il sistema è stato cambiato."""
    if not str(crs_label or "").upper().startswith("EPSG:"):
        return False
    nuovo = ms.CoordinateSystem("EPSG::" + str(crs_label).split(":")[-1])
    vecchio = getattr(chunk, "crs", None)
    if is_georeferenced(chunk) and vecchio is not None and hasattr(chunk, "camera_crs") \
            and getattr(chunk, "camera_crs", None) is None:
        chunk.camera_crs = vecchio
    chunk.crs = nuovo
    if hasattr(chunk, "marker_crs"):
        chunk.marker_crs = nuovo
    return True


def _set_gps_aside(chunk):
    """Con almeno tre punti misurati il GPS delle foto non deve più tirare da nessuna parte: quello
    di un drone senza RTK sbaglia di metri (e la quota di decine), quello di un telefono al chiuso
    di più. Torna quante camere sono state messe da parte."""
    quante = 0
    for cam in getattr(chunk, "cameras", []):
        riferimento = getattr(cam, "reference", None)
        if riferimento is not None and getattr(riferimento, "enabled", False):
            riferimento.enabled = False
            quante += 1
    return quante


def apply_gcp(chunk, doc, ms, session_dir, out):
    """Georeferenzia col gcp_list.txt (stesso file di ODM): marker con proiezioni in pixel
    RAW + coordinate reali + updateTransform. Mai bloccante: al peggio un INFO nel log."""
    path = os.path.join(session_dir, "gcp_list.txt")
    if not os.path.isfile(path):
        return None
    try:
        lines = [ln.strip() for ln in open(path) if ln.strip()]
        if len(lines) < 2:
            return None
        crs_label = lines[0].strip()
        markers = {}
        for ln in lines[1:]:
            parts = ln.split()
            if len(parts) < 6:
                continue
            e, n, alt, px, py = (float(x) for x in parts[:5])
            photo = parts[5].rsplit(".", 1)[0]
            camera = next((c for c in chunk.cameras if c.label == photo), None)
            if camera is None:
                out.write("INFO GCP: foto %s non trovata nel chunk\n" % photo)
                continue
            key = (round(e, 4), round(n, 4), round(alt, 4))
            if key not in markers:
                marker = chunk.addMarker()
                marker.label = "GCP %d" % (len(markers) + 1)
                marker.reference.location = ms.Vector([e, n, alt])
                marker.reference.enabled = True
                markers[key] = marker
            markers[key].projections[camera] = ms.Marker.Projection(ms.Vector([px, py]), True)
        if not markers:
            out.write("INFO GCP: nessun marker utilizzabile\n")
            return None
        _switch_crs(chunk, ms, crs_label)
        # con meno di tre marker i GCP da soli non bastano a orientare il modello: il GPS resta
        da_parte = _set_gps_aside(chunk) if len(markers) >= MIN_TARGETS_FOR_GCP else 0
        chunk.updateTransform()
        doc.save()
        out.write("INFO GCP: %d marker, sistema %s, trasformazione aggiornata%s\n" % (
            len(markers), crs_label, (" (GPS di %d foto messo da parte)" % da_parte) if da_parte else ""))
        info = {"markers": len(markers), "crs": crs_label}
        if da_parte:
            info["gpsSetAside"] = da_parte          # solo se è successo: la risposta di sempre resta quella
        return info
    except Exception as exc:  # noqa: BLE001 - la georeferenziazione non deve uccidere il job
        out.write("INFO GCP non applicati: %s\n" % exc)
        return None


def apply_targets(chunk, doc, ms, session_dir, out):
    """I GCP che si fanno da soli: Metashape riconosce i target codificati nelle foto (circolari a
    12 bit, quelli che stampa lui) e qui si abbinano, per numero, alle coordinate misurate sul campo
    (target_list.json). Si fa DOPO l'allineamento e PRIMA della nuvola densa, perché con i GCP
    l'allineamento si può ottimizzare: è quello che toglie la «cupola» ai rilievi a picco.

    Mai bloccante: senza file non fa niente, e se qualcosa va storto resta un INFO nel log e
    l'elaborazione continua con le coordinate del GPS delle foto.
    """
    path = os.path.join(session_dir, "target_list.json")
    if not os.path.isfile(path):
        return None
    try:
        with open(path) as fh:
            dati = json.load(fh)
        misurati = {int(t["codice"]): t for t in dati.get("targets", [])}
        if not misurati:
            return None
        chunk.detectMarkers(target_type=ms.CircularTarget12bit, tolerance=50)
        visti, abbinati = [], []
        for marker in chunk.markers:
            numeri = re.findall(r"\d+", marker.label or "")
            if not numeri:
                continue
            codice = int(numeri[-1])
            visti.append(codice)
            t = misurati.get(codice)
            if t is None:
                marker.reference.enabled = False
                continue
            marker.label = "%s (target %d)" % (t.get("nome") or codice, codice)
            marker.reference.location = ms.Vector([float(t["est"]), float(t["nord"]), float(t["quota"])])
            marker.reference.enabled = True
            abbinati.append((codice, marker))
        info = {"crs": dati.get("crs"), "measured": len(misurati), "detected": len(visti),
                "matched": sorted(c for c, _ in abbinati),
                "missing": sorted(c for c in misurati if c not in visti)}
        out.write("INFO target: %d misurati, %d riconosciuti nelle foto, %d abbinati%s\n" % (
            len(misurati), len(visti), len(abbinati),
            (" (mancano: %s)" % ", ".join(str(c) for c in info["missing"])) if info["missing"] else ""))
        if len(abbinati) < MIN_TARGETS_FOR_GCP:
            for _, marker in abbinati:
                marker.reference.enabled = False
            out.write("INFO target: ne servono almeno %d per georeferenziare; restano le coordinate del GPS\n"
                      % MIN_TARGETS_FOR_GCP)
            info["used"] = False
            doc.save()
            return info
        _switch_crs(chunk, ms, dati.get("crs"))
        _set_gps_aside(chunk)
        chunk.updateTransform()
        if len(abbinati) >= 4 and hasattr(chunk, "optimizeCameras"):
            chunk.optimizeCameras()
            chunk.updateTransform()
            info["optimized"] = True
        errori = {}
        for codice, marker in abbinati:
            try:
                stimato = chunk.crs.project(chunk.transform.matrix.mulp(marker.position))
                errori[codice] = round((stimato - marker.reference.location).norm(), 3)
            except Exception:  # noqa: BLE001 - l'errore è un'informazione in più, non un motivo per fermarsi
                continue
        if errori:
            info["errorsM"] = errori
            info["rmsM"] = round((sum(e * e for e in errori.values()) / len(errori)) ** 0.5, 3)
            out.write("INFO target: errore medio %.3f m (%s)\n" % (
                info["rmsM"], ", ".join("%d: %.3f" % (c, e) for c, e in sorted(errori.items()))))
        info["used"] = True
        doc.save()
        return info
    except Exception as exc:  # noqa: BLE001 - i target non devono uccidere il job
        out.write("INFO target non applicati: %s\n" % exc)
        return None


def apply_scale(chunk, doc, ms, session_dir, out):
    """Mette il modello in scala reale, se scale.json lo chiede. Mai bloccante: al peggio
    il modello resta in unità arbitrarie con un INFO nel log.

    - method "tap": due pixel su una foto → raggi dalla camera → intersezione col modello
      (pickPoint) → distanza interna → world (transform.scale) → fattore mm→metri applicato
      alla transform del chunk (ricetta vaso_fusione/vaso_scala_marker di Lagoi).
    - method "targets": detectMarkers (target circolari 12 bit) + scale bar con la distanza
      dichiarata + updateTransform.
    """
    path = os.path.join(session_dir, "scale.json")
    if not os.path.isfile(path):
        return None
    try:
        info = json.load(open(path))
    except ValueError:
        out.write("INFO scala: scale.json illeggibile, salto\n")
        return None

    method = info.get("method")
    try:
        if method in ("tap", "ruler"):
            stem = info["photo"]
            camera = next((c for c in chunk.cameras if c.label == stem and c.transform is not None), None)
            if camera is None:
                raise RuntimeError("camera %s non allineata" % stem)
            points = []
            for key in ("a", "b"):
                px, py = info[key]
                target = camera.unproject(ms.Vector([float(px), float(py)]))
                hit = chunk.model.pickPoint(camera.center, target)
                if hit is None:
                    raise RuntimeError("il tocco %s non interseca il modello" % key)
                points.append(hit)
            internal = (points[0] - points[1]).norm()
            world = internal * chunk.transform.matrix.scale()
            if world <= 0:
                raise RuntimeError("distanza nulla fra i due tocchi")
            factor = (float(info["lengthMM"]) / 1000.0) / world
            S = ms.Matrix([[factor, 0, 0, 0], [0, factor, 0, 0], [0, 0, factor, 0], [0, 0, 0, 1]])
            chunk.transform.matrix = S * chunk.transform.matrix
            out.write("INFO scala (tocco): %.1f mm -> fattore %.6f\n" % (info["lengthMM"], factor))
            doc.save()
            return {"method": method, "lengthMM": float(info["lengthMM"]), "factor": factor}

        if method == "targets":
            distance = info.get("targetDistanceMM")
            if not distance:
                return None
            chunk.detectMarkers(target_type=ms.CircularTarget12bit, tolerance=50)
            markers = sorted(chunk.markers, key=lambda m: m.label)
            if len(markers) < 2:
                raise RuntimeError("trovati %d target (ne servono almeno 2)" % len(markers))
            bar = chunk.addScalebar(markers[0], markers[1])
            bar.reference.distance = float(distance) / 1000.0
            chunk.updateTransform()
            out.write("INFO scala (target): %s-%s a %.1f mm\n" % (markers[0].label, markers[1].label, distance))
            doc.save()
            return {"method": "targets", "lengthMM": float(distance), "factor": None}
    except Exception as exc:  # noqa: BLE001 - la scala non deve mai far fallire la ricostruzione
        out.write("INFO scala non applicata: %s\n" % exc)
    return None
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
        if name.startswith("."):
            continue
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
    merge = load_merge(session_dir)

    gpus = ms.app.enumGPUDevices()
    if gpus:
        ms.app.gpu_mask = (1 << len(gpus)) - 1

    def P(stage: str) -> Progress:
        return Progress(stage, out=out)

    doc = ms.Document()
    doc.save(path=project_path)

    if merge and merge.get("method") == "chunks":
        chunk = build_chunks_merge(doc, ms, photos, masks_dir, cfg, P, out, merge)
        total = len(chunk.cameras)
        aligned = sum(1 for c in chunk.cameras if c.transform is not None)
    else:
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

        # Le maschere servono a ricostruire il solo oggetto, NON a cercare i punti comuni: su
        # oggetti scuri e lisci, filtrando anche il matching restano pochissime feature (misurato:
        # 3/96 con filtro, 96/96 senza). UNICA eccezione: la FUSIONE di due posizioni, dove lo
        # sfondo cambia rispetto all'oggetto e senza maschere l'aggancio avviene sul tavolo
        # (ricetta vaso_pipeline2 di Lagoi).
        merge_masked = bool(merge)
        match_kwargs = dict(
            downscale=cfg["match_downscale"],
            generic_preselection=True,
            reference_preselection=False,
            filter_mask=False,
            progress=P("matchPhotos"),
        )
        if merge_masked:
            # Ricetta vaso_pipeline2 (Lagoi), misurata: 116/116 camere. Col filtro maschera i
            # keypoint vivono solo sull'oggetto, quindi servono tutta la risoluzione, keypoint
            # abbondanti e track ILLIMITATI; il preset qui non comanda (provato con downscale=2 e
            # tiepoint_limit=4000: 8/170 camere).
            match_kwargs.update(
                downscale=1,
                filter_mask=True,
                mask_tiepoints=True,
                keypoint_limit=60000,
                tiepoint_limit=0,
                guided_matching=True,
                reset_matches=True,
            )
        chunk.matchPhotos(**match_kwargs)
        chunk.alignCameras(progress=P("alignCameras"))
        doc.save()

        total = len(chunk.cameras)
        aligned = sum(1 for c in chunk.cameras if c.transform is not None)
        out.write("INFO camere allineate %d/%d\n" % (aligned, total))
        if merge:
            check_groups_aligned(chunk, merge["groups"], out)
            check_groups_bridged(chunk, merge["groups"], out)
        needed = max(MIN_ALIGNED_CAMERAS, int(total * MIN_ALIGNED_FRACTION))
        if aligned < needed:
            raise RuntimeError(
                "Solo %d foto su %d allineate (ne servono almeno %d): scatti troppo distanti tra "
                "loro, poca sovrapposizione o soggetto senza dettagli riconoscibili." % (aligned, total, needed)
            )

    target_info = apply_targets(chunk, doc, ms, session_dir, out)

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

    scale_info = apply_scale(chunk, doc, ms, session_dir, out)
    gcp_info = apply_gcp(chunk, doc, ms, session_dir, out)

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

    rasters = build_rasters(chunk, ms, ms_dir, out, P)

    faces = len(chunk.model.faces) if getattr(chunk, "model", None) is not None else 0
    result = {
        "outputs": {
            "project": project_path,
            "model": model_path,
            "pointCloud": cloud_path,
            "directory": ms_dir,
            **rasters,
        },
        "stats": {"camerasTotal": total, "camerasAligned": aligned, "faces": faces, "masked": has_masks},
    }
    if scale_info:
        result["scale"] = scale_info
    if gcp_info:
        result["gcp"] = gcp_info
    if target_info:
        result["targets"] = target_info
    with open(os.path.join(ms_dir, "result.json"), "w") as fh:
        json.dump(result, fh, indent=2)
    out.write("RESULT %s\n" % json.dumps(result))
    out.flush()
    return result


def is_georeferenced(chunk) -> bool:
    """Le foto portano le coordinate? Solo allora DEM e ortofoto hanno un senso.

    Un vaso sul tavolo non ha un «modello del terreno»: farlo sarebbe tempo buttato e un file che
    non vuol dire niente. Le foto di un drone invece hanno il GPS, e lì DEM e ortofoto sono il
    motivo per cui si vola.
    """
    for cam in getattr(chunk, "cameras", []):
        riferimento = getattr(cam, "reference", None)
        if riferimento is not None and getattr(riferimento, "location", None) is not None:
            return True
    return False


def build_rasters(chunk, ms, ms_dir: str, out, P) -> Dict[str, str]:
    """Il modello del terreno e l'ortofoto, per i rilievi dall'alto.

    Si fanno dopo il modello, così se qualcosa va storto qui il lavoro fatto resta buono: si
    scrive il motivo nel log e si va avanti senza raster.
    """
    if not is_georeferenced(chunk):
        out.write("INFO foto senza coordinate: niente DEM ne' ortofoto (servono a un rilievo dall'alto)\n")
        return {}
    fuori: Dict[str, str] = {}
    dem_path = os.path.join(ms_dir, "dem.tif")
    orto_path = os.path.join(ms_dir, "orthophoto.tif")
    try:
        chunk.buildDem(source_data=ms.PointCloudData, interpolation=ms.EnabledInterpolation,
                       progress=P("buildDem"))
        chunk.exportRaster(path=dem_path, source_data=ms.ElevationData,
                           image_format=ms.ImageFormatTIFF, progress=P("exportDem"))
        fuori["dem"] = dem_path
    except Exception as e:  # noqa: BLE001 - il modello è già salvato: il DEM è un di più
        out.write("INFO DEM non riuscito: %s\n" % e)
    try:
        chunk.buildOrthomosaic(surface_data=ms.ElevationData, blending_mode=ms.MosaicBlending,
                               fill_holes=True, progress=P("buildOrthomosaic"))
        chunk.exportRaster(path=orto_path, source_data=ms.OrthomosaicData,
                           image_format=ms.ImageFormatTIFF, progress=P("exportOrthomosaic"))
        fuori["orthophoto"] = orto_path
    except Exception as e:  # noqa: BLE001
        out.write("INFO ortofoto non riuscita: %s\n" % e)
    out.flush()
    return fuori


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
