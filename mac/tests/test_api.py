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


def test_health_dice_se_il_motore_open_c_e_e_quanto_pesa(client):
    body = client.get("/api/health").json()
    assert body["openAvailable"] is False
    assert body["openDownloadMB"] in (145, 220, 670)


def test_motore_open_non_installato_risponde_409(client):
    """409 = 'manca, te lo installo?'. 422 resta per i nomi sbagliati."""
    r = client.post("/api/sessions", json={**BODY, "engine": "open"})
    assert r.status_code == 409
    assert "non installato" in r.json()["detail"]


def test_motore_inesistente_resta_422(client):
    r = client.post("/api/sessions", json={**BODY, "engine": "pippo"})
    assert r.status_code == 422


def test_installazione_parte_e_si_puo_seguire(client, monkeypatch):
    from photo3d_server.engines import install as inst

    def finta(log, solo_scarica=False, **kw):
        log("INFO comincio")
        log("PROGRESS install 100")
        return {"openmvs": "2.4.0"}

    monkeypatch.setattr(inst, "installa", finta)
    r = client.post("/api/engines/open/install", json={"soloScarica": False})
    assert r.status_code == 202
    for _ in range(50):
        stato = client.get("/api/engines/open/install").json()
        if stato["stato"] in ("fatto", "fallito"):
            break
        import time
        time.sleep(0.05)
    assert stato["stato"] == "fatto"
    assert stato["percentuale"] == 100.0
    assert any("comincio" in r for r in stato["righe"])


def test_installazione_fallita_riporta_la_ragione(client, monkeypatch):
    from photo3d_server.engines import install as inst

    def finta(log, solo_scarica=False, **kw):
        raise RuntimeError("Su questo Mac non è disponibile")

    monkeypatch.setattr(inst, "installa", finta)
    client.post("/api/engines/open/install", json={"soloScarica": False})
    for _ in range(50):
        stato = client.get("/api/engines/open/install").json()
        if stato["stato"] in ("fatto", "fallito"):
            break
        import time
        time.sleep(0.05)
    assert stato["stato"] == "fallito"
    assert "non è disponibile" in stato["messaggio"]


def test_rimozione_rifiutata_durante_installazione(client, monkeypatch):
    """DELETE /api/engines/open deve rifiutare con 409 mentre l'installazione è in corso."""
    from photo3d_server.engines import install as inst
    import threading
    import time

    evento_inizio = threading.Event()
    evento_prosegui = threading.Event()

    def finta_lenta(log, solo_scarica=False, **kw):
        evento_inizio.set()
        evento_prosegui.wait(timeout=5)
        log("PROGRESS install 100")

    monkeypatch.setattr(inst, "installa", finta_lenta)
    client.post("/api/engines/open/install", json={"soloScarica": False})
    evento_inizio.wait(timeout=2)  # Attendi che il thread di lavoro cominci

    try:
        r = client.delete("/api/engines/open")
        assert r.status_code == 409
        assert "Installazione in corso" in r.json()["detail"]
    finally:
        # Lascia finire il thread di installazione (garantito anche se l'assert fallisce)
        evento_prosegui.set()

    for _ in range(50):
        stato = client.get("/api/engines/open/install").json()
        if stato["stato"] in ("fatto", "fallito"):
            break
        time.sleep(0.05)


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


def test_health_reports_masks_available(client):
    assert "masksAvailable" in client.get("/api/health").json()


def test_destinations_endpoint(client):
    r = client.get("/api/destinations")
    assert r.status_code == 200 and isinstance(r.json(), list) and r.json()[0]["kind"] == "current"


def test_create_with_masks_and_object_point(client):
    body = {**BODY, "useMasks": True, "objectPoint": {"x": 0.5, "y": 0.42}}
    r = client.post("/api/sessions", json=body)
    assert r.status_code == 201
    assert r.json()["useMasks"] is True and r.json()["objectPoint"] == {"x": 0.5, "y": 0.42}


