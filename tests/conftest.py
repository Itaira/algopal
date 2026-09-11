import os

import pytest

os.environ.setdefault("BROKER", "sim")
os.environ.setdefault("DATA_PROVIDER", "fake")
os.environ.setdefault("AUTO_START", "false")


@pytest.fixture
def tmp_settings(tmp_path, monkeypatch):
    from auto_invest.config import Settings

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    return Settings(data_dir=tmp_path, broker="sim", data_provider="fake", auto_start=False)
