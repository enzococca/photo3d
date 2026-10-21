from __future__ import annotations

import collections
import json
import os
import queue as queue_mod
import re
import subprocess
import sys
import threading
from pathlib import Path
from typing import Callable, Optional

from .config import Settings
from .storage import SessionStorage, now_iso

# Metashape stampa la sua barra di avanzamento senza newline, quindi la nostra riga
# "PROGRESS <stage> <pct>" finisce accodata al suo output: cerchiamo ovunque nella riga.
PROGRESS_RE = re.compile(r"PROGRESS\s+(\S+)\s+([0-9.]+)\s*$")
JOB_SCRIPT = Path(__file__).with_name("metashape_job.py")


def radice_sorgenti() -> Path:
    """Da dove un interprete esterno (motore open, SAM2) importa `photo3d_server`: i sorgenti
    accanto a questo file, oppure, nell'eseguibile PyInstaller, la copia dei .py messa fra i dati."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).parent.parent
LOG_TAIL_LINES = 15

Runner = Callable[[list[str], dict[str, str], Callable[[str], None]], int]


class SubprocessRunner:
    """Lancia il comando e consegna stdout/stderr riga per riga a on_line."""

    def run(self, argv: list[str], env: dict[str, str], on_line: Callable[[str], None]) -> int:
        proc = subprocess.Popen(
            argv,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            on_line(line.rstrip("\n"))
        return proc.wait()


class ProcessingQueue:
    def __init__(
        self,
        storage: SessionStorage,
        settings: Settings,
        runner: Optional[Runner] = None,
        mask_runner: Optional[Callable[[str, Optional[dict], Optional[str], Callable[[str], None]], dict]] = None,
    ):
        self.storage = storage
        self.settings = settings
        self.runner: Runner = runner or SubprocessRunner().run
        self.mask_runner = mask_runner
        self._queue: "queue_mod.Queue[Optional[str]]" = queue_mod.Queue()
        self._thread: Optional[threading.Thread] = None
        self.current: Optional[str] = None

    # ---- ciclo di vita
    def start(self) -> None:
        for sid in self.storage.sessions_with_status("processing", "queued"):
            self.storage.update(sid, status="queued", stage=None, progress=0.0)
            self.enqueue(sid)
        self._thread = threading.Thread(target=self._loop, name="photo3d-queue", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._thread is None:
            return
        self._queue.put(None)
        self._thread.join()
        self._thread = None

    def enqueue(self, session_id: str) -> None:
        self._queue.put(session_id)

    def _loop(self) -> None:
        while True:
            sid = self._queue.get()
            if sid is None:
                return
            self.process(sid)

    # ---- elaborazione
    def build_command(self, session_id: str) -> tuple[list[str], dict[str, str]]:
        st = self.storage.status(session_id)
        env = dict(os.environ)
        env["PHOTO3D_SESSION_DIR"] = st["directory"]
        env["PHOTO3D_PRESET"] = st["preset"]
        motore = st.get("engine") or "metashape"
        if motore == "odm":
            argv = [sys.executable, "-m", "photo3d_server.odm_job"]
            env["PHOTO3D_ODM_NODE"] = self.settings.odm_node
        elif motore == "open":
            from .engines import registry as engine_registry

            argv = [str(engine_registry.python_open()), "-m", "photo3d_server.colmap_job"]
            env["PYTHONPATH"] = str(radice_sorgenti())
            env["PHOTO3D_OPENMVS"] = str(engine_registry.openmvs_dir())
            manifest = engine_registry.manifest() or {}
            env["PHOTO3D_CUDA"] = "1" if manifest.get("cuda") else "0"
        elif motore == "ppg":
            from .engines import ppg

            # gira nell'interprete o nell'app del motore: niente PYTHONPATH verso il server
            argv = ppg.comando(st["directory"], st["preset"])
            env.pop("PYTHONPATH", None)
        else:
            argv = [str(self.settings.metashape_app), "-r", str(JOB_SCRIPT)]
        return argv, env

    def process(self, session_id: str) -> None:
        self.current = session_id
        tail: collections.deque[str] = collections.deque(maxlen=LOG_TAIL_LINES)
        try:
            self.storage.update(
                session_id, status="processing", progress=0.0, stage="start", error=None, startedAt=now_iso()
            )
            ms_dir = self.storage.metashape_dir(session_id)
            log_path = ms_dir / "log.txt"
            argv, env = self.build_command(session_id)
            with open(log_path, "w") as log:

                def on_line(line: str) -> None:
                    log.write(line + "\n")
                    log.flush()
                    tail.append(line)
                    m = PROGRESS_RE.search(line)
                    if m:
                        self.storage.update(session_id, stage=m.group(1), progress=float(m.group(2)))

                st = self.storage.status(session_id)
                for riga in self._intestazione(st):
                    on_line(riga)
                self._write_scale_file(st, on_line)
                if st.get("useMasks") and not st.get("objectPoint"):
                    on_line("INFO maschere: nessun punto oggetto toccato, passo saltato")
                if st.get("useMasks") and st.get("objectPoint"):
                    signature = {"objectPoint": st.get("objectPoint"), "objectPhoto": st.get("objectPhoto")}
                    masks_dir = Path(st["directory"]) / "masks"
                    existing = len(list(masks_dir.glob("*.png"))) if masks_dir.is_dir() else 0
                    if st.get("masksFor") == signature and existing >= st["photoCount"]:
                        on_line("INFO maschere già pronte: riuso (%d file)" % existing)
                    else:
                        runner = self.mask_runner or self._default_mask_runner
                        if self.mask_runner is None and not self.masks_available():
                            raise RuntimeError(
                                "Maschere richieste ma SAM2 non disponibile: nella finestra del server "
                                "«Riconoscimento oggetto → Scarica e installa», oppure l'extra 'masks' "
                                "(uv sync --extra masks) o PHOTO3D_SAM_WEIGHTS."
                            )
                        self.storage.update(session_id, stage="masks", progress=0.0)
                        on_line("INFO passo maschere (SAM2)")
                        mres = runner(st["directory"], st.get("objectPoint"), st.get("objectPhoto"), on_line)
                        mres = mres or {}
                        self.storage.update(
                            session_id,
                            masksCovered=mres.get("covered"),
                            maskCoverage=mres.get("masks", {}),
                            maskFailed=mres.get("failed", []),
                            masksFor=signature,
                        )

                on_line("COMANDO " + " ".join(argv))
                code = self.runner(argv, env, on_line)
            if code == 0:
                if (st.get("engine") or "metashape") == "ppg":
                    from .engines import ppg

                    ppg.sistema_prodotti(ms_dir)
                result = self._read_result(ms_dir)
                self.storage.update(
                    session_id,
                    status="done",
                    progress=100.0,
                    stage="done",
                    outputs=result.get("outputs", {}),
                    stats=result.get("stats", {}),
                    finishedAt=now_iso(),
                )
            else:
                self.storage.update(
                    session_id,
                    status="failed",
                    error=f"Elaborazione fallita: exit code {code}\n" + "\n".join(tail),
                    finishedAt=now_iso(),
                )
        except Exception as exc:  # noqa: BLE001 - la coda non deve morire
            self.storage.update(session_id, status="failed", error=f"{exc}", finishedAt=now_iso())
        finally:
            self.current = None

    def _write_scale_file(self, st: dict, log: Callable[[str], None]) -> None:
        """Prepara scale.json per lo script Metashape: tocchi convertiti in pixel RAW.

        La conversione EXIF richiede Pillow (py3.13): dentro Metashape (py3.9) non c'è.
        """
        directory = Path(st["directory"])
        path = directory / "scale.json"
        bar = st.get("scaleBar")
        target = st.get("targetDistanceMM")
        auto = st.get("autoRuler")
        if not bar and not target and not auto:
            path.unlink(missing_ok=True)
            return
        info: dict = {"targetDistanceMM": target}
        if bar:
            from PIL import Image

            from . import orient

            stem = bar["photo"].rsplit(".", 1)[0]
            photo_path = next(iter(directory.glob(f"photos/{stem}.*")), None)
            if photo_path is None:
                log(f"INFO scala: foto {bar['photo']} non trovata, uso i target se presenti")
                info["method"] = "targets" if target else "none"
            else:
                img = Image.open(photo_path)
                img.load()
                o = orient.exif_orientation(img)
                up = orient.to_upright(img, o)
                a = orient.point_to_raw((bar["a"]["x"], bar["a"]["y"]), o, up.size)
                b = orient.point_to_raw((bar["b"]["x"], bar["b"]["y"]), o, up.size)
                info.update({"method": "tap", "photo": stem, "a": list(a), "b": list(b),
                             "lengthMM": bar["lengthMM"]})
        elif target:
            info["method"] = "targets"
        elif auto:
            detected = self._detect_ruler(directory, st, log)
            if detected is None:
                log("INFO scala: stecca non trovata in nessuna foto provata")
                path.unlink(missing_ok=True)
                return
            info.update(detected)
        path.write_text(json.dumps(info))
        log(f"INFO scala: preparato scale.json ({info['method']})")

    def _detect_ruler(self, directory: Path, st: dict, log: Callable[[str], None]):
        """Prova la foto di riferimento e poi un campione delle altre: basta un riscontro."""
        try:
            import numpy as np
            from PIL import Image

            from . import orient, ruler
        except ImportError as exc:
            log(f"INFO scala: rilevamento stecca non disponibile ({exc})")
            return None
        photos = sorted((directory / "photos").glob("*.jp*g"))
        if not photos:
            return None
        ref = st.get("objectPhoto") or ""
        ref_stem = ref.rsplit(".", 1)[0]
        ordered = sorted(photos, key=lambda p: 0 if p.stem == ref_stem else 1)
        step = max(1, len(ordered) // 12)
        for photo in ordered[::step][:12]:
            img = Image.open(photo)
            img.load()
            o = orient.exif_orientation(img)
            up = img if o == 1 else orient.to_upright(img, o)
            hit = ruler.find_ruler(np.asarray(up.convert("RGB")))
            if not hit:
                continue
            W, H = up.size
            a = orient.point_to_raw((hit["a"][0] / max(W - 1, 1), hit["a"][1] / max(H - 1, 1)), o, (W, H))
            b = orient.point_to_raw((hit["b"][0] / max(W - 1, 1), hit["b"][1] / max(H - 1, 1)), o, (W, H))
            length = float(st.get("rulerLengthMM") or 130.0)
            log(f"INFO scala: stecca trovata in {photo.stem} ({hit['squares']} tacche)")
            return {"method": "ruler", "photo": photo.stem, "a": list(a), "b": list(b), "lengthMM": length}
        return None

    def _versioni(self, motore: str) -> str:
        """Che cosa ha fatto davvero il lavoro: percorso, nodo o manifest del motore."""
        if motore == "open":
            from . import engines

            m = engines.manifest() or {}
            return "pycolmap %s, open3d %s, openmvs %s, cuda %s" % (
                m.get("pycolmap", "?"), m.get("open3d", "?"),
                m.get("openmvs", "?"), m.get("cuda", "?"),
            )
        if motore == "odm":
            return self.settings.odm_node
        if motore == "ppg":
            from .engines import ppg

            return "PyArchInit Photogrammetry, " + ppg.descrizione()
        return str(self.settings.metashape_app)

    def _intestazione(self, st: dict) -> list[str]:
        motore = st.get("engine") or "metashape"
        maschere = "sì" if st.get("useMasks") and st.get("objectPoint") else "no"
        return [
            "=== Photo3D %s ===" % now_iso(),
            "sessione: %s (%s)" % (st.get("name"), st.get("id")),
            "motore: %s" % motore,
            "preset: %s" % st.get("preset"),
            "foto: %d" % (st.get("photoCount") or 0),
            "maschere: %s" % maschere,
            "versioni: %s" % self._versioni(motore),
        ]

    def masks_available(self) -> bool:
        """Il server ha torch, oppure c'è il SAM2 installato a parte."""
        from .engines import sam2

        return self.settings.masks_available or sam2.available()

    def _default_mask_runner(
        self, session_dir: str, object_point: Optional[dict], object_photo: Optional[str], log: Callable[[str], None]
    ) -> dict:
        if self.settings.masks_available:
            from . import masks

            predict = masks.make_sam_predict(self.settings.sam_weights, log=log)
            return masks.generate_masks(Path(session_dir), object_point, predict, log=log, object_photo=object_photo)
        # SAM2 installato a parte (Windows e Linux, o un Mac senza l'extra): gira nel suo interprete,
        # con lo stesso protocollo dei motori esterni, e lascia l'esito in un file
        from .engines import sam2

        env = dict(os.environ)
        env["PYTHONPATH"] = str(radice_sorgenti())
        env["PHOTO3D_SESSION_DIR"] = str(session_dir)
        env["PHOTO3D_SAM_WEIGHTS"] = str(sam2.pesi())
        env["PHOTO3D_OBJECT_POINT"] = json.dumps(object_point)
        env["PHOTO3D_OBJECT_PHOTO"] = object_photo or ""
        argv = [str(sam2.python_sam2()), "-m", "photo3d_server.masks_job"]
        log("COMANDO " + " ".join(argv))
        codice = self.runner(argv, env, log)
        if codice != 0:
            raise RuntimeError("SAM2 ha risposto %d: vedi le righe sopra" % codice)
        esito = Path(session_dir) / "metashape" / "masks-result.json"
        return json.loads(esito.read_text()) if esito.is_file() else {}

    @staticmethod
    def _read_result(ms_dir: Path) -> dict:
        path = ms_dir / "result.json"
        if not path.is_file():
            return {}
        try:
            return json.loads(path.read_text())
        except ValueError:
            return {}