def test_create_stores_object_photo(client):
    r = client.post("/api/sessions", json={**BODY, "objectPoint": {"x": 0.4, "y": 0.6}, "objectPhoto": "IMG_0007.jpg"})
    assert r.status_code == 201 and r.json()["objectPhoto"] == "IMG_0007.jpg"


def test_create_rejects_unwritable_destination(client):
    r = client.post("/api/sessions", json={**BODY, "destination": "/no/such/writable/path"})
    assert r.status_code == 400


def test_create_with_destination_and_subfolder(client, tmp_path):
    dest = tmp_path / "ssd"
    r = client.post("/api/sessions", json={**BODY, "destination": str(dest), "subfolder": "Scavo A"})
    assert r.status_code == 201
    assert str(dest) in r.json()["directory"]


def test_export_zip_contains_model(client, storage):
    client.post("/api/sessions", json=BODY)
    ms = storage.metashape_dir(SID)
    (ms / "model.obj").write_text("o 1")
    (ms / "model.mtl").write_text("newmtl m")
    (ms / "model.jpg").write_bytes(b"\xff\xd8jpg")
    r = client.get(f"/api/sessions/{SID}/export.zip")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    import io, zipfile
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert set(names) == {"model.obj", "model.mtl", "model.jpg"}


def test_export_zip_404_when_no_model(client):
    client.post("/api/sessions", json=BODY)
    assert client.get(f"/api/sessions/{SID}/export.zip").status_code == 404


def make_mask(storage, session_id, stem, size=(40, 30), white=True):
    from PIL import Image
    img = Image.new("L", size, 255 if white else 0)
    img.save(storage.masks_dir(session_id) / f"{stem}.png")


def test_mask_preview_served_downscaled(client, storage):
    client.post("/api/sessions", json=BODY)
    make_mask(storage, SID, "IMG_0001", size=(2000, 1500))
    r = client.get(f"/api/sessions/{SID}/masks/IMG_0001.png")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    import io
    from PIL import Image
    img = Image.open(io.BytesIO(r.content))
    assert max(img.size) <= 512          # anteprima leggera per la rete lenta
    assert img.size[0] > img.size[1]     # proporzioni conservate


def test_mask_preview_404_when_missing(client):
    client.post("/api/sessions", json=BODY)
    assert client.get(f"/api/sessions/{SID}/masks/IMG_0009.png").status_code == 404


def test_mask_preview_rejects_bad_name(client):
    client.post("/api/sessions", json=BODY)
    assert client.get(f"/api/sessions/{SID}/masks/..%2Fsecret.png").status_code in (400, 404)


def test_status_exposes_per_photo_mask_coverage(client, storage):
    client.post("/api/sessions", json=BODY)
    storage.update(SID, maskCoverage={"IMG_0001": 12.5}, masksCovered=12.5)
    st = client.get(f"/api/sessions/{SID}").json()
    assert st["maskCoverage"] == {"IMG_0001": 12.5} and st["masksCovered"] == 12.5


def test_model_files_served_individually(client, storage):
    client.post("/api/sessions", json=BODY)
    ms = storage.metashape_dir(SID)
    (ms / "model.obj").write_text("o cube")
    (ms / "model.mtl").write_text("newmtl m")
    (ms / "model.jpg").write_bytes(b"\xff\xd8jpg")
    for name, ctype in [("model.obj", "text/plain"), ("model.mtl", "text/plain"), ("model.jpg", "image/jpeg")]:
        r = client.get(f"/api/sessions/{SID}/model/{name}")
        assert r.status_code == 200, name
        assert r.headers["content-type"].startswith(ctype.split("/")[0])


def test_model_file_rejects_other_names(client, storage):
    client.post("/api/sessions", json=BODY)
    (storage.metashape_dir(SID) / "log.txt").write_text("segreto")
    assert client.get(f"/api/sessions/{SID}/model/log.txt").status_code == 400
    assert client.get(f"/api/sessions/{SID}/model/model.obj").status_code == 404


