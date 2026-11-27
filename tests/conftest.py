import pytest


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Every test gets its own empty Amberkit home; real user files are never touched."""
    monkeypatch.setenv("AMBERKIT_HOME", str(tmp_path / "home"))
    return tmp_path / "home"
