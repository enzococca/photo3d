import json

from photo3d_server import colmap_job


def make_session(tmp_path, use_masks=True, object_point=True):
    import uuid
    d = tmp_path / str(uuid.uuid4())
    (d / "photos").mkdir(parents=True)
    (d / "metashape").mkdir()
    (d / "photos" / "IMG_0001.jpg").write_bytes(b"foto")
    (d / "photos" / "IMG_0002.JPG").write_bytes(b"foto")
    (d / "photos" / "._IMG_0003.jpg").write_bytes(b"junk appledouble")
    (d / "photos" / "note.txt").write_text("non è una foto")
    d.joinpath("session.json").write_text(json.dumps({
        "useMasks": use_masks,
        "objectPoint": {"x": 0.5, "y": 0.4} if object_point else None,
    }))
    return d


def test_trova_foto_salta_appledouble_e_non_foto(tmp_path):
    d = make_session(tmp_path)
    nomi = [p.name for p in colmap_job.trova_foto(d)]
    assert nomi == ["IMG_0001.jpg", "IMG_0002.JPG"]


def test_maschere_solo_se_c_e_un_punto_oggetto(tmp_path):
    """Su un rilievo col drone le maschere bucherebbero il terreno: servono solo sugli oggetti."""
    assert colmap_job.usa_maschere(make_session(tmp_path)) is True
    assert colmap_job.usa_maschere(make_session(tmp_path, object_point=False)) is False
    assert colmap_job.usa_maschere(make_session(tmp_path, use_masks=False)) is False


def test_spazio_su_disco_controllato_prima_di_cominciare(tmp_path, monkeypatch):
    """La densificazione scrive temporanei grossi: meglio fermarsi subito che a metà notte."""
    import collections

    d = make_session(tmp_path)
    finto = collections.namedtuple("Uso", "total used free")
    monkeypatch.setattr(colmap_job.shutil, "disk_usage", lambda _p: finto(0, 0, 500 * 1024**3))
    assert colmap_job.spazio_sufficiente(d, 150)[0] is True
    monkeypatch.setattr(colmap_job.shutil, "disk_usage", lambda _p: finto(0, 0, 1 * 1024**3))
    ok, motivo = colmap_job.spazio_sufficiente(d, 150)
    assert ok is False
    assert "GB" in motivo


def test_progress_stampa_il_formato_che_la_coda_sa_leggere(capsys):
    from photo3d_server.queue import PROGRESS_RE

    colmap_job.progress("buildDepthMaps", 42.5)
    riga = capsys.readouterr().out.strip()
    m = PROGRESS_RE.search(riga)
    assert m.group(1) == "buildDepthMaps" and float(m.group(2)) == 42.5


def test_risultato_ha_le_chiavi_di_metashape(tmp_path):
    ms = tmp_path / "metashape"
    ms.mkdir()
    dati = colmap_job.scrivi_risultato(
        ms,
        outputs={"model": "/x/model.obj", "pointCloud": "/x/nuvola.ply", "directory": str(ms)},
        stats={"camerasTotal": 10, "camerasAligned": 9, "faces": 1234, "masked": True},
        scala={"method": "tap", "factor": 2.5},
    )
    su_disco = json.loads((ms / "result.json").read_text())
    assert su_disco == dati
    assert set(dati["outputs"]) == {"model", "pointCloud", "directory"}
    assert dati["stats"]["camerasAligned"] == 9
    assert dati["scale"]["factor"] == 2.5
