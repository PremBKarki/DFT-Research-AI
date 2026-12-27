import pytest

from tests import fake_claude


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    """Every test gets a temporary database, never your real one."""
    path = tmp_path / "test.db"
    monkeypatch.setenv("DFT_DATABASE_PATH", str(path))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("LLM_PROVIDER", "claude")
    return path


@pytest.fixture
def claude(monkeypatch):
    """A simulated Claude server and a fake key. Nothing reaches the internet."""
    server = fake_claude.start()
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("CLAUDE_MODEL", "claude-opus-5-6")
    monkeypatch.setenv("LLM_PROVIDER", "claude")
    yield server
    server.shutdown()
    server.server_close()
