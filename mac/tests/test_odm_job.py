import io
import json
import re
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from photo3d_server import odm_job
from photo3d_server.api import create_app
from photo3d_server.config import Settings
from photo3d_server.queue import ProcessingQueue
from photo3d_server.storage import SessionStorage

SID = "11111111-2222-4333-8444-555555555555"


def make_session(tmp_path):
    d = tmp_path / "sessione"
    (d / "photos").mkdir(parents=True)
    (d / "masks").mkdir()
    (d / "photos" / "IMG_0001.jpg").write_bytes(b"foto")
    (d / "photos" / "._IMG_0002.jpg").write_bytes(b"junk appledouble")
    (d / "masks" / "IMG_0001.png").write_bytes(b"maschera")
    (d / "gcp_list.txt").write_text("EPSG:32633\n100 200 300 10 20 IMG_0001.jpg\n")
    (d / "session.json").write_text(json.dumps(
        {"useMasks": True, "objectPoint": {"x": 0.5, "y": 0.5}}))
    return d


def make_zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("odm_texturing/odm_textured_model_geo.obj",
                   "mtllib odm_textured_model_geo.mtl\nv 0 0 0\nf 1 1 1\nf 1 1 1\n")
        z.writestr("odm_texturing/odm_textured_model_geo.mtl", "newmtl m\nmap_Kd texture_0000.png\n")
        from PIL import Image
        png = io.BytesIO()
        Image.new("RGB", (4, 4), (180, 40, 20)).save(png, "PNG")
        z.writestr("odm_texturing/texture_0000.png", png.getvalue())
        z.writestr("odm_filterpoints/point_cloud.ply", "ply\nend_header\n")
    return buf.getvalue()


class FakeNode:
    """NodeODM finto: registra gli upload e consegna un all.zip plausibile."""

    def __init__(self):
        self.uploads = []
        self.committed = False
        self.polls = 0

    def http(self, method, url, data=None, headers=None, timeout=0):
        if "/task/new/init" in url:
            return json.dumps({"uuid": "task-1"}).encode()
        if "/task/new/upload/" in url:
            m = re.search(rb'filename="([^"]+)"', data or b"")
            self.uploads.append(m.group(1).decode())
            return b"{}"
        if "/task/new/commit/" in url:
            self.committed = True
            return b"{}"
        if url.endswith("/info"):
            self.polls += 1
            code = 40 if self.polls >= 2 else 20
            return json.dumps({"status": {"code": code}, "progress": 50.0 * self.polls}).encode()
        if url.endswith("/download/all.zip"):
            return make_zip()
        raise AssertionError("URL inatteso: " + url)


def test_run_odm_end_to_end(tmp_path, monkeypatch, capsys):
    d = make_session(tmp_path)
    node = FakeNode()
    monkeypatch.setattr(odm_job, "_http", node.http)
    monkeypatch.setattr(odm_job, "POLL_SECONDS", 0.0)
    odm_job.run(str(d), "medium", "http://nodo")

    assert node.committed
    assert "IMG_0001.jpg" in node.uploads
    assert "IMG_0001_mask.png" in node.uploads      # maschera SAM2 con la convenzione OpenSfM
    assert "gcp_list.txt" in node.uploads           # topografia
    assert not any(u.startswith("._") for u in node.uploads)

    out_dir = d / "metashape"
    assert (out_dir / "model.obj").is_file()
    assert "mtllib model.mtl" in (out_dir / "model.obj").read_text()
    assert "map_Kd model.jpg" in (out_dir / "model.mtl").read_text()
    assert (out_dir / "model.jpg").is_file()        # texture convertita per il visore
    assert (out_dir / "pointcloud.ply").is_file()
    result = json.loads((out_dir / "result.json").read_text())
    assert result["stats"] == {"camerasTotal": 1, "camerasAligned": 1, "faces": 2,
                               "masked": True, "engine": "odm", "gcp": True}
    printed = capsys.readouterr().out
    assert "PROGRESS odm" in printed and "PROGRESS upload" in printed


def test_run_odm_failure_message(tmp_path, monkeypatch):
    d = make_session(tmp_path)
    node = FakeNode()

    def http(method, url, data=None, headers=None, timeout=0):
        if url.endswith("/info"):
            return json.dumps({"status": {"code": 30, "errorMessage": "Not enough features"}}).encode()
        return node.http(method, url, data, headers, timeout)

    monkeypatch.setattr(odm_job, "_http", http)
    monkeypatch.setattr(odm_job, "POLL_SECONDS", 0.0)
    with pytest.raises(RuntimeError, match="Not enough features"):
        odm_job.run(str(d), "medium", "http://nodo")


def test_queue_dispatches_engine(tmp_path):
    storage = SessionStorage(tmp_path)
    storage.create(SID, "Rilievo", "2026-08-29T10:00:00Z", "medium", engine="odm")
    q = ProcessingQueue(storage, Settings(root=tmp_path))
    argv, env = q.build_command(SID)
    assert argv[1:] == ["-m", "photo3d_server.odm_job"]
    assert env["PHOTO3D_ODM_NODE"].startswith("http")

    storage.create(SID.replace("1", "2"), "Vaso", "2026-08-29T10:00:00Z", "medium")
    argv2, _ = q.build_command(SID.replace("1", "2"))
    assert "odm_job" not in " ".join(argv2)          # default: Metashape


