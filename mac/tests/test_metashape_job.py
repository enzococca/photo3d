import io
import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from photo3d_server import metashape_job as job

METASHAPE_PY = Path("/Applications/MetashapePro.app/Contents/Frameworks/Python.framework/Versions/3.9/bin/python3.9")


class FakePointCloud:
    def __init__(self, log):
        self.log = log

    def setConfidenceFilter(self, lo, hi): self.log.append(("setConfidenceFilter", {"lo": lo, "hi": hi}))
    def removePoints(self, classes): self.log.append(("removePoints", {"n_classes": len(classes)}))
    def resetFilters(self): self.log.append(("resetFilters", {}))
    def compactPoints(self): self.log.append(("compactPoints", {}))


class FakeChunk:
    def __init__(self, log):
        self.log = log
        self.cameras = []
        self.model = SimpleNamespace(faces=[0] * 12345,
                                     removeComponents=lambda size: log.append(("removeComponents", {"size": size})))
        self.point_cloud = FakePointCloud(log)

    def _rec(self, name, kwargs):
        self.log.append((name, kwargs))
        cb = kwargs.get("progress")
        if cb:
            cb(0.0)
            cb(50.0)
            cb(100.0)

    def addPhotos(self, filenames, **kw):
        import os
        self.cameras = [SimpleNamespace(transform=object(),
                                        label=os.path.basename(f).rsplit(".", 1)[0])
                        for f in filenames]
        self._rec("addPhotos", {"filenames": filenames, **kw})

    def matchPhotos(self, **kw): self._rec("matchPhotos", kw)
    def alignCameras(self, **kw): self._rec("alignCameras", kw)
    def buildDepthMaps(self, **kw): self._rec("buildDepthMaps", kw)
    def buildModel(self, **kw): self._rec("buildModel", kw)
    def buildUV(self, **kw): self._rec("buildUV", kw)
    def buildTexture(self, **kw): self._rec("buildTexture", kw)
    def exportModel(self, **kw): self._rec("exportModel", kw)
    def generateMasks(self, **kw): self._rec("generateMasks", kw)
    def buildPointCloud(self, **kw): self._rec("buildPointCloud", kw)
    def exportPointCloud(self, **kw): self._rec("exportPointCloud", kw)


class FakeDocument:
    def __init__(self, log):
        self.log = log
        self.path = None

    def save(self, path=None, **kw):
        self.path = path or self.path
        self.log.append(("save", {"path": self.path}))

    def addChunk(self):
        return FakeChunk(self.log)


def fake_metashape(log):
    ms = SimpleNamespace()
    ms.Document = lambda: FakeDocument(log)
    ms.app = SimpleNamespace(enumGPUDevices=lambda: [1], gpu_mask=0, version="2.1.3")
    for name in ["MildFiltering", "DepthMapsData", "Arbitrary", "LowFaceCount", "MediumFaceCount", "HighFaceCount",
                 "GenericMapping", "MosaicBlending", "ModelFormatOBJ", "ImageFormatJPEG",
                 "MaskingModeFile", "MaskOperationReplacement", "PointCloudData", "PointCloudFormatPLY",
                 "EnabledInterpolation", "DisabledInterpolation", "CircularTarget12bit"]:
        setattr(ms, name, name)
    return ms


@pytest.fixture
def session_dir(tmp_path):
    (tmp_path / "photos").mkdir()
    for n in (2, 1, 3):
        (tmp_path / "photos" / f"IMG_000{n}.jpg").write_bytes(b"x")
    (tmp_path / "photos" / "note.txt").write_text("ignora")
    return tmp_path


def test_parse_args_prefers_env():
    assert job.parse_args(["--session-dir", "/a", "--preset", "high"], {"PHOTO3D_SESSION_DIR": "/e", "PHOTO3D_PRESET": "preview"}) == ("/e", "preview")


def test_parse_args_fallback_to_argv():
    assert job.parse_args(["--session-dir", "/a", "--preset", "high"], {}) == ("/a", "high")


def test_parse_args_missing_session_raises():
    with pytest.raises(SystemExit):
        job.parse_args([], {})


