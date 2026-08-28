from pathlib import Path

from photo3d_server.config import Settings, external_volumes, resolve_root


def test_explicit_root_wins(tmp_path):
    assert resolve_root("/tmp/mio", env={"PHOTO3D_ROOT": "/altro"}, volumes_dir=tmp_path) == Path("/tmp/mio")


def test_env_root_used_when_no_explicit(tmp_path):
    assert resolve_root(None, env={"PHOTO3D_ROOT": "/da/env"}, volumes_dir=tmp_path) == Path("/da/env")


def test_external_volume_preferred(tmp_path):
    vol = tmp_path / "Volumes"
    (vol / "SSD4T").mkdir(parents=True)
    root = resolve_root(None, env={}, volumes_dir=vol, system_dev=-1)
    assert root == vol / "SSD4T" / "Photo3D"


def test_system_volume_symlink_ignored(tmp_path):
    vol = tmp_path / "Volumes"
    vol.mkdir()
    (vol / "Macintosh HD").symlink_to("/")
    assert external_volumes(vol, system_dev=-1) == []


def test_volume_on_system_device_ignored(tmp_path):
    vol = tmp_path / "Volumes"
    (vol / "Data").mkdir(parents=True)
    assert external_volumes(vol, system_dev=(vol / "Data").stat().st_dev) == []


def test_fallback_root_when_no_volumes(tmp_path):
    root = resolve_root(None, env={}, volumes_dir=tmp_path / "nope")
    assert root == Path.home() / "Pictures" / "Photo3D"


def test_metashape_available_false_for_missing_path(tmp_path):
    s = Settings(root=tmp_path, metashape_app=tmp_path / "manca")
    assert s.metashape_available is False


def test_masks_available_false_without_weights(tmp_path):
    from photo3d_server.config import Settings
    s = Settings(root=tmp_path, sam_weights=tmp_path / "manca.pt")
    assert s.masks_available is False


def test_destinations_lists_current_volumes_home(tmp_path):
    from photo3d_server.config import FALLBACK_ROOT, destinations
    vol = tmp_path / "Volumes"
    (vol / "SSD").mkdir(parents=True)
    root = tmp_path / "root"
    root.mkdir()
    dests = destinations(root, volumes_dir=vol, system_dev=-1)
    paths = [d["path"] for d in dests]
    assert str(root) == paths[0]
    assert str(vol / "SSD" / "Photo3D") in paths
    assert str(FALLBACK_ROOT) in paths
    assert all("freeBytes" in d and "writable" in d for d in dests)
