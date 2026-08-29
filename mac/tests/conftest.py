import pytest

from photo3d_server.config import Settings
from photo3d_server.storage import SessionStorage


@pytest.fixture
def storage(tmp_path):
    return SessionStorage(tmp_path / "root")


@pytest.fixture
def settings(tmp_path):
    return Settings(root=tmp_path / "root", metashape_app=tmp_path / "MetashapePro", service_name="TestMac")


from photo3d_server import config


@pytest.fixture(autouse=True)
def _senza_token_di_sistema(monkeypatch):
    """I test non devono dipendere dalla macchina: se sul computer esiste un token
    (~/.photo3d_token o PHOTO3D_TOKEN) le Settings di default lo prenderebbero e
    l'API risponderebbe 401 ovunque. Qui il default torna 'nessun token'."""
    monkeypatch.delenv("PHOTO3D_TOKEN", raising=False)
    monkeypatch.setattr(config, "_token_da_ambiente", lambda: None)
