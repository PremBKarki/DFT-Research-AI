"""The online demo: open to everyone, separate visitors, no AI and no private files."""

import gzip
import shutil
import subprocess
import sys
import tempfile

import pytest
from streamlit.testing.v1 import AppTest

from core import config
from core.config import ROOT, get_settings
from core.llm import LLMError, get_provider
from database import db
from tools.calculation_summary import collect
from ui import demo


@pytest.fixture(autouse=True)
def no_visitor():
    yield
    config.use_settings(None)


def _open():
    return AppTest.from_file(str(ROOT / "demo" / "streamlit_app.py"), default_timeout=60).run()


def test_visitors_are_separate(claude, database, tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    first, second = _open(), _open()
    assert not first.exception and not second.exception
    assert first.metric[0].value == "1"  # the example project
    assert "not research results" in first.warning[0].value
    folders = list(tmp_path.glob("dft_visitor_*"))
    assert len(folders) == 2
    db.add_project(folders[0] / "demo.db", "Private idea")
    assert sorted(app.run().metric[0].value for app in (first, second)) == ["1", "2"]
    assert not database.exists()  # the normal database is never opened


def test_visitor_settings_contain_no_keys(claude, monkeypatch, tmp_path):
    monkeypatch.setenv("OPENALEX_API_KEY", "x")
    settings = demo._visitor_settings(tmp_path)
    assert settings.demo and not settings.has_api_key and not settings.openalex_api_key
    config.use_settings(settings)
    assert get_settings() is settings
    with pytest.raises(LLMError, match="switched off"):
        get_provider(get_settings())
    assert not claude.requests


def test_examples_can_be_read_and_contain_no_potcar(tmp_path):
    packed = list(demo.EXAMPLES.glob("*/*.gz"))
    assert len(packed) == 10
    assert not [p for p in (ROOT / "demo").rglob("*") if "POTCAR" in p.name.upper()]
    sources = (demo.EXAMPLES / "SOURCES.md").read_text(encoding="utf-8")
    for file in packed:
        assert f"`{file.parent.name}`" in sources
        target = tmp_path / file.parent.name / file.stem
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(gzip.decompress(file.read_bytes()))
    assert collect(tmp_path / "Si_bands").values["Band gap"] == pytest.approx(0.6143)
    assert collect(tmp_path / "Al_static").formula == "Al"


# Runs in an own process, because it removes the project's modules from memory.
_UPDATE = """
import sys
from pathlib import Path
from streamlit.testing.v1 import AppTest

root = Path(sys.argv[1])

def open_demo():
    return AppTest.from_file(str(root / "demo" / "streamlit_app.py"), default_timeout=60).run()

def check(app, title, projects):
    assert not app.exception, app.exception
    assert (app.title[0].value, app.metric[0].value) == (title, projects), (app.title, app.metric)

first = open_demo()
check(first, "DFT Research AI", "1")
unchanged = sys.modules["ui.sidebar"]
check(first.run(), "DFT Research AI", "1")
assert sys.modules["ui.sidebar"] is unchanged  # without new code, nothing is loaded again

folder = next(Path(sys.argv[2]).glob("dft_visitor_*"))
from database import db
db.add_project(folder / "demo.db", "Private idea")
page = root / "ui" / "dashboard.py"
text = page.read_text(encoding="utf-8")
assert "st.title(APP_NAME)" in text
page.write_text(text.replace("st.title(APP_NAME)", 'st.title("New version")'), encoding="utf-8")

check(open_demo(), "New version", "1")  # a new visitor sees the new code and no one else's data
check(first.run(), "New version", "2")  # an earlier visitor keeps the own data
"""


def test_new_code_is_used_without_a_restart(tmp_path):
    root, temp = tmp_path / "project", tmp_path / "temp"
    temp.mkdir()
    for name in ("agents", "core", "database", "demo", "tools", "ui"):
        shutil.copytree(ROOT / name, root / name, ignore=shutil.ignore_patterns("__pycache__"))
    code = f"import tempfile; tempfile.tempdir = {str(temp)!r}\n{_UPDATE}"
    result = subprocess.run([sys.executable, "-c", code, str(root), str(temp)], cwd=root,
                            capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr[-3000:]
