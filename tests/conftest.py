import pytest


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Every test gets its own empty Amberkit home; real user files are never touched."""
    monkeypatch.setenv("AMBERKIT_HOME", str(tmp_path / "home"))
    yield tmp_path / "home"


@pytest.fixture(autouse=True)
def never_the_real_folders():
    """A test that loses its scratch home stops instead of reaching the user's own folders. Not done with
    monkeypatch, since ``monkeypatch.undo()`` in a test would undo the guard along with the home."""
    from amberkit.core import paths

    real = paths._home

    def home():
        found = real()
        if found is None:
            raise AssertionError("AMBERKIT_HOME is not set: this test would touch the real Amberkit folders.")
        return found

    paths._home = home
    yield
    paths._home = real
