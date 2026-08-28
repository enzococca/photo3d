import json

import pytest

from photo3d_server.storage import InvalidPhotoName, SessionNotFound, SessionStorage, slugify

SID = "0F1B2C3D-0000-4000-8000-000000000001"


def make(storage, sid=SID, name="Vaso etrusco"):
    return storage.create(sid, name, "2026-08-28T14:30:12Z", "medium", device="iPhone")


def test_slugify():
    assert slugify("Vaso Etrusco n° 3!") == "vaso-etrusco-n-3"
    assert slugify("   ") == "sessione"


def test_create_makes_directory_layout(storage):
    data, created = make(storage)
    assert created is True
    d = storage.root / data["directory"].split("/")[-1]
    assert d.name.endswith("_vaso-etrusco")
    assert d.name[:10] == "2026-08-28"
    assert (d / "photos").is_dir() and (d / "metashape").is_dir()
    saved = json.loads((d / "session.json").read_text())
    assert saved["id"] == SID and saved["status"] == "created" and saved["preset"] == "medium"


def test_create_is_idempotent(storage):
    make(storage)
    data, created = make(storage)
    assert created is False and data["id"] == SID
    assert len([p for p in storage.root.iterdir() if p.is_dir()]) == 1


def test_same_name_gets_unique_directory(storage):
    make(storage, sid="A" * 36)
    make(storage, sid="B" * 36)
    names = sorted(p.name for p in storage.root.iterdir() if p.is_dir())
    assert names[0] != names[1]


def test_status_unknown_raises(storage):
    with pytest.raises(SessionNotFound):
        storage.status("manca")


def test_save_photo_and_manifest(storage):
    make(storage)
    size = storage.save_photo(SID, "IMG_0001.jpg", [b"\xff\xd8", b"abc"])
    assert size == 5
    assert storage.manifest(SID) == {"IMG_0001.jpg": 5}
    st = storage.status(SID)
    assert st["status"] == "uploading" and st["photoCount"] == 1
    assert not list((storage.root).rglob("*.part"))


def test_save_photo_overwrites(storage):
    make(storage)
    storage.save_photo(SID, "IMG_0001.jpg", [b"12345"])
    storage.save_photo(SID, "IMG_0001.jpg", [b"12"])
    assert storage.manifest(SID) == {"IMG_0001.jpg": 2}


def test_save_photo_rejects_bad_names(storage):
    make(storage)
    for bad in ["../x.jpg", "a b.jpg", "foto.png", "IMG.jpg.exe"]:
        with pytest.raises(InvalidPhotoName):
            storage.save_photo(SID, bad, [b"x"])


def test_update_and_list(storage):
    make(storage)
    storage.update(SID, status="queued", progress=12.5, stage="matchPhotos")
    st = storage.status(SID)
    assert st["status"] == "queued" and st["progress"] == 12.5 and st["stage"] == "matchPhotos"
    summary = storage.list()
    assert summary[0]["id"] == SID and summary[0]["status"] == "queued"
    assert storage.sessions_with_status("queued", "processing") == [SID]


def test_reload_from_disk(tmp_path):
    s1 = SessionStorage(tmp_path / "root")
    make(s1)
    s2 = SessionStorage(tmp_path / "root")
    assert s2.status(SID)["name"] == "Vaso etrusco"


def test_photo_paths_sorted(storage):
    make(storage)
    storage.save_photo(SID, "IMG_0002.jpg", [b"x"])
    storage.save_photo(SID, "IMG_0001.jpg", [b"x"])
    assert [p.name for p in storage.photo_paths(SID)] == ["IMG_0001.jpg", "IMG_0002.jpg"]


def test_free_bytes_positive(storage):
    assert storage.free_bytes() > 0


def test_create_with_options_and_destination(tmp_path):
    from photo3d_server.storage import SessionStorage
    dest = tmp_path / "ssd" / "Photo3D"
    storage = SessionStorage(tmp_path / "root")
    data, created = storage.create(
        SID, "Vaso", "2026-08-28T14:30:12Z", "high", device="iPhone",
        use_masks=True, object_point={"x": 0.5, "y": 0.4}, destination=str(dest), subfolder="Scavo A",
    )
    assert created and data["useMasks"] is True and data["objectPoint"] == {"x": 0.5, "y": 0.4}
    d = tmp_path / "ssd" / "Photo3D" / "scavo-a"
    assert d.exists() and any(p.name.endswith("_vaso") for p in d.iterdir())
    assert (storage.masks_dir(SID)).is_dir()


def test_session_on_external_destination_survives_restart(tmp_path):
    from photo3d_server.storage import SessionStorage
    dest = tmp_path / "ssd"
    s1 = SessionStorage(tmp_path / "root")
    s1.create(SID, "Vaso", "2026-08-28T14:30:12Z", "high", destination=str(dest))
    s2 = SessionStorage(tmp_path / "root")
    assert s2.status(SID)["name"] == "Vaso"
    assert str(dest) in s2.status(SID)["directory"]


def test_appledouble_sidecars_are_not_photos(storage):
    """Su exFAT macOS affianca ._NOME.jpg a ogni file: non sono foto e non vanno toccati."""
    make(storage)
    d = storage.status(SID)["directory"]
    from pathlib import Path
    (Path(d) / "photos" / "._IMG_0001.jpg").write_bytes(b"junk")
    storage.save_photo(SID, "IMG_0001.jpg", [b"vera"])
    assert list(storage.manifest(SID)) == ["IMG_0001.jpg"]
    merged = storage.create_merged([SID], "Unita", "masked", "medium")
    assert sorted(merged["photos"]) == ["a_IMG_0001.jpg"]


def test_merge_copies_when_hardlinks_unsupported(storage, monkeypatch):
    """exFAT (Errno 45): niente hard link → si copia, senza far fallire la fusione."""
    make(storage)
    storage.save_photo(SID, "IMG_0001.jpg", [b"contenuto"])

    def no_links(src, dst, *a, **k):
        raise OSError(45, "Operation not supported")

    monkeypatch.setattr("photo3d_server.storage.os.link", no_links)
    merged = storage.create_merged([SID], "Unita", "masked", "medium")
    from pathlib import Path
    copied = Path(merged["directory"]) / "photos" / "a_IMG_0001.jpg"
    assert copied.read_bytes() == b"contenuto"
