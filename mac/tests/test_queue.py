import json
from pathlib import Path

from photo3d_server.queue import JOB_SCRIPT, PROGRESS_RE, ProcessingQueue

SID = "0F1B2C3D-0000-4000-8000-000000000001"


def prepare(storage, status="queued"):
    storage.create(SID, "Vaso", "2026-08-28T14:30:12Z", "high", use_masks=False)
    storage.save_photo(SID, "IMG_0001.jpg", [b"x"])
    storage.update(SID, status=status)


def storage_dir_from(env):
    return Path(env["PHOTO3D_SESSION_DIR"])


def script_runner(lines, exit_code=0, result=None):
    calls = []

    def run(argv, env, on_line):
        calls.append((argv, env))
        if result is not None:
            (storage_dir_from(env) / "metashape" / "result.json").write_text(json.dumps(result))
        for line in lines:
            on_line(line)
        return exit_code

    run.calls = calls
    return run


def test_progress_regex():
    m = PROGRESS_RE.search("PROGRESS matchPhotos 42.5")
    assert m.group(1) == "matchPhotos" and float(m.group(2)) == 42.5


def test_progress_regex_reads_lines_swallowed_by_metashape_output():
    """Metashape stampa la sua barra (asterischi) senza newline: la nostra riga si accoda."""
    m = PROGRESS_RE.search("detecting outliers... *PROGRESS buildTexture 3.8")
    assert m and m.group(1) == "buildTexture" and float(m.group(2)) == 3.8


def test_progress_regex_ignores_text_after_the_number():
    assert PROGRESS_RE.search("PROGRESS buildUV 10 altro testo") is None


def test_build_command_uses_env_not_qt_args(storage, settings):
    prepare(storage)
    q = ProcessingQueue(storage, settings, runner=script_runner([]))
    argv, env = q.build_command(SID)
    assert argv == [str(settings.metashape_app), "-r", str(JOB_SCRIPT)]
    assert env["PHOTO3D_SESSION_DIR"] == storage.status(SID)["directory"]
    assert env["PHOTO3D_PRESET"] == "high"
    assert "--session" not in " ".join(argv)


def test_process_success_updates_progress_and_outputs(storage, settings):
    prepare(storage)
    result = {"outputs": {"model": "/x/model.obj"}, "stats": {"faces": 10, "camerasAligned": 1, "camerasTotal": 1}}
    runner = script_runner(["Agisoft Metashape", "PROGRESS matchPhotos 50", "PROGRESS buildModel 99.5"], result=result)
    q = ProcessingQueue(storage, settings, runner=runner)
    q.process(SID)
    st = storage.status(SID)
    assert st["status"] == "done" and st["progress"] == 100.0 and st["stage"] == "done"
    assert st["outputs"] == {"model": "/x/model.obj"} and st["stats"]["faces"] == 10
    log = (storage.metashape_dir(SID) / "log.txt").read_text()
    assert "PROGRESS buildModel 99.5" in log
    assert q.current is None


def test_process_failure_records_log_tail(storage, settings):
    prepare(storage)
    q = ProcessingQueue(storage, settings, runner=script_runner(["riga 1", "Error: out of memory"], exit_code=1))
    q.process(SID)
    st = storage.status(SID)
    assert st["status"] == "failed"
    assert "exit code 1" in st["error"] and "out of memory" in st["error"]


def test_process_runner_exception_marks_failed(storage, settings):
    prepare(storage)

    def boom(argv, env, on_line):
        raise OSError("MetashapePro non trovato")

    q = ProcessingQueue(storage, settings, runner=boom)
    q.process(SID)
    assert storage.status(SID)["status"] == "failed"
    assert "non trovato" in storage.status(SID)["error"]


def test_start_requeues_stale_sessions_and_worker_runs(storage, settings):
    prepare(storage, status="processing")
    runner = script_runner(["PROGRESS export 100"])
    q = ProcessingQueue(storage, settings, runner=runner)
    q.start()
    q.stop()
    assert len(runner.calls) == 1
    assert storage.status(SID)["status"] == "done"


def test_enqueue_processes_in_background(storage, settings):
    prepare(storage, status="uploading")  # non ancora in coda: start() non deve riprenderla
    runner = script_runner([])
    q = ProcessingQueue(storage, settings, runner=runner)
    q.start()
    q.enqueue(SID)
    q.stop()
    assert len(runner.calls) == 1


def test_masks_step_runs_before_metashape(storage, settings):
    storage.create(SID, "Vaso", "2026-08-28T14:30:12Z", "high", use_masks=True,
                   object_point={"x": 0.5, "y": 0.5}, object_photo="IMG_0001.jpg")
    storage.save_photo(SID, "IMG_0001.jpg", [b"x"])
    storage.update(SID, status="queued")
    calls = []

    def fake_masks(session_dir, object_point, object_photo, log):
        calls.append((session_dir, object_point, object_photo))
        log("PROGRESS masks 100")
        return {"covered": 37.5}

    runner = script_runner(["PROGRESS buildModel 100"])
    q = ProcessingQueue(storage, settings, runner=runner, mask_runner=fake_masks)
    q.process(SID)
    st = storage.status(SID)
    assert st["status"] == "done"
    assert calls and calls[0][1] == {"x": 0.5, "y": 0.5} and calls[0][2] == "IMG_0001.jpg"
    assert st["masksCovered"] == 37.5