def test_create_and_finish_carry_scale_settings(client, storage, queue):
    bar = {"a": {"x": 0.2, "y": 0.8}, "b": {"x": 0.7, "y": 0.8}, "photo": "IMG_0003.jpg", "lengthMM": 130}
    r = client.post("/api/sessions", json={**BODY, "scaleBar": bar, "targetDistanceMM": 250})
    assert r.status_code == 201
    st = r.json()
    assert st["scaleBar"]["lengthMM"] == 130 and st["targetDistanceMM"] == 250
    # il finish può aggiornare la scala (impostata dopo l'elaborazione)
    client.put(f"/api/sessions/{SID}/photos/IMG_0001.jpg", content=b"x")
    bar2 = {**bar, "lengthMM": 200}
    r = client.post(f"/api/sessions/{SID}/finish", json={"expectedPhotoCount": 1, "scaleBar": bar2})
    assert r.status_code == 200
    assert r.json()["scaleBar"]["lengthMM"] == 200
    assert queue.enqueued == [SID]


def make_uploaded(client, storage, sid, name, n=2):
    client.post("/api/sessions", json={**BODY, "id": sid, "name": name})
    for i in range(1, n + 1):
        client.put(f"/api/sessions/{sid}/photos/IMG_000{i}.jpg", content=b"x" * (10 + i))
    (storage.masks_dir(sid) / "IMG_0001.png").write_bytes(b"\x89PNG")
    (storage.masks_dir(sid) / "IMG_0002.png").write_bytes(b"\x89PNG")


def test_merge_creates_combined_session(client, storage, queue):
    make_uploaded(client, storage, "A" * 32, "Lato uno")
    make_uploaded(client, storage, "B" * 32, "Lato due")
    r = client.post("/api/merge", json={"sessions": ["A" * 32, "B" * 32], "method": "masked", "name": "Vaso unito"})
    assert r.status_code == 201, r.text
    st = r.json()
    mid = st["id"]
    assert st["name"] == "Vaso unito" and st["useMasks"] is True
    assert st["photoCount"] == 4
    assert sorted(st["photos"]) == ["a_IMG_0001.jpg", "a_IMG_0002.jpg", "b_IMG_0001.jpg", "b_IMG_0002.jpg"]
    from pathlib import Path
    d = Path(st["directory"])
    assert (d / "merge.json").is_file()
    import json as j
    merge = j.loads((d / "merge.json").read_text())
    assert merge["method"] == "masked" and set(merge["groups"]) == {"a", "b"}
    # maschere linkate e riuso attivo
    assert sorted(p.name for p in (d / "masks").glob("*.png")) == \
        ["a_IMG_0001.png", "a_IMG_0002.png", "b_IMG_0001.png", "b_IMG_0002.png"]
    assert st["masksFor"] is not None
    # ed è già in coda
    assert queue.enqueued == [mid]


def test_merge_requires_two_existing_sessions(client, storage):
    make_uploaded(client, storage, "A" * 32, "Solo uno")
    assert client.post("/api/merge", json={"sessions": ["A" * 32, "manca"], "method": "masked"}).status_code == 404
    assert client.post("/api/merge", json={"sessions": ["A" * 32], "method": "masked"}).status_code == 422


def test_log_legge_da_un_offset(client, storage):
    """Il polling manda solo il nuovo: 'prossimo' riparte da dove si era arrivati."""
    client.post("/api/sessions", json=BODY)
    log = storage.metashape_dir(SID) / "log.txt"
    log.write_text("INFO uno\nINFO due\n")
    primo = client.get(f"/api/sessions/{SID}/log").json()
    assert primo["righe"] == ["INFO uno", "INFO due"]
    log.write_text("INFO uno\nINFO due\nINFO tre\n")
    secondo = client.get(f"/api/sessions/{SID}/log", params={"da": primo["prossimo"]}).json()
    assert secondo["righe"] == ["INFO tre"]


def test_log_non_taglia_le_righe_a_meta(client, storage):
    """Con un tetto di byte piccolo si restituiscono solo righe intere."""
    client.post("/api/sessions", json=BODY)
    (storage.metashape_dir(SID) / "log.txt").write_text("INFO una riga lunghissima\nINFO due\n")
    r = client.get(f"/api/sessions/{SID}/log", params={"max_bytes": 20}).json()
    assert r["righe"] == ["INFO una riga lunghissima"]
    assert r["prossimo"] == len("INFO una riga lunghissima\n")