class DummyQueue:
    current = None

    def enqueue(self, session_id):
        pass


@pytest.fixture
def client(tmp_path):
    storage = SessionStorage(tmp_path)
    app = create_app(storage, DummyQueue(), Settings(root=tmp_path))
    return TestClient(app)


def _create(client, engine="odm"):
    return client.post("/api/sessions", json={
        "id": SID, "name": "Muro", "createdAt": "2026-08-29T10:00:00Z",
        "preset": "medium", "engine": engine})


def test_api_engine_persisted_and_validated(client):
    assert _create(client).status_code == 201
    assert client.get(f"/api/sessions/{SID}").json()["engine"] == "odm"
    bad = client.post("/api/sessions", json={
        "id": "22222222-2222-4333-8444-555555555555", "name": "X",
        "createdAt": "2026-08-29T10:00:00Z", "engine": "colmap"})
    assert bad.status_code == 422


def test_api_gcp_roundtrip(client):
    _create(client)
    text = "EPSG:32633\n100 200 300 10 20 IMG_0001.jpg\n101 201 301 11 21 IMG_0002.jpg\n"
    r = client.put(f"/api/sessions/{SID}/gcp", content=text)
    assert r.status_code == 200 and r.json()["gcpLines"] == 2
    assert client.get(f"/api/sessions/{SID}/gcp").text == text
    assert client.get(f"/api/sessions/{SID}").json()["gcpLines"] == 2
    r = client.put(f"/api/sessions/{SID}/gcp", content="")
    assert r.json()["gcpLines"] == 0
    assert client.get(f"/api/sessions/{SID}/gcp").status_code == 404


def test_finish_can_switch_engine(client):
    _create(client, engine="metashape")
    client.put(f"/api/sessions/{SID}/photos/IMG_0001.jpg", content=b"foto")
    r = client.post(f"/api/sessions/{SID}/finish",
                    json={"expectedPhotoCount": 1, "engine": "odm"})
    assert r.status_code == 200
    assert client.get(f"/api/sessions/{SID}").json()["engine"] == "odm"
    bad = client.post(f"/api/sessions/{SID}/finish",
                      json={"expectedPhotoCount": 1, "engine": "colmap"})
    assert bad.status_code == 422


def test_odm_skips_masks_without_object_point(tmp_path, monkeypatch):
    """Maschere nate senza tocco (o toggle spento): non vanno mai a ODM."""
    d = make_session(tmp_path)
    (d / "session.json").write_text(json.dumps({"useMasks": True, "objectPoint": None}))
    node = FakeNode()
    monkeypatch.setattr(odm_job, "_http", node.http)
    monkeypatch.setattr(odm_job, "POLL_SECONDS", 0.0)
    odm_job.run(str(d), "medium", "http://nodo")
    assert "IMG_0001.jpg" in node.uploads
    assert not any(u.endswith("_mask.png") for u in node.uploads)


def test_gcp_points_converted_to_raw_pixels(client, tmp_path):
    _create(client, engine="odm")
    from PIL import Image
    import io as _io
    buf = _io.BytesIO()
    Image.new("RGB", (100, 50), (10, 10, 10)).save(buf, "JPEG")
    client.put(f"/api/sessions/{SID}/photos/IMG_0001.jpg", content=buf.getvalue())
    body = {"crs": "EPSG:32633",
            "points": [{"photo": "IMG_0001.jpg", "x": 0.5, "y": 0.5,
                        "east": 100.0, "north": 200.0, "alt": 3.0}]}
    r = client.put(f"/api/sessions/{SID}/gcp-points", json=body)
    assert r.status_code == 200 and r.json()["gcpLines"] == 1
    st = client.get(f"/api/sessions/{SID}").json()
    text = open(st["directory"] + "/gcp_list.txt").read().splitlines()
    assert text[0] == "EPSG:32633"
    e, n, alt, px, py, name = text[1].split()
    from photo3d_server import orient
    expected = orient.point_to_raw((0.5, 0.5), 1, (100, 50))
    assert (float(px), float(py)) == (float(expected[0]), float(expected[1]))
    assert name == "IMG_0001.jpg"
    assert client.get(f"/api/sessions/{SID}/gcp-points").json()["crs"] == "EPSG:32633"


