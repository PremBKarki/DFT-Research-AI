import pytest


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    """Every test gets a temporary database, never your real one."""
    path = tmp_path / "test.db"
    monkeypatch.setenv("DFT_DATABASE_PATH", str(path))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    return path