def test_log_senza_file_risponde_200_vuoto(client):
    """Lavoro non ancora partito: non è un errore, è un registro vuoto."""
    client.post("/api/sessions", json=BODY)
    r = client.get(f"/api/sessions/{SID}/log")
    assert r.status_code == 200
    assert r.json() == {"engine": "metashape", "fase": None, "righe": [], "prossimo": 0}


def test_log_di_sessione_sconosciuta_404(client):
    r = client.get("/api/sessions/00000000-0000-4000-8000-000000000000/log")
    assert r.status_code == 404


def test_log_con_riga_incompleta_non_la_ritorna(client, storage):
    """Se l'ultima riga non ha newline (writer mid-line), non la ritorna finché non è completa.
    Questo testa il contratto della docstring: righe a metà non arrivano spezzate al client."""
    client.post("/api/sessions", json=BODY)
    log = storage.metashape_dir(SID) / "log.txt"
    log.write_text("INFO uno\nINFO incompleta")  # no trailing newline
    primo = client.get(f"/api/sessions/{SID}/log").json()
    assert primo["righe"] == ["INFO uno"]
    assert primo["prossimo"] == len("INFO uno\n")

    # Completa la riga aggiungendo il newline e il resto
    log.write_text("INFO uno\nINFO incompleta ora completa\n")
    secondo = client.get(f"/api/sessions/{SID}/log", params={"da": primo["prossimo"]}).json()
    assert secondo["righe"] == ["INFO incompleta ora completa"]


def test_nuvola_ply_servita_e_confinata(client, storage):
    """La nuvola si serve col nome di qualunque motore, ma mai da fuori la sessione."""
    client.post("/api/sessions", json=BODY)
    r = client.get(f"/api/sessions/{SID}/pointcloud.ply")
    assert r.status_code == 404
    (storage.metashape_dir(SID) / "pointcloud.ply").write_bytes(b"ply finto")
    r = client.get(f"/api/sessions/{SID}/pointcloud.ply")
    assert r.status_code == 200 and r.content == b"ply finto"
    # un outputs.pointCloud che punta FUORI dalla sessione non deve essere servito
    (storage.metashape_dir(SID) / "pointcloud.ply").unlink()
    storage.update(SID, outputs={"pointCloud": "/etc/hosts"})
    assert client.get(f"/api/sessions/{SID}/pointcloud.ply").status_code == 404


# ---- la scatola nera del volo

def test_il_registro_del_volo_arriva_nella_cartella_della_sessione(client, storage):
    client.post("/api/sessions", json=BODY)
    csv = b"ms;tipo;fase\n0;avvio;\n1000;stato;IN_VOLO\n"
    r = client.put(f"/api/sessions/{SID}/registri/volo-20260921-101500.csv", content=csv, headers={"Content-Type": "text/csv"})
    assert r.status_code == 200 and r.json() == {"nome": "volo-20260921-101500.csv", "byte": len(csv)}
    from pathlib import Path
    assert (Path(storage.status(SID)["directory"]) / "registri" / "volo-20260921-101500.csv").read_bytes() == csv
    assert client.get(f"/api/sessions/{SID}/registri").json() == [{"nome": "volo-20260921-101500.csv", "byte": len(csv)}]
    # non è una foto: il conto delle foto della sessione non cambia
    assert client.get(f"/api/sessions/{SID}").json()["photoCount"] == 0


def test_un_registro_con_un_nome_strano_non_si_scrive(client):
    client.post("/api/sessions", json=BODY)
    for nome in ("../session.json", "volo.csv", "volo-20260921-101500.csv.exe", "foto.jpg"):
        assert client.put(f"/api/sessions/{SID}/registri/{nome}", content=b"x").status_code in (400, 404, 405)
    assert client.put("/api/sessions/nope/registri/volo-20260921-101500.csv", content=b"x").status_code == 404
