import pytest

from core import config
from tests import fake_claude
from tools import web


@pytest.fixture(autouse=True, scope="session")
def log_folder(tmp_path_factory):
    """Errors that tests cause on purpose do not belong in your real logs/app.log."""
    config.LOG_FOLDER = tmp_path_factory.mktemp("logs")
    return config.LOG_FOLDER


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    """Every test gets a temporary database, never your real one."""
    path = tmp_path / "test.db"
    monkeypatch.setenv("DFT_DATABASE_PATH", str(path))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("LLM_PROVIDER", "claude")
    return path


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    """Tests use no internet, so they need no pauses, and no answers of earlier tests."""
    web._cache.clear()
    monkeypatch.setattr(web, "GAPS", dict.fromkeys(web.GAPS, 0.0))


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
