from __future__ import annotations

import json
import os
import re
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

# niente punto iniziale: su exFAT macOS crea sidecar AppleDouble (._IMG_x.jpg) che NON sono foto
PHOTO_NAME_RE = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9_.-]*\.(jpe?g|JPE?G)$")
MASK_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+\.png$")
# device ed engine: le app elencano le sessioni del server («Sessioni sul Mac») e dicono di chi sono
SUMMARY_FIELDS = ("id", "name", "createdAt", "preset", "status", "progress", "stage", "error", "device", "engine")


class SessionNotFound(KeyError):
    pass


class InvalidPhotoName(ValueError):
    pass


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def slugify(name: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower()
    return slug[:40] or "sessione"


def _stamp(created_at: str) -> str:
    try:
        dt = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.astimezone()
    except ValueError:
        dt = datetime.now()
    return dt.strftime("%Y-%m-%d_%H%M%S")


class SessionStorage:
    """Una cartella per sessione sotto `root`, con session.json come stato."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._index_path = self.root / ".photo3d_index.json"
        self._lock = threading.RLock()
        self._dirs: dict[str, Path] = self._scan()

    # ---- interno
    def _scan(self) -> dict[str, Path]:
        found: dict[str, Path] = {}
        candidates: list[Path] = list(self.root.iterdir())
        try:
            index = json.loads(self._index_path.read_text())
            candidates += [Path(p) for p in index.values()]
        except (ValueError, OSError):
            pass
        for d in candidates:
            f = d / "session.json"
            if not (d.is_dir() and f.is_file()):
                continue
            try:
                found[json.loads(f.read_text())["id"]] = d
            except (ValueError, KeyError, OSError):
                continue
        return found

    def _save_index(self) -> None:
        try:
            self._index_path.write_text(json.dumps({sid: str(p) for sid, p in self._dirs.items()}))
        except OSError:
            pass

    def _dir(self, session_id: str) -> Path:
        d = self._dirs.get(session_id)
        if d is None or not d.is_dir():
            self._dirs = self._scan()
            d = self._dirs.get(session_id)
        if d is None:
            raise SessionNotFound(session_id)
        return d

    @staticmethod
    def _read(d: Path) -> dict[str, Any]:
        return json.loads((d / "session.json").read_text())

    @staticmethod
    def _write(d: Path, data: dict[str, Any]) -> None:
        tmp = d / "session.json.tmp"
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False))
        os.replace(tmp, d / "session.json")

    # ---- API
    def create(
        self,
        session_id: str,
        name: str,
        created_at: str,
        preset: str,
        device: str = "",
        *,
        use_masks: bool = True,
        object_point: Optional[dict] = None,
        object_photo: Optional[str] = None,
        scale_bar: Optional[dict] = None,
        target_distance_mm: Optional[float] = None,
        auto_ruler: bool = False,
        ruler_length_mm: Optional[float] = None,
        destination: Optional[str] = None,
        subfolder: str = "",
        engine: str = "metashape",
    ) -> tuple[dict, bool]:
        with self._lock:
            try:
                return self.status(session_id), False
            except SessionNotFound:
                pass
            root = Path(destination).expanduser() if destination else self.root
            sub = slugify(subfolder) if subfolder else ""
            if sub:
                root = root / sub
            root.mkdir(parents=True, exist_ok=True)
            base = f"{_stamp(created_at)}_{slugify(name)}"
            d = root / base
            n = 1
            while d.exists():
                n += 1
                d = root / f"{base}-{n}"
            (d / "photos").mkdir(parents=True)
            (d / "metashape").mkdir()
            (d / "masks").mkdir()
            data = {
                "id": session_id,
                "name": name,
                "createdAt": created_at,
                "preset": preset,
                "device": device,
                "useMasks": use_masks,
                "objectPoint": object_point,
                "objectPhoto": object_photo,
                "scaleBar": scale_bar,
                "targetDistanceMM": target_distance_mm,
                "autoRuler": auto_ruler,
                "rulerLengthMM": ruler_length_mm,
                "engine": engine,
                "subfolder": sub,
                "status": "created",
                "stage": None,
                "progress": 0.0,
                "error": None,
                "outputs": {},
                "stats": {},
                "directory": str(d),
                "expectedPhotoCount": None,
                "receivedAt": now_iso(),
            }
            self._write(d, data)
            self._dirs[session_id] = d
            self._save_index()
            return self.status(session_id), True

    def manifest(self, session_id: str) -> dict[str, int]:
        photos = self._dir(session_id) / "photos"
        return {
            p.name: p.stat().st_size
            for p in sorted(photos.iterdir())
            if p.is_file() and PHOTO_NAME_RE.match(p.name)
        }

    def photo_paths(self, session_id: str) -> list[Path]:
        photos = self._dir(session_id) / "photos"
        return [photos / name for name in self.manifest(session_id)]

    def metashape_dir(self, session_id: str) -> Path:
        d = self._dir(session_id) / "metashape"
        d.mkdir(exist_ok=True)
        return d

    def masks_dir(self, session_id: str) -> Path:
        d = self._dir(session_id) / "masks"
        d.mkdir(exist_ok=True)
        return d

    def status(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            d = self._dir(session_id)
            data = self._read(d)
            manifest = self.manifest(session_id)
            data["photos"] = manifest
            data["photoCount"] = len(manifest)
            return data

    def update(self, session_id: str, **fields: Any) -> dict[str, Any]:
        with self._lock:
            d = self._dir(session_id)
            data = self._read(d)
            data.update(fields)
            self._write(d, data)
            return self.status(session_id)

    def save_photo(self, session_id: str, filename: str, chunks: Iterable[bytes]) -> int:
        if not PHOTO_NAME_RE.match(filename):
            raise InvalidPhotoName(filename)
        photos = self._dir(session_id) / "photos"
        part = photos / (filename + ".part")
        size = 0
        with open(part, "wb") as fh:
            for chunk in chunks:
                fh.write(chunk)
                size += len(chunk)
        os.replace(part, photos / filename)
        with self._lock:
            if self._read(self._dir(session_id))["status"] == "created":
                self.update(session_id, status="uploading")
        return size

    @staticmethod
    def _link_or_copy(src: Path, dst: Path) -> None:
        """Hard link dove possibile; l'exFAT (SSD esterni) non li supporta → copia."""
        try:
            os.link(src, dst)
        except OSError:
            shutil.copy2(src, dst)

    def create_merged(self, source_ids: list, name: str, method: str, preset: str) -> dict[str, Any]:
        """Sessione nuova con le foto (e maschere) delle sorgenti replicate con prefisso
        di gruppo (a_, b_, …): hard link dove il filesystem lo consente, copia altrove.
        merge.json guida il job."""
        import uuid

        sources = [self.status(sid) for sid in source_ids]      # SessionNotFound se manca
        merged_id = str(uuid.uuid4()).upper()
        data, _ = self.create(merged_id, name, now_iso(), preset, use_masks=True)
        directory = Path(data["directory"])
        groups: dict[str, str] = {}
        masks_complete = True
        for index, src in enumerate(sources):
            prefix = chr(ord("a") + index)
            groups[prefix] = src["id"]
            src_dir = Path(src["directory"])
            for photo in sorted((src_dir / "photos").iterdir()):
                if photo.is_file() and PHOTO_NAME_RE.match(photo.name):
                    self._link_or_copy(photo, directory / "photos" / f"{prefix}_{photo.name}")
                    mask = src_dir / "masks" / (photo.stem + ".png")
                    if mask.is_file():
                        self._link_or_copy(mask, directory / "masks" / f"{prefix}_{photo.stem}.png")
                    else:
                        masks_complete = False
        (directory / "merge.json").write_text(json.dumps({"method": method, "groups": groups}))
        updates: dict[str, Any] = {"merge": {"method": method, "groups": groups}}
        if masks_complete:
            # le maschere sono già tutte qui: il passo SAM2 va saltato
            updates["masksFor"] = {"objectPoint": None, "objectPhoto": None}
        return self.update(merged_id, **updates)

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            self._dirs = self._scan()
            out = []
            for sid in self._dirs:
                st = self.status(sid)
                summary = {k: st.get(k) for k in SUMMARY_FIELDS}
                summary["photoCount"] = st["photoCount"]
                out.append(summary)
            out.sort(key=lambda s: s.get("createdAt") or "", reverse=True)
            return out

    def sessions_with_status(self, *statuses: str) -> list[str]:
        return [s["id"] for s in self.list() if s["status"] in statuses]

    def free_bytes(self) -> int:
        return shutil.disk_usage(self.root).free