def test_masks_required_but_unavailable_fails(storage, settings):
    storage.create(SID, "Vaso", "2026-08-28T14:30:12Z", "high", use_masks=True, object_point={"x": 0.5, "y": 0.5})
    storage.save_photo(SID, "IMG_0001.jpg", [b"x"])
    storage.update(SID, status="queued")
    settings.sam_weights = settings.root / "manca.pt"  # non disponibile
    q = ProcessingQueue(storage, settings, runner=script_runner([]))
    q.process(SID)
    st = storage.status(SID)
    assert st["status"] == "failed" and "SAM2" in st["error"]


def test_masks_skipped_when_disabled(storage, settings):
    storage.create(SID, "Vaso", "2026-08-28T14:30:12Z", "high", use_masks=False)
    storage.save_photo(SID, "IMG_0001.jpg", [b"x"])
    storage.update(SID, status="queued")
    called = []
    q = ProcessingQueue(storage, settings, runner=script_runner([]), mask_runner=lambda *a: called.append(1) or {})
    q.process(SID)
    assert called == [] and storage.status(SID)["status"] == "done"


def test_queue_tracks_stage_from_swallowed_progress(storage, settings):
    prepare(storage)
    runner = script_runner([
        "PROGRESS buildUV 100.0",
        "detecting outliers... *PROGRESS buildTexture 3.8",
        "*****?**PROGRESS buildTexture 55.0",
    ])
    q = ProcessingQueue(storage, settings, runner=runner)
    q.process(SID)
    log = (storage.metashape_dir(SID) / "log.txt").read_text()
    assert "buildTexture 55.0" in log
    # dopo il run lo stato è done, ma lo stage intermedio deve essere stato aggiornato:
    # lo verifichiamo intercettando gli update
    stages = []
    orig = storage.update

    def spy(session_id, **fields):
        if "stage" in fields:
            stages.append(fields["stage"])
        return orig(session_id, **fields)

    storage.update = spy
    storage.update(SID, status="queued")
    q.process(SID)
    assert "buildTexture" in stages


def test_masks_reused_when_point_unchanged(storage, settings, tmp_path):
    storage.create(SID, "Vaso", "2026-08-28T14:30:12Z", "high", use_masks=True,
                   object_point={"x": 0.5, "y": 0.5}, object_photo="IMG_0001.jpg")
    storage.save_photo(SID, "IMG_0001.jpg", [b"x"])
    storage.update(SID, status="queued")
    calls = []

    def fake_masks(session_dir, object_point, object_photo, log):
        calls.append(1)
        from pathlib import Path
        (Path(session_dir) / "masks" / "IMG_0001.png").write_bytes(b"\x89PNG")
        return {"covered": 10.0, "masks": {"IMG_0001": 10.0}, "failed": []}

    q = ProcessingQueue(storage, settings, runner=script_runner([]), mask_runner=fake_masks)
    q.process(SID)
    assert calls == [1] and storage.status(SID)["status"] == "done"
    # rilancio identico: le maschere NON vanno rigenerate
    storage.update(SID, status="queued")
    q.process(SID)
    assert calls == [1]
    # cambio il punto: vanno rigenerate
    storage.update(SID, status="queued", objectPoint={"x": 0.2, "y": 0.2})
    q.process(SID)
    assert calls == [1, 1]


def test_queue_writes_scale_json_for_the_job(storage, settings, tmp_path):
    from PIL import Image
    from pathlib import Path
    storage.create(SID, "Vaso", "2026-08-28T14:30:12Z", "high", use_masks=False,
                   scale_bar={"a": {"x": 0.25, "y": 0.5}, "b": {"x": 0.75, "y": 0.5},
                              "photo": "IMG_0001.jpg", "lengthMM": 130},
                   target_distance_mm=250)
    d = Path(storage.status(SID)["directory"])
    Image.new("RGB", (40, 30), (9, 9, 9)).save(d / "photos" / "IMG_0001.jpg")
    storage.update(SID, status="queued")
    q = ProcessingQueue(storage, settings, runner=script_runner([]))
    q.process(SID)
    import json
    scale = json.loads((d / "scale.json").read_text())
    assert scale["method"] == "tap"
    assert scale["photo"] == "IMG_0001"
    assert scale["lengthMM"] == 130
    assert scale["a"] == [10, 14] or scale["a"] == [10, 15]   # 0.25*39=9.75→10, 0.5*29=14.5→14/15 per round banker
    assert scale["targetDistanceMM"] == 250


