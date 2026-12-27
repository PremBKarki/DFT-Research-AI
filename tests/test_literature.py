"""Literature Agent, saved papers and the Phase 3 pages."""

import json

import pytest
from streamlit.testing.v1 import AppTest

from agents import literature_agent
from core.config import get_settings
from core.llm import Completion, LLMError, get_provider
from database import library
from tests.fake_claude import PAGE_1, PAGE_2, PAPER
from tools import literature_search, materials_database
from tools.literature_search import Paper
from tools.materials_database import SearchResult
from tools.web import ServiceError

INFO = Completion("claude-opus-5-6", 1, 1, truncated=False)
ARTICLE = Paper("Sc2C [1] $x$", "A. Author", 2024, "Journal", "10.1000/x", "https://doi.org/10.1000/x",
                3, "Text", retracted=True)


def _open(name):
    def page(name):
        from importlib import import_module

        import_module(f"ui.pages.{name}").render()

    return AppTest.from_function(page, args=(name,), default_timeout=30).run()


def _press(app, label):
    next(button for button in app.button if button.label == label).click()
    return app.run()


def test_invented_results_are_marked(claude):
    data, info = literature_agent.analyze(get_provider(get_settings()), [PAGE_1, PAGE_2])
    assert [item["checked"] for item in data["results"]] == [True, False]
    assert data["methods"][0]["checked"]
    assert info.model == "claude-opus-5-6"

    config = claude.requests[0]["body"]["output_config"]
    assert config["effort"] == "medium"
    assert config["format"]["type"] == "json_schema"


@pytest.mark.parametrize("text", ["cut short", "bad key", "refuse"])
def test_failed_extraction_is_explained(claude, text):
    with pytest.raises(LLMError):
        get_provider(get_settings()).extract("", text, literature_agent.PaperAnalysis)


def test_comparison_cannot_load_outside_images():
    class Provider:
        def stream(self, system, messages):
            yield from ("a !", "[x](http://example.com/i.png)", INFO)

    text = literature_agent.compare(Provider(), "[]")
    assert "![" not in text
    assert "claude-opus-5-6" in text


def test_saved_analysis_page(database):
    data = json.loads(json.dumps(PAPER))
    for group in ("methods", "results"):
        for item in data[group]:
            item["checked"] = item.get("value") != "1.80"
    library.save_analysis(database, "a.pdf", data, INFO)
    app = _open("papers")
    assert not app.exception
    assert "1 items could not be confirmed" in app.warning[0].value


def test_search_save_and_list_papers(database, monkeypatch):
    monkeypatch.setattr(literature_search, "search", lambda *_: ("OpenAlex", [ARTICLE]))
    monkeypatch.setattr(literature_search, "bibtex", lambda _: "@article{A_2024, title={T}}")
    app = _open("literature")
    app.text_input[0].input("Sc2C")
    app = _press(app, "Search")
    assert "retracted" in app.error[0].value
    app = _press(app, "Save")
    assert not app.exception
    assert not [button for button in app.button if button.label == "Save"]
    assert library.references(database)[0]["bibtex"].startswith("@article")
    assert not library.save_reference(database, ARTICLE, "")


def test_paper_is_saved_when_bibtex_fails(database, monkeypatch):
    def fail(_):
        raise ServiceError("doi.org is down.")

    monkeypatch.setattr(literature_search, "search", lambda *_: ("Crossref", [ARTICLE]))
    monkeypatch.setattr(literature_search, "bibtex", fail)
    app = _open("literature")
    app.text_input[0].input("Sc2C")
    app = _press(_press(app, "Search"), "Save")
    assert not app.exception
    assert library.references(database)[0]["bibtex"] == ""


def test_repeated_bibtex_keys_are_made_unique():
    from ui.pages.literature import _unique_keys

    entry = "@article{A_2024, title={T}}"
    assert _unique_keys([entry, entry]) == [entry, "@article{A_2024_2, title={T}}"]


def test_materials_page_messages(monkeypatch):
    app = _open("materials")
    app.text_input[0].input("sc2c")
    assert "Enter a formula" in _press(app, "Search").error[0].value

    monkeypatch.setattr(materials_database, "search", lambda _: SearchResult([], ["OQMD is down."]))
    app.text_input[0].input("Sc2C")
    app = _press(app, "Search")
    assert app.warning[0].value == "OQMD is down."
    assert "No entries" in app.info[0].value
