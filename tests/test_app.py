"""Run the real app and each page without a browser."""

import pytest
from streamlit.testing.v1 import AppTest

from core.config import ROOT, get_settings
from database import db
from ui.sidebar import PAGES

TITLES = [page.title for page in PAGES]


def _render(index):
    from ui.sidebar import PAGES

    PAGES[index].render()


def _open(title):
    return AppTest.from_function(
        _render, args=(TITLES.index(title),), default_timeout=30
    ).run()


def _find(widgets, label):
    return next(widget for widget in widgets if widget.label == label)


def test_app_starts():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not app.exception
    assert app.title[0].value == "DFT Research AI"


@pytest.mark.parametrize("title", TITLES)
def test_every_page_renders(title):
    app = _open(title)
    assert not app.exception
    assert app.title


def test_create_project_and_change_status(database):
    app = _open("Research Project Manager")
    _find(app.text_input, "Project name").input("Sc4N3 study")
    _find(app.selectbox, "DFT code").select("Quantum ESPRESSO")
    _find(app.button, "Create project").click().run()
    assert not app.exception
    assert db.list_projects(database)[0]["code"] == "Quantum ESPRESSO"
    assert _find(app.text_input, "Project name").value == ""

    _find(app.selectbox, "New status").select("Active")
    _find(app.button, "Update status").click().run()
    assert not app.exception
    assert db.list_projects(database)[0]["status"] == "Active"
    assert [m.value for m in _open("Dashboard").metric[:2]] == ["1", "1"]


def test_empty_project_name_shows_error(database):
    app = _open("Research Project Manager")
    _find(app.button, "Create project").click().run()
    assert app.error[0].value == "Please enter a project name."
    assert db.list_projects(database) == []


def test_api_key_is_never_displayed(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret-value")
    assert "secret-value" not in repr(get_settings())
    app = _open("Settings")
    assert _find(app.button, "Test connection")
    assert "secret-value" not in str(app)
