from __future__ import annotations

import json
import os
import re
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

PHOTO_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+\.(jpe?g|JPE?G)$")
SUMMARY_FIELDS = ("id", "name", "createdAt", "preset", "status", "progress", "stage", "error")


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
        self._lock = threading.RLock()
        self._dirs: dict[str, Path] = self._scan()

    # ---- interno
    def _scan(self) -> dict[str, Path]:
        found: dict[str, Path] = {}
        for d in self.root.iterdir():
            f = d / "session.json"
            if not (d.is_dir() and f.is_file()):
                continue
            try:
                found[json.loads(f.read_text())["id"]] = d
            except (ValueError, KeyError, OSError):
                continue
        return found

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
    def create(self, session_id: str, name: str, created_at: str, preset: str, device: str = "") -> tuple[dict, bool]:
        with self._lock:
            try:
                return self.status(session_id), False
            except SessionNotFound:
                pass
            base = f"{_stamp(created_at)}_{slugify(name)}"
            d = self.root / base
            n = 1
            while d.exists():
                n += 1
                d = self.root / f"{base}-{n}"
            (d / "photos").mkdir(parents=True)
            (d / "metashape").mkdir()
            data = {
                "id": session_id,
                "name": name,
                "createdAt": created_at,
                "preset": preset,
                "device": device,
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
