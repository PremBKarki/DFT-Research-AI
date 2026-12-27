"""Deep search with shortened copies of real answers. No internet is used."""

import httpx2
import pytest

from core.search_engines import ENGINES, address
from tests.test_literature import _open, _press
from tests.test_tools import WORK, internet  # noqa: F401
from tools import deep_search
from tools.deep_search import Book, DeepResult, Status, merge
from tools.literature_search import Paper

TITLE = "Magnetic order of a two-dimensional carbide"
ATOM = """<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/abs/1</id>
<title>Magnetic order of a
 two-dimensional carbide</title><published>2023-01-01T00:00:00Z</published><summary>Text</summary>
<author><name>A. Author</name></author></entry></feed>"""
RECORDS = """<r><dc xmlns="http://www.openarchives.org/OAI/2.0/oai_dc/"
xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Solids</dc:title>
<dc:creator>Meyer, Eva [Verfasser]</dc:creator><dc:date>2001</dc:date>
<dc:identifier>ISBN 1</dc:identifier><dc:identifier>139565476X</dc:identifier></dc></r>"""


def _paper(title=TITLE, doi="", **values):
    details = {"authors": "", "year": None, "venue": "", "url": "", "citations": None,
               "abstract": "", "retracted": False} | values
    return Paper(title=title, doi=doi, **details)


def test_same_paper_is_joined_and_ranked_first():
    papers = merge({
        "A": [_paper("Another paper on something else"), _paper(doi="10.1/X", retracted=True)],
        "B": [_paper(doi="10.1/x", citations=3)],
        "C": [_paper("Magnetic order of a two\u2010dimensional carbide.", abstract="Text")],
    })
    assert len(papers) == 2
    first = papers[0]
    assert first.sources == ("A", "B", "C")
    assert (first.citations, first.abstract, first.retracted) == (3, "Text", True)


def test_short_titles_are_not_joined():
    assert len(merge({"A": [_paper("Introduction")], "B": [_paper("Introduction")]})) == 2


def test_failing_services_do_not_stop_the_search(internet):  # noqa: F811
    for host in ("api.crossref.org", "www.ebi.ac.uk", "doaj.org", "api.core.ac.uk", "zenodo.org",
                 "api.archives-ouvertes.fr", "archive.org", "libris.kb.se"):
        internet[host] = httpx2.Response(200, json={"strange": 1})
    internet["api.semanticscholar.org"] = httpx2.Response(429)
    internet["openlibrary.org"] = httpx2.ConnectError("offline")
    internet["catalogue.bnf.fr"] = httpx2.Response(200, text="<broken")
    internet["api.openalex.org"] = httpx2.Response(200, json={"results": [WORK]})
    internet["export.arxiv.org"] = httpx2.Response(200, text=ATOM)
    internet["services.dnb.de"] = httpx2.Response(200, text=RECORDS)
    result = deep_search.search("What is the magnetism of Sc2C?")
    assert {p.title: p.sources for p in result.papers} == {
        "Sc2C at x < 1": ("OpenAlex",), TITLE: ("arXiv",)}
    assert result.books == [
        Book("Solids", "Meyer, Eva", "2001", "https://d-nb.info/139565476X",
             "German National Library", False)]
    problems = {s.service: s.problem for s in result.status}
    assert "limit" in problems["Semantic Scholar"]
    assert "could not be reached" in problems["Open Library"]
    assert "unexpected" in problems["French National Library"]
    assert problems["arXiv"] == ""


def test_query_needs_a_word():
    with pytest.raises(ValueError):
        deep_search.search(" what is ?! ")


def test_only_web_addresses_become_links():
    assert deep_search._web("javascript:alert(1)") == ""
    assert deep_search._web("https://a.org/x>)") == "https://a.org/x%3E)"


def test_engine_addresses():
    engines = [engine for group in ENGINES.values() for engine in group]
    assert len({name for name, _ in engines}) == len(engines)
    for _, template in engines:
        assert address(template, "a & b>").startswith("https://")
        assert not set(" <>{}") & set(address(template, "a & b>"))


def test_deep_search_page(monkeypatch, database):
    papers = [_paper(f"Paper number {n}", url=f"https://a.org/{n}", sources=("arXiv",))
              for n in range(30)]
    result = DeepResult(papers, [], [Status("arXiv", 30), Status("CORE", 0, "CORE is down.")])
    monkeypatch.setattr(deep_search, "search", lambda *_: result)
    app = _open("literature")
    app.text_input[1].input("MXene & DFT")
    app = _press(app, "Search everywhere")
    assert not app.exception
    assert "CORE" in app.warning[0].value
    assert sum(b.label == "Save" for b in app.button) == 25
    assert any("google.com/search?q=MXene+%26+DFT" in m.value for m in app.markdown)
    app = _press(app, "Show more")
    assert not app.exception
    assert sum(b.label == "Save" for b in app.button) == 30


def test_deep_search_page_without_keywords():
    app = _press(_open("literature"), "Search everywhere")
    assert not app.exception
    assert "keywords" in app.error[0].value
