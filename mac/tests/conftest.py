import pytest

from photo3d_server.config import Settings
from photo3d_server.storage import SessionStorage


@pytest.fixture
def storage(tmp_path):
    return SessionStorage(tmp_path / "root")


@pytest.fixture
def settings(tmp_path):
    return Settings(root=tmp_path / "root", metashape_app=tmp_path / "MetashapePro", service_name="TestMac")