def test_metashape_applies_gcp_markers(tmp_path):
    from types import SimpleNamespace
    from photo3d_server import metashape_job as job

    (tmp_path / "gcp_list.txt").write_text(
        "EPSG:32633\n100 200 3 50 25 IMG_0001.jpg\n100 200 3 60 30 IMG_0002.jpg\n101 201 4 10 10 IMG_0001.jpg\n")

    class Marker:
        def __init__(self):
            self.projections = {}
            self.reference = SimpleNamespace(location=None, enabled=False)
            self.label = ""

    class Cam:
        def __init__(self, label): self.label = label

    class Chunk:
        def __init__(self):
            self.cameras = [Cam("IMG_0001"), Cam("IMG_0002")]
            self.markers = []
            self.crs = None
            self.updated = False
        def addMarker(self):
            m = Marker(); self.markers.append(m); return m
        def updateTransform(self):
            self.updated = True

    ms = SimpleNamespace(Vector=lambda v: tuple(v),
                         CoordinateSystem=lambda s: s,
                         Marker=SimpleNamespace(Projection=lambda v, pinned: (v, pinned)))
    chunk = Chunk()
    out = io.StringIO()
    info = job.apply_gcp(chunk, SimpleNamespace(save=lambda: None), ms, str(tmp_path), out)
    assert info == {"markers": 2, "crs": "EPSG:32633"}
    assert chunk.updated and chunk.crs == "EPSG::32633"
    assert len(chunk.markers[0].projections) == 2      # stesso punto visto da due foto


def test_token_protects_api(tmp_path):
    storage = SessionStorage(tmp_path)
    app = create_app(storage, DummyQueue(), Settings(root=tmp_path, token="segretissimo"))
    c = TestClient(app)
    assert c.get("/api/health").status_code == 401
    assert c.get("/api/health", headers={"Authorization": "Bearer sbagliato"}).status_code == 401
    assert c.get("/api/health", headers={"Authorization": "Bearer segretissimo"}).status_code == 200
    assert c.get("/api/health", headers={"X-Photo3D-Token": "segretissimo"}).status_code == 200


def test_no_token_keeps_api_open(client):
    assert client.get("/api/health").status_code == 200


# ---- DEM e ortofoto anche con WebODM

def _foto(percorso, con_gps):
    from PIL import Image
    from PIL.TiffImagePlugin import IFDRational
    img = Image.new("RGB", (8, 8), (120, 120, 120))
    if con_gps:
        exif = Image.Exif()
        exif[34853] = {1: "N", 2: (IFDRational(35), IFDRational(49), IFDRational(0)),
                       3: "E", 4: (IFDRational(36), IFDRational(57), IFDRational(0))}
        img.save(percorso, "JPEG", exif=exif)
    else:
        img.save(percorso, "JPEG")


def test_le_foto_del_drone_si_riconoscono_dal_gps(tmp_path):
    cartella = tmp_path / "photos"
    cartella.mkdir()
    _foto(cartella / "IMG_0001.jpg", con_gps=False)
    assert odm_job.foto_georiferite(cartella) is False
    _foto(cartella / "DJI_0002.jpg", con_gps=True)
    assert odm_job.foto_georiferite(cartella) is True
    # una cartella vuota o inesistente non manda niente in errore
    assert odm_job.foto_georiferite(tmp_path / "niente") is False


def test_le_opzioni_del_dem_si_aggiungono_solo_ai_voli():
    nomi = [n for n, _ in odm_job.OPZIONI_RASTER]
    assert nomi == ["dsm", "dtm", "dem-resolution", "orthophoto-resolution"]
    assert all(n not in [x for x, _ in odm_job.COMMON_OPTIONS] for n in nomi)


def test_dem_e_ortofoto_escono_dall_archivio_odm(tmp_path):
    """ODM li mette in odm_dem/ e odm_orthophoto/: qui prendono i nomi che usa tutto il programma."""
    import zipfile
    zip_path = tmp_path / "odm_all.zip"
    out = tmp_path / "metashape"
    out.mkdir()
    with zipfile.ZipFile(zip_path, "w") as z:
        z.writestr("odm_texturing/odm_textured_model_geo.obj", "mtllib odm_textured_model_geo.mtl\nf 1 2 3\n")
        z.writestr("odm_texturing/odm_textured_model_geo.mtl", "newmtl m\n")
        z.writestr("odm_dem/dsm.tif", b"II*\x00dsm")
        z.writestr("odm_dem/dtm.tif", b"II*\x00dtm")
        z.writestr("odm_orthophoto/odm_orthophoto.tif", b"II*\x00orto")
    esito = odm_job.extract_outputs(zip_path, out)
    assert (out / "dem.tif").read_bytes() == b"II*\x00dsm"      # il DSM: la superficie vista dall'alto
    assert (out / "orthophoto.tif").read_bytes() == b"II*\x00orto"
    assert esito["outputs"]["dem"].endswith("dem.tif")
    assert esito["outputs"]["orthophoto"].endswith("orthophoto.tif")


def test_senza_raster_l_archivio_va_bene_lo_stesso(tmp_path):
    import zipfile
    zip_path = tmp_path / "odm_all.zip"
    out = tmp_path / "metashape"
    out.mkdir()
    with zipfile.ZipFile(zip_path, "w") as z:
        z.writestr("odm_texturing/odm_textured_model.obj", "f 1 2 3\n")
    esito = odm_job.extract_outputs(zip_path, out)
    assert "dem" not in esito["outputs"] and "orthophoto" not in esito["outputs"]
    assert esito["outputs"]["model"].endswith("model.obj")
