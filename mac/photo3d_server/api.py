from __future__ import annotations

from typing import Protocol

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel

from . import VERSION
from .config import PRESET_NAMES, Settings
from .storage import PHOTO_NAME_RE, InvalidPhotoName, SessionNotFound, SessionStorage


class QueueProtocol(Protocol):
    def enqueue(self, session_id: str) -> None: ...


class CreateSessionBody(BaseModel):
    id: str
    name: str
    createdAt: str
    preset: str = "medium"
    device: str = ""


class FinishBody(BaseModel):
    expectedPhotoCount: int


def create_app(storage: SessionStorage, queue: QueueProtocol, settings: Settings) -> FastAPI:
    app = FastAPI(title="photo3d-server", version=VERSION)

    def _status_or_404(session_id: str) -> dict:
        try:
            return storage.status(session_id)
        except SessionNotFound:
            raise HTTPException(status_code=404, detail="Sessione sconosciuta")

    @app.get("/api/health")
    def health() -> dict:
        return {
            "name": settings.service_name,
            "version": VERSION,
            "root": str(storage.root),
            "metashapeAvailable": settings.metashape_available,
            "freeBytes": storage.free_bytes(),
        }

    @app.get("/api/sessions")
    def list_sessions() -> list:
        return storage.list()

    @app.post("/api/sessions", status_code=201)
    def create_session(body: CreateSessionBody, response: Response) -> dict:
        if body.preset not in PRESET_NAMES:
            raise HTTPException(status_code=422, detail=f"Preset sconosciuto: {body.preset}")
        if storage.free_bytes() < settings.min_free_bytes:
            raise HTTPException(status_code=507, detail="Spazio su disco insufficiente")
        data, created = storage.create(body.id, body.name, body.createdAt, body.preset, body.device)
        if not created:
            response.status_code = 200
        return data

    @app.get("/api/sessions/{session_id}")
    def get_session(session_id: str) -> dict:
        return _status_or_404(session_id)

    @app.put("/api/sessions/{session_id}/photos/{filename}")
    async def upload_photo(session_id: str, filename: str, request: Request) -> dict:
        if not PHOTO_NAME_RE.match(filename):
            raise HTTPException(status_code=400, detail="Nome file non valido (atteso .jpg)")
        _status_or_404(session_id)
        body = await request.body()
        try:
            size = storage.save_photo(session_id, filename, [body])
        except InvalidPhotoName:
            raise HTTPException(status_code=400, detail="Nome file non valido")
        return {"filename": filename, "byteCount": size}

    @app.post("/api/sessions/{session_id}/finish")
    def finish(session_id: str, body: FinishBody) -> dict:
        st = _status_or_404(session_id)
        if st["status"] == "processing":
            raise HTTPException(status_code=409, detail="Sessione già in elaborazione")
        if st["photoCount"] == 0 or st["photoCount"] != body.expectedPhotoCount:
            raise HTTPException(
                status_code=409,
                detail={"expected": body.expectedPhotoCount, "received": st["photoCount"]},
            )
        data = storage.update(
            session_id,
            status="queued",
            expectedPhotoCount=body.expectedPhotoCount,
            error=None,
            progress=0.0,
            stage=None,
        )
        queue.enqueue(session_id)
        return data

    return app
