import json

import pytest

from photo3d_server.engines import registry


@pytest.fixture
def dove(tmp_path, monkeypatch):
    monkeypatch.setenv("PHOTO3D_ENGINES", str(tmp_path / "engines"))
    return tmp_path / "engines" / "open"


def test_non_disponibile_se_manca_tutto(dove):
    assert registry.available("open") is False


def test_disponibile_solo_col_manifest_e_i_file(dove):
    """Il manifest da solo non basta: devono esserci anche interprete e binari."""
    (dove / "openmvs").mkdir(parents=True)
    registry.python_open().parent.mkdir(parents=True)
    registry.python_open().write_text("#!/bin/sh\n")
    assert registry.available("open") is False
    (dove / "manifest.json").write_text(json.dumps({"openmvs": "2.4.0"}))
    assert registry.available("open") is True
    assert registry.manifest()["openmvs"] == "2.4.0"


def test_manifest_illeggibile_vale_come_assente(dove):
    dove.mkdir(parents=True)
    (dove / "manifest.json").write_text("{ rotto")
    assert registry.manifest() is None


def test_mac_intel_non_installabile(monkeypatch):
    """pycolmap pubblica solo la wheel arm64: meglio dirlo prima che fallire a metà."""
    monkeypatch.setattr(registry.sys, "platform", "darwin")
    monkeypatch.setattr(registry.platform, "machine", lambda: "x86_64")
    ok, ragione = registry.installabile()
    assert ok is False
    assert "Apple Silicon" in ragione


def test_mac_apple_silicon_installabile(monkeypatch):
    monkeypatch.setattr(registry.sys, "platform", "darwin")
    monkeypatch.setattr(registry.platform, "machine", lambda: "arm64")
    assert registry.installabile()[0] is True