def test_find_photos_sorted_only_jpeg(session_dir):
    names = [os.path.basename(p) for p in job.find_photos(str(session_dir))]
    assert names == ["IMG_0001.jpg", "IMG_0002.jpg", "IMG_0003.jpg"]


def test_progress_prints_throttled():
    out = io.StringIO()
    p = job.Progress("matchPhotos", out=out, min_interval=0.0)
    p(0.0); p(0.4); p(1.0); p(100.0)
    lines = [l for l in out.getvalue().splitlines() if l]
    assert lines == ["PROGRESS matchPhotos 0.0", "PROGRESS matchPhotos 1.0", "PROGRESS matchPhotos 100.0"]


def test_run_pipeline_order_and_preset(session_dir):
    log = []
    out = io.StringIO()
    result = job.run(str(session_dir), "preview", fake_metashape(log), out=out)
    names = [n for n, _ in log if n != "save"]
    assert names == ["addPhotos", "matchPhotos", "alignCameras", "buildDepthMaps",
                     "buildPointCloud", "setConfidenceFilter", "removePoints", "resetFilters", "compactPoints",
                     "exportPointCloud", "buildModel", "removeComponents", "buildUV", "buildTexture", "exportModel"]
    kwargs = dict(log)
    assert kwargs["buildPointCloud"]["point_confidence"] is True
    assert kwargs["exportPointCloud"]["format"] == "PointCloudFormatPLY"
    assert kwargs["matchPhotos"]["filter_mask"] is False
    assert kwargs["matchPhotos"]["downscale"] == 4
    assert kwargs["buildDepthMaps"]["downscale"] == 8
    assert kwargs["buildModel"]["face_count"] == "LowFaceCount"
    assert kwargs["buildModel"]["source_data"] == "PointCloudData"   # mesh dalla nuvola ripulita
    assert kwargs["buildModel"]["interpolation"] == "EnabledInterpolation"  # senza maschere: default
    assert kwargs["setConfidenceFilter"] == {"lo": 0, "hi": 1}       # via i punti con confidenza < 2
    assert kwargs["removeComponents"]["size"] == max(1000, 12345 // 10)
    assert kwargs["buildTexture"]["texture_size"] == 2048
    assert kwargs["exportModel"]["format"] == "ModelFormatOBJ"
    assert kwargs["exportModel"]["path"].endswith("metashape/model.obj")
    assert log[0] == ("save", {"path": str(session_dir / "metashape" / "project.psx")})
    assert result["stats"] == {"camerasTotal": 3, "camerasAligned": 3, "faces": 12345, "masked": False}
    assert result["outputs"]["model"].endswith("model.obj")
    assert result["outputs"]["pointCloud"].endswith("pointcloud.ply")
    saved = json.loads((session_dir / "metashape" / "result.json").read_text())
    assert saved == result
    assert "PROGRESS buildTexture 100.0" in out.getvalue()


def test_run_fails_when_too_few_aligned(session_dir):
    log = []
    ms = fake_metashape(log)

    class NoAlignChunk(FakeChunk):
        def addPhotos(self, filenames, **kw):
            self.cameras = [SimpleNamespace(transform=None) for _ in filenames]
            self._rec("addPhotos", {"filenames": filenames, **kw})

    class Doc(FakeDocument):
        def addChunk(self):
            return NoAlignChunk(self.log)

    ms.Document = lambda: Doc(log)
    with pytest.raises(RuntimeError, match="allineate"):
        job.run(str(session_dir), "medium", ms, out=io.StringIO())


def test_run_without_photos_raises(tmp_path):
    (tmp_path / "photos").mkdir()
    with pytest.raises(RuntimeError, match="Nessuna foto"):
        job.run(str(tmp_path), "medium", fake_metashape([]), out=io.StringIO())


def test_unknown_preset_raises(session_dir):
    with pytest.raises(ValueError):
        job.run(str(session_dir), "ultra", fake_metashape([]), out=io.StringIO())


@pytest.mark.skipif(not METASHAPE_PY.exists(), reason="Python 3.9 di Metashape non presente")
def test_script_compiles_with_metashape_python39():
    subprocess.run([str(METASHAPE_PY), "-m", "py_compile", job.__file__], check=True)


def test_masked_sessions_disable_interpolation(session_dir):
    """Con le maschere l'oggetto è isolato: l'interpolazione chiuderebbe i fori veri
    (l'anello del frammento) con membrane di colore preso dallo sfondo."""
    (session_dir / "masks").mkdir(exist_ok=True)
    (session_dir / "masks" / "IMG_0001.png").write_bytes(b"\x89PNG")
    log = []
    job.run(str(session_dir), "medium", fake_metashape(log), out=io.StringIO())
    assert dict(log)["buildModel"]["interpolation"] == "DisabledInterpolation"


def test_masks_never_filter_matching(session_dir):
    """Le maschere ritagliano la ricostruzione, non il matching: filtrarlo azzera l'allineamento."""
    (session_dir / "masks").mkdir()
    (session_dir / "masks" / "IMG_0001.png").write_bytes(b"\x89PNG")
    log = []
    job.run(str(session_dir), "medium", fake_metashape(log), out=io.StringIO())
    assert dict(log)["matchPhotos"]["filter_mask"] is False
    assert "generateMasks" in [n for n, _ in log]


def test_fails_when_too_few_cameras_align(session_dir):
    log = []
    ms = fake_metashape(log)

    class FewChunk(FakeChunk):
        def addPhotos(self, filenames, **kw):
            # 3 camere su 20: sopra il minimo assoluto ma sotto la frazione richiesta
            self.cameras = [SimpleNamespace(transform=(object() if i < 3 else None)) for i in range(20)]
            self._rec("addPhotos", {"filenames": filenames, **kw})

    class Doc(FakeDocument):
        def addChunk(self):
            return FewChunk(self.log)

    ms.Document = lambda: Doc(log)
    with pytest.raises(RuntimeError, match="ne servono almeno"):
        job.run(str(session_dir), "medium", ms, out=io.StringIO())


def test_masks_applied_when_present(session_dir):
    (session_dir / "masks").mkdir()
    (session_dir / "masks" / "IMG_0001.png").write_bytes(b"\x89PNG")
    log = []
    job.run(str(session_dir), "medium", fake_metashape(log), out=io.StringIO())
    names = [n for n, _ in log]
    assert "generateMasks" in names


class FakeVector(list):
    def __init__(self, v): super().__init__(v)
    def __sub__(self, o): return FakeVector([a - b for a, b in zip(self, o)])
    def norm(self): return sum(a * a for a in self) ** 0.5


def scaled_fake(log, pick_distance=2.0):
    """Metashape finto con camera/modello per la scala: i due pickPoint distano pick_distance."""
    ms = fake_metashape(log)
    ms.Vector = FakeVector
    ms.Matrix = lambda rows: ("MATRIX", tuple(tuple(r) for r in rows))
    return ms


def test_scale_tap_applies_factor(session_dir):
    (session_dir / "scale.json").write_text(json.dumps(
        {"method": "tap", "photo": "IMG_0001", "a": [10, 20], "b": [400, 20], "lengthMM": 130}))
    log = []
    ms = fake_metashape(log)
    ms.Vector = FakeVector

    class Cam:
        label = "IMG_0001"
        center = FakeVector([0, 0, 0])
        def unproject(self, v): self_ = v; return FakeVector([1, 0, 0])

    picked = [FakeVector([0, 0, 0]), FakeVector([0.5, 0, 0])]   # distanza interna 0.5

    class Doc(FakeDocument):
        def addChunk(self):
            c = FakeChunk(self.log)
            c.transform = SimpleNamespace(matrix=SimpleNamespace(scale=lambda: 2.0))  # world = 2x interno
            c.model = SimpleNamespace(faces=[0] * 9,
                                      removeComponents=lambda size: None,
                                      pickPoint=lambda o, t: picked.pop(0))
            base = c.addPhotos
            def add(filenames, **kw):
                base(filenames, **kw)
                c.cameras = [Cam()] + [SimpleNamespace(transform=object(), label=f"X{i}") for i in range(2)]
                for cam in c.cameras: cam.transform = object()
            c.addPhotos = add
            return c

    ms.Document = lambda: Doc(log)
    captured = {}

    class Mat:
        def __init__(self, rows):
            self.rows = rows
            captured.setdefault("scale_matrix", rows)

        def __mul__(self, other):
            captured["applied"] = True
            return self

    ms.Matrix = Mat
    res = job.run(str(session_dir), "medium", ms, out=io.StringIO())
    # distanza world = 0.5 * 2.0 = 1.0 ; fattore = 0.130 m / 1.0
    assert abs(res["scale"]["factor"] - 0.130) < 1e-9
    assert res["scale"]["method"] == "tap"
    assert captured["scale_matrix"][0][0] == res["scale"]["factor"]
    assert captured.get("applied") is True


def test_scale_targets_uses_detect_markers(session_dir):
    (session_dir / "scale.json").write_text(json.dumps({"method": "targets", "targetDistanceMM": 250}))
    log = []
    ms = fake_metashape(log)

    class Marker:
        def __init__(self, label): self.label = label

    class Bar:
        def __init__(self): self.reference = SimpleNamespace(distance=None)

    class Doc(FakeDocument):
        def addChunk(self):
            c = FakeChunk(self.log)
            c.markers = []
            def detect(**kw):
                c.log.append(("detectMarkers", kw))
                c.markers = [Marker("target 1"), Marker("target 2")]
            c.detectMarkers = detect
            bars = []
            def add_bar(m1, m2):
                c.log.append(("addScalebar", {"m1": m1.label, "m2": m2.label}))
                b = Bar(); bars.append(b); return b
            c.addScalebar = add_bar
            c.updateTransform = lambda: c.log.append(("updateTransform", {}))
            c.bars = bars
            return c

    ms.Document = lambda: Doc(log)
    res = job.run(str(session_dir), "medium", ms, out=io.StringIO())
    names = [n for n, _ in log]
    assert "detectMarkers" in names and "addScalebar" in names and "updateTransform" in names
    assert res["scale"]["method"] == "targets" and res["scale"]["lengthMM"] == 250


def test_no_scale_json_means_unscaled(session_dir):
    log = []
    res = job.run(str(session_dir), "medium", fake_metashape(log), out=io.StringIO())
    assert res.get("scale") is None


def merged_session(session_dir, method="masked"):
    (session_dir / "masks").mkdir(exist_ok=True)
    for stem in ("a_IMG_0001", "a_IMG_0002", "b_IMG_0001"):
        (session_dir / "photos" / f"{stem}.jpg").write_bytes(b"x")
        (session_dir / "masks" / f"{stem}.png").write_bytes(b"\x89PNG")
    for junk in (session_dir / "photos").glob("IMG_*.jpg"):
        junk.unlink()
    (session_dir / "merge.json").write_text(json.dumps({"method": method, "groups": {"a": "S1", "b": "S2"}}))


def test_merge_masked_forces_mask_filter_in_matching(session_dir):
    merged_session(session_dir)
    log = []
    job.run(str(session_dir), "medium", fake_metashape(log), out=io.StringIO())
    kwargs = dict(log)
    assert kwargs["matchPhotos"]["filter_mask"] is True    # unica eccezione alla regola
    # ricetta vaso_pipeline2: piena risoluzione e track illimitati, qualunque sia il preset
    assert kwargs["matchPhotos"]["downscale"] == 1
    assert kwargs["matchPhotos"]["guided_matching"] is True
    assert kwargs["matchPhotos"]["tiepoint_limit"] == 0
    assert kwargs["matchPhotos"]["mask_tiepoints"] is True
    assert "generateMasks" in [n for n, _ in log]


def test_merge_masked_fails_without_bridge_tracks(session_dir):
    """Tutte le camere allineate ma nessun track visto da entrambi i gruppi: fermarsi."""
    merged_session(session_dir)
    log = []
    ms = fake_metashape(log)

    class Proj:
        def __init__(self, track_id): self.track_id = track_id

    class IslandChunk(FakeChunk):
        def alignCameras(self, **kw):
            super().alignCameras(**kw)
            # ogni gruppo vede solo track propri (nessun ponte)
            per_cam = {}
            for i, cam in enumerate(self.cameras):
                base = 1000 if cam.label.startswith("b_") else 0
                per_cam[id(cam)] = [Proj(base + i), Proj(base + i + 1)]

            class ProjMap:  # l'API vera indicizza per camera; il fake non e' hashabile
                def __getitem__(_s, cam): return per_cam[id(cam)]

            from types import SimpleNamespace as NS
            self.tie_points = NS(projections=ProjMap())

    class Doc(FakeDocument):
        def addChunk(self):
            return IslandChunk(self.log)

    ms.Document = lambda: Doc(log)
    with pytest.raises(RuntimeError, match="in comune"):
        job.run(str(session_dir), "medium", ms, out=io.StringIO())


def test_merge_masked_fails_if_one_group_does_not_align(session_dir):
    merged_session(session_dir)
    log = []
    ms = fake_metashape(log)

    class HalfChunk(FakeChunk):
        def addPhotos(self, filenames, **kw):
            self.cameras = []
            for f in filenames:
                import os
                stem = os.path.basename(f).rsplit(".", 1)[0]
                cam = SimpleNamespace(label=stem, transform=None if stem.startswith("b_") else object())
                self.cameras.append(cam)
            self._rec("addPhotos", {"filenames": filenames, **kw})

    class Doc(FakeDocument):
        def addChunk(self):
            return HalfChunk(self.log)

    ms.Document = lambda: Doc(log)
    with pytest.raises(RuntimeError, match="gruppo"):
        job.run(str(session_dir), "medium", ms, out=io.StringIO())


def test_merge_chunks_method_uses_align_and_merge(session_dir):
    merged_session(session_dir, method="chunks")
    log = []
    ms = fake_metashape(log)

    class Doc(FakeDocument):
        def __init__(self, log_):
            super().__init__(log_)
            self.chunks = []
            self.chunk = None

        def addChunk(self):
            c = FakeChunk(self.log)
            self.chunks.append(c)
            self.chunk = c
            return c

        def alignChunks(self, **kw): self.log.append(("alignChunks", kw))
        def mergeChunks(self, **kw):
            self.log.append(("mergeChunks", kw))
            merged = FakeChunk(self.log)
            merged.label = "Merged Chunk"
            self.chunks.append(merged)
            self.chunk = merged

    ms.Document = lambda: Doc(log)
    job.run(str(session_dir), "medium", ms, out=io.StringIO())
    names = [n for n, _ in log]
    assert "alignChunks" in names and "mergeChunks" in names
    match_calls = [kw for n, kw in log if n == "matchPhotos"]
    assert len(match_calls) == 4                           # per gruppo: contesto + solo-oggetto
    assert match_calls[0]["filter_mask"] is False          # pose dal contesto
    assert match_calls[1]["filter_mask"] is True           # punti dall'oggetto, camere ferme
    assert match_calls[1]["reset_matches"] is True
    assert match_calls[1]["tiepoint_limit"] == 0
    assert names.index("buildDepthMaps") > names.index("mergeChunks")


# ---- DEM e ortofoto: solo per i rilievi dall'alto

class ChunkGeoriferito(FakeChunk):
    """Come il finto normale, ma le camere hanno le coordinate, come le foto di un drone."""

    def addPhotos(self, filenames, **kw):
        super().addPhotos(filenames, **kw)
        for c in self.cameras:
            c.reference = SimpleNamespace(location=(35.8, 36.9, 250.0))

    def buildDem(self, **kw): self._rec("buildDem", kw)
    def exportRaster(self, **kw): self._rec("exportRaster", kw)
    def buildOrthomosaic(self, **kw): self._rec("buildOrthomosaic", kw)


def test_senza_coordinate_niente_dem():
    """Un vaso sul tavolo non ha un modello del terreno: non si spreca tempo."""
    log = []
    chunk = FakeChunk(log)
    chunk.cameras = [SimpleNamespace(transform=object(), label="IMG_0001")]
    assert job.is_georeferenced(chunk) is False
    out = io.StringIO()
    assert job.build_rasters(chunk, fake_metashape(log), "/tmp/x", out, lambda s: None) == {}
    assert "niente DEM" in out.getvalue()
    assert not [n for n, _ in log if n in ("buildDem", "buildOrthomosaic")]


def test_con_le_coordinate_escono_dem_e_ortofoto(tmp_path):
    log = []
    chunk = ChunkGeoriferito(log)
    chunk.addPhotos([str(tmp_path / "DJI_0001.JPG")])
    assert job.is_georeferenced(chunk) is True
    ms = fake_metashape(log)
    for nome in ("ElevationData", "OrthomosaicData", "ImageFormatTIFF"):
        setattr(ms, nome, nome)
    fuori = job.build_rasters(chunk, ms, str(tmp_path), io.StringIO(), lambda s: (lambda pct: None))
    assert fuori == {"dem": str(tmp_path / "dem.tif"), "orthophoto": str(tmp_path / "orthophoto.tif")}
    fatti = [n for n, _ in log]
    assert fatti.count("buildDem") == 1 and fatti.count("buildOrthomosaic") == 1
    assert fatti.count("exportRaster") == 2
    sorgenti = [kw.get("source_data") for n, kw in log if n == "exportRaster"]
    assert sorgenti == ["ElevationData", "OrthomosaicData"]


def test_se_il_dem_fallisce_il_modello_resta_buono(tmp_path):
    """Il DEM è un di più: se salta, il lavoro fatto non si butta."""
    log = []
    chunk = ChunkGeoriferito(log)
    chunk.addPhotos([str(tmp_path / "DJI_0001.JPG")])

    def esplode(**kw):
        raise RuntimeError("memoria finita")

    chunk.buildDem = esplode
    ms = fake_metashape(log)
    for nome in ("ElevationData", "OrthomosaicData", "ImageFormatTIFF"):
        setattr(ms, nome, nome)
    out = io.StringIO()
    fuori = job.build_rasters(chunk, ms, str(tmp_path), out, lambda s: (lambda pct: None))
    assert "dem" not in fuori and fuori["orthophoto"].endswith("orthophoto.tif")
    assert "DEM non riuscito: memoria finita" in out.getvalue()


# ------------------------------------------------------------------ i GCP dai target codificati

class _Riferimento:
    def __init__(self): self.location, self.enabled = None, True


class _Marker:
    def __init__(self, label, position=None):
        self.label, self.reference, self.position = label, _Riferimento(), position or FakeVector([0.0, 0.0, 0.0])
        self.reference.enabled = False


def _chunk_con_target(log, etichette, foto_col_gps=True):
    c = FakeChunk(log)
    c.markers = []
    c.cameras = [SimpleNamespace(reference=SimpleNamespace(location=(36.9, 35.8, 400.0) if foto_col_gps else None, enabled=True))
                 for _ in range(4)]
    c.crs, c.camera_crs, c.marker_crs = "WGS84", None, None
    def detect(**kw):
        log.append(("detectMarkers", kw))
        c.markers = [_Marker(e) for e in etichette]
    c.detectMarkers = detect
    c.updateTransform = lambda: log.append(("updateTransform", {}))
    c.optimizeCameras = lambda **kw: log.append(("optimizeCameras", kw))
    return c


def _ms_con_vettori(log):
    ms = fake_metashape(log)
    ms.Vector = FakeVector
    ms.CoordinateSystem = lambda nome: "CRS(%s)" % nome
    return ms


def _target_list(cartella, codici):
    (cartella / "target_list.json").write_text(json.dumps({"crs": "EPSG:32637", "targets": [
        {"codice": k, "nome": "T%d" % k, "est": 315000.0 + k, "nord": 3966000.0 + k, "quota": 310.0 + k} for k in codici]}))


def test_senza_il_file_dei_target_non_si_tocca_niente(session_dir):
    log = []
    assert job.apply_targets(_chunk_con_target(log, []), FakeDocument(log), _ms_con_vettori(log), str(session_dir), io.StringIO()) is None
    assert log == []


def test_i_target_riconosciuti_diventano_gcp_per_numero(session_dir):
    _target_list(session_dir, [1, 2, 3, 4, 9])
    log, out = [], io.StringIO()
    chunk = _chunk_con_target(log, ["target 1", "target 2", "target 3", "target 4", "target 77"])
    info = job.apply_targets(chunk, FakeDocument(log), _ms_con_vettori(log), str(session_dir), out)
    assert info["matched"] == [1, 2, 3, 4] and info["missing"] == [9] and info["used"] is True
    primo = chunk.markers[0]
    assert list(primo.reference.location) == [315001.0, 3966001.0, 311.0] and primo.reference.enabled
    assert primo.label == "T1 (target 1)"
    assert chunk.markers[4].reference.enabled is False           # il 77 nessuno l'ha misurato: non è un GCP
    # il progetto passa in UTM, ma il GPS delle foto resta letto come gradi — e non tira più
    assert chunk.crs == "CRS(EPSG::32637)" and chunk.camera_crs == "WGS84" and chunk.marker_crs == "CRS(EPSG::32637)"
    assert all(cam.reference.enabled is False for cam in chunk.cameras)
    nomi = [n for n, _ in log]
    assert nomi.index("detectMarkers") < nomi.index("updateTransform") < nomi.index("optimizeCameras")
    assert "4 abbinati" in out.getvalue() and "mancano: 9" in out.getvalue()


def test_con_meno_di_tre_target_restano_le_coordinate_del_gps(session_dir):
    _target_list(session_dir, [1, 2, 3])
    log, out = [], io.StringIO()
    chunk = _chunk_con_target(log, ["target 1", "target 2"])
    info = job.apply_targets(chunk, FakeDocument(log), _ms_con_vettori(log), str(session_dir), out)
    assert info["used"] is False and info["matched"] == [1, 2]
    assert chunk.crs == "WGS84" and all(cam.reference.enabled for cam in chunk.cameras)
    assert not any(m.reference.enabled for m in chunk.markers)
    assert "updateTransform" not in [n for n, _ in log]


def test_i_target_si_cercano_prima_della_nuvola_densa(session_dir):
    _target_list(session_dir, [1, 2, 3])
    log = []
    ms = _ms_con_vettori(log)

    class Doc(FakeDocument):
        def addChunk(self):
            return _chunk_con_target(self.log, ["target 1", "target 2", "target 3"])

    ms.Document = lambda: Doc(log)
    res = job.run(str(session_dir), "medium", ms, out=io.StringIO())
    nomi = [n for n, _ in log]
    assert nomi.index("alignCameras") < nomi.index("detectMarkers") < nomi.index("buildDepthMaps")
    assert res["targets"]["matched"] == [1, 2, 3]


def test_un_target_list_rotto_non_ferma_l_elaborazione(session_dir):
    (session_dir / "target_list.json").write_text("{non è json")
    log, out = [], io.StringIO()
    assert job.apply_targets(_chunk_con_target(log, []), FakeDocument(log), _ms_con_vettori(log), str(session_dir), out) is None
    assert "target non applicati" in out.getvalue()


# ------------------------------------------------------------------ i GCP a mano, con foto che hanno il GPS

def _chunk_per_gcp(log, foto_col_gps):
    c = FakeChunk(log)
    c.markers = []
    class Camera:                        # le proiezioni dei marker usano la camera come chiave
        def __init__(self, k):
            self.label = "IMG_000%d" % k
            self.reference = SimpleNamespace(location=(36.9, 35.8, 400.0) if foto_col_gps else None, enabled=foto_col_gps)
    c.cameras = [Camera(k) for k in range(1, 5)]
    c.crs, c.camera_crs, c.marker_crs = "WGS84", None, None
    def add_marker():
        m = SimpleNamespace(label="", reference=SimpleNamespace(location=None, enabled=False), projections={})
        c.markers.append(m)
        return m
    c.addMarker = add_marker
    c.updateTransform = lambda: log.append(("updateTransform", {"crs": c.crs, "camera_crs": c.camera_crs}))
    return c


def _ms_per_gcp(log):
    ms = _ms_con_vettori(log)
    ms.Marker = SimpleNamespace(Projection=lambda punto, fissato: ("proiezione", list(punto), fissato))
    return ms


def _gcp_list(cartella, quanti):
    righe = ["EPSG:32637"] + ["%d %d %d 100 200 IMG_000%d.jpg" % (315000 + k, 3966000 + k, 310 + k, k) for k in range(1, quanti + 1)]
    (cartella / "gcp_list.txt").write_text("\n".join(righe) + "\n")


def test_coi_gcp_a_mano_il_gps_delle_foto_resta_in_gradi_e_si_mette_da_parte(session_dir):
    """Il difetto: cambiando solo il sistema del progetto, lat e lon delle foto venivano letti come
    metri UTM — un punto a migliaia di chilometri dai GCP, con centinaia di foto a tirare da quella parte."""
    _gcp_list(session_dir, 3)
    log, out = [], io.StringIO()
    chunk = _chunk_per_gcp(log, foto_col_gps=True)
    info = job.apply_gcp(chunk, FakeDocument(log), _ms_per_gcp(log), str(session_dir), out)
    assert info["markers"] == 3 and info["gpsSetAside"] == 4
    # quando si aggiorna la trasformazione le camere sono già dichiarate nel LORO sistema
    assert ("updateTransform", {"crs": "CRS(EPSG::32637)", "camera_crs": "WGS84"}) in log
    assert chunk.marker_crs == "CRS(EPSG::32637)"
    assert all(cam.reference.enabled is False for cam in chunk.cameras)
    assert "GPS di 4 foto messo da parte" in out.getvalue()


def test_con_due_soli_gcp_il_gps_resta_ma_nel_suo_sistema(session_dir):
    _gcp_list(session_dir, 2)
    log = []
    chunk = _chunk_per_gcp(log, foto_col_gps=True)
    info = job.apply_gcp(chunk, FakeDocument(log), _ms_per_gcp(log), str(session_dir), io.StringIO())
    assert "gpsSetAside" not in info and all(cam.reference.enabled for cam in chunk.cameras)
    assert chunk.camera_crs == "WGS84" and chunk.crs == "CRS(EPSG::32637)"


def test_senza_gps_nelle_foto_i_gcp_a_mano_funzionano_come_prima(session_dir):
    _gcp_list(session_dir, 3)
    log = []
    chunk = _chunk_per_gcp(log, foto_col_gps=False)
    info = job.apply_gcp(chunk, FakeDocument(log), _ms_per_gcp(log), str(session_dir), io.StringIO())
    assert info == {"markers": 3, "crs": "EPSG:32637"}           # la risposta di sempre
    assert chunk.crs == "CRS(EPSG::32637)" and chunk.camera_crs is None      # niente da proteggere


def test_dopo_i_target_i_gcp_a_mano_non_scambiano_il_sistema_delle_camere(session_dir):
    _target_list(session_dir, [1, 2, 3])
    _gcp_list(session_dir, 3)
    log = []
    chunk = _chunk_per_gcp(log, foto_col_gps=True)
    def detect(**kw):
        chunk.markers = [_Marker("target %d" % k) for k in (1, 2, 3)]
    chunk.detectMarkers = detect
    chunk.optimizeCameras = lambda **kw: None
    ms = _ms_per_gcp(log)
    dei_target = job.apply_targets(chunk, FakeDocument(log), ms, str(session_dir), io.StringIO())
    a_mano = job.apply_gcp(chunk, FakeDocument(log), ms, str(session_dir), io.StringIO())
    assert dei_target["used"] is True and a_mano["markers"] == 3          # tutti e due applicati davvero
    # il progetto era già in UTM quando sono arrivati i GCP a mano: le camere restano in gradi
    assert chunk.camera_crs == "WGS84" and chunk.crs == "CRS(EPSG::32637)"
    assert len(chunk.markers) == 6