def test_queue_writes_target_only_scale(storage, settings):
    storage.create(SID, "Vaso", "2026-08-28T14:30:12Z", "high", use_masks=False, target_distance_mm=300)
    storage.save_photo(SID, "IMG_0001.jpg", [b"x"])
    storage.update(SID, status="queued")
    from pathlib import Path
    q = ProcessingQueue(storage, settings, runner=script_runner([]))
    q.process(SID)
    import json
    scale = json.loads((Path(storage.status(SID)["directory"]) / "scale.json").read_text())
    assert scale["method"] == "targets" and scale["targetDistanceMM"] == 300


def test_queue_auto_ruler_scans_photos(storage, settings, monkeypatch):
    from PIL import Image
    from pathlib import Path
    storage.create(SID, "Vaso", "2026-08-28T14:30:12Z", "high", use_masks=False,
                   auto_ruler=True, ruler_length_mm=130)
    d = Path(storage.status(SID)["directory"])
    for n in (1, 2, 3):
        Image.new("RGB", (60, 40), (10, 10, 10)).save(d / "photos" / f"IMG_000{n}.jpg")
    storage.update(SID, status="queued")
    calls = []

    def fake_find(rgb, **kw):
        calls.append(1)
        if len(calls) == 2:            # la seconda foto ha la stecca
            return {"a": (10.0, 20.0), "b": (50.0, 20.0), "squares": 13}
        return None

    monkeypatch.setattr("photo3d_server.ruler.find_ruler", fake_find)
    q = ProcessingQueue(storage, settings, runner=script_runner([]))
    q.process(SID)
    import json
    scale = json.loads((d / "scale.json").read_text())
    assert scale["method"] == "ruler" and scale["lengthMM"] == 130
    assert scale["photo"] == "IMG_0002"
    assert scale["a"] == [10, 20] and scale["b"] == [50, 20]
    assert len(calls) == 2             # si ferma alla prima foto buona


def test_tap_beats_auto_ruler(storage, settings, monkeypatch):
    from PIL import Image
    from pathlib import Path
    storage.create(SID, "Vaso", "2026-08-28T14:30:12Z", "high", use_masks=False,
                   scale_bar={"a": {"x": 0.1, "y": 0.1}, "b": {"x": 0.9, "y": 0.1},
                              "photo": "IMG_0001.jpg", "lengthMM": 100},
                   auto_ruler=True, ruler_length_mm=130)
    d = Path(storage.status(SID)["directory"])
    Image.new("RGB", (60, 40), (10, 10, 10)).save(d / "photos" / "IMG_0001.jpg")
    storage.update(SID, status="queued")
    monkeypatch.setattr("photo3d_server.ruler.find_ruler", lambda rgb, **kw: (_ for _ in ()).throw(AssertionError("non chiamare")))
    q = ProcessingQueue(storage, settings, runner=script_runner([]))
    q.process(SID)
    import json
    assert json.loads((d / "scale.json").read_text())["method"] == "tap"


def test_il_log_si_apre_con_motore_preset_e_versioni(storage, settings):
    """Un log riaperto fra sei mesi deve dire con che cosa era stato fatto il lavoro."""
    prepare(storage)
    storage.update(SID, engine="odm")
    q = ProcessingQueue(storage, settings, runner=script_runner([], result={}))
    q.process(SID)
    testo = (storage.metashape_dir(SID) / "log.txt").read_text()
    assert "motore: odm" in testo
    assert "preset: high" in testo
    assert "foto: 1" in testo
    assert settings.odm_node in testo


def test_il_log_riporta_il_comando_lanciato(storage, settings):
    """'sta elaborando' non basta: si deve vedere che cosa è stato eseguito."""
    prepare(storage)
    q = ProcessingQueue(storage, settings, runner=script_runner([], result={}))
    q.process(SID)
    testo = (storage.metashape_dir(SID) / "log.txt").read_text()
    assert "COMANDO " in testo
    assert str(settings.metashape_app) in testo


def test_build_command_del_motore_open(storage, settings, monkeypatch, tmp_path):
    """Il motore open si lancia col SUO interprete, non con quello del server."""
    from photo3d_server.engines import registry

    monkeypatch.setenv("PHOTO3D_ENGINES", str(tmp_path / "engines"))
    prepare(storage)
    storage.update(SID, engine="open")
    q = ProcessingQueue(storage, settings)
    argv, env = q.build_command(SID)
    assert argv[0] == str(registry.python_open())
    assert argv[1:] == ["-m", "photo3d_server.colmap_job"]
    assert env["PHOTO3D_OPENMVS"] == str(registry.openmvs_dir())
    assert "photo3d_server" not in env["PYTHONPATH"], "il PYTHONPATH punta alla cartella che CONTIENE il pacchetto"
    assert env["PHOTO3D_CUDA"] == "0", "senza manifest (motore non installato) niente GPU"
