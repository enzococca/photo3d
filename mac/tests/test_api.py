import pytest
from fastapi.testclient import TestClient

from photo3d_server.api import create_app

SID = "0F1B2C3D-0000-4000-8000-000000000001"
BODY = {"id": SID, "name": "Vaso", "createdAt": "2026-08-28T14:30:12Z", "preset": "high", "device": "iPhone 17 Pro"}


class FakeQueue:
    def __init__(self):
        self.enqueued = []

    def enqueue(self, session_id):
        self.enqueued.append(session_id)


@pytest.fixture
def queue():
    return FakeQueue()


@pytest.fixture
def client(storage, queue, settings):
    return TestClient(create_app(storage, queue, settings))


def test_health(client, settings):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "TestMac"
    assert body["root"] == str(settings.root)
    assert body["metashapeAvailable"] is False
    assert body["freeBytes"] > 0


def test_create_session_201_then_200(client):
    r = client.post("/api/sessions", json=BODY)
    assert r.status_code == 201
    assert r.json()["status"] == "created" and r.json()["photoCount"] == 0
    r = client.post("/api/sessions", json=BODY)
    assert r.status_code == 200


def test_create_rejects_unknown_preset(client):
    r = client.post("/api/sessions", json={**BODY, "preset": "ultra"})
    assert r.status_code == 422


def test_create_507_when_disk_full(storage, queue, settings):
    settings.min_free_bytes = 10**18
    c = TestClient(create_app(storage, queue, settings))
    assert c.post("/api/sessions", json=BODY).status_code == 507


def test_get_unknown_session_404(client):
    assert client.get("/api/sessions/nope").status_code == 404


def test_upload_photo_and_manifest(client):
    client.post("/api/sessions", json=BODY)
    r = client.put(f"/api/sessions/{SID}/photos/IMG_0001.jpg", content=b"\xff\xd8\xff" * 10, headers={"Content-Type": "image/jpeg"})
    assert r.status_code == 200
    assert r.json() == {"filename": "IMG_0001.jpg", "byteCount": 30}
    st = client.get(f"/api/sessions/{SID}").json()
    assert st["photos"] == {"IMG_0001.jpg": 30} and st["status"] == "uploading"


def test_upload_bad_filename_400(client):
    client.post("/api/sessions", json=BODY)
    assert client.put(f"/api/sessions/{SID}/photos/foto.png", content=b"x").status_code == 400


def test_upload_unknown_session_404(client):
    assert client.put("/api/sessions/nope/photos/IMG_0001.jpg", content=b"x").status_code == 404


def test_finish_count_mismatch_409(client, queue):
    client.post("/api/sessions", json=BODY)
    client.put(f"/api/sessions/{SID}/photos/IMG_0001.jpg", content=b"x")
    r = client.post(f"/api/sessions/{SID}/finish", json={"expectedPhotoCount": 2})
    assert r.status_code == 409
    assert r.json()["detail"] == {"expected": 2, "received": 1}
    assert queue.enqueued == []


def test_finish_zero_photos_409(client):
    client.post("/api/sessions", json=BODY)
    assert client.post(f"/api/sessions/{SID}/finish", json={"expectedPhotoCount": 0}).status_code == 409


def test_finish_enqueues(client, queue):
    client.post("/api/sessions", json=BODY)
    client.put(f"/api/sessions/{SID}/photos/IMG_0001.jpg", content=b"x")
    r = client.post(f"/api/sessions/{SID}/finish", json={"expectedPhotoCount": 1})
    assert r.status_code == 200
    assert r.json()["status"] == "queued" and r.json()["expectedPhotoCount"] == 1
    assert queue.enqueued == [SID]


def test_finish_while_processing_409(client, storage, queue):
    client.post("/api/sessions", json=BODY)
    client.put(f"/api/sessions/{SID}/photos/IMG_0001.jpg", content=b"x")
    storage.update(SID, status="processing")
    assert client.post(f"/api/sessions/{SID}/finish", json={"expectedPhotoCount": 1}).status_code == 409
    assert queue.enqueued == []


def test_finish_again_after_failure_requeues(client, storage, queue):
    client.post("/api/sessions", json=BODY)
    client.put(f"/api/sessions/{SID}/photos/IMG_0001.jpg", content=b"x")
    storage.update(SID, status="failed", error="boom")
    r = client.post(f"/api/sessions/{SID}/finish", json={"expectedPhotoCount": 1})
    assert r.status_code == 200 and r.json()["error"] is None and queue.enqueued == [SID]


def test_list_sessions(client):
    client.post("/api/sessions", json=BODY)
    r = client.get("/api/sessions")
    assert r.status_code == 200 and r.json()[0]["id"] == SID
