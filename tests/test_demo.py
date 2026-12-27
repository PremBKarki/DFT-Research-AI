"""The online demo: closed without a password, separate visitors, no AI and no private files."""

import gzip
import tempfile

import pytest
from streamlit.testing.v1 import AppTest

from core import config
from core.config import ROOT, get_settings
from core.llm import LLMError, get_provider
from database import db
from tools.calculation_summary import collect
from ui import demo

PASSWORD = "a-long-test-password"


@pytest.fixture(autouse=True)
def no_visitor():
    yield
    config.use_settings(None)


def _open(typed):
    app = AppTest.from_file(str(ROOT / "demo" / "streamlit_app.py"), default_timeout=60)
    app.secrets["demo_password"] = PASSWORD
    app.run()
    app.text_input[0].set_value(typed)
    app.button[0].click().run()
    return app


@pytest.mark.parametrize(("secrets", "reason"), [
    ({}, "secrets"),
    ({"demo_password": ""}, "too short"),
    ({"demo_password": "elevenchars"}, "too short"),
    ({"Demo_password": PASSWORD}, "exact name"),
    ({"secrets": {"demo_password": PASSWORD}}, "square brackets"),
])
def test_demo_stays_closed_and_says_why(secrets, reason):
    app = AppTest.from_file(str(ROOT / "demo" / "streamlit_app.py"), default_timeout=60)
    for name, value in secrets.items():
        app.secrets[name] = value
    app.run()
    assert not app.exception
    message = app.error[0].value
    assert "not set up yet" in message and reason in message
    assert PASSWORD not in message and "elevenchars" not in message
    assert not app.text_input and not app.metric


def test_wrong_password_is_refused():
    app = _open(typed="wrong")
    assert "not correct" in app.error[0].value
    assert not app.metric


def test_visitors_are_separate(claude, database, tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    first, second = _open(typed=PASSWORD), _open(typed=PASSWORD)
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
