"""Search tools with shortened copies of real answers. No internet is used."""

import io
import time
from concurrent.futures import ThreadPoolExecutor

import httpx2
import pytest
from matplotlib import rc_context
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from pypdf import PdfReader, PdfWriter

from tests.fake_claude import PAGE_1, PAGE_2
from tools import literature_search, materials_database, web
from tools.materials_database import reduced_formula
from tools.pdf_reader import PdfError, quote_is_on_page, read_pages, value_is_in_quote
from tools.web import ServiceError

LATTICE = [[3.0, 0, 0], [0, 4.0, 3.0], [0, 0, 6.0]]
JARVIS = {
    "_jarvis_jid": "JVASP-1", "_jarvis_typ": "SingleLayer", "_jarvis_func": "OptB88vdW",
    "_jarvis_spg_symbol": "P-3m1", "_jarvis_ehull": -99999,
    "_jarvis_optb88vdw_bandgap": 0.0, "_jarvis_formation_energy_peratom": -0.08,
    "lattice_vectors": LATTICE, "nsites": 3,
}
STRUCTURES = {
    "optimade.materialsproject.org": [("mp-1", {
        "_mp_stability": {"r2scan": {"energy_above_hull": 0.0, "formation_energy_per_atom": -0.5}},
        "lattice_vectors": LATTICE, "nsites": 3})],
    "jarvis.nist.gov": [("dft_2d_JVASP-1", JARVIS), ("supercon_2d_JVASP-1", JARVIS)],
    "oqmd.org": [("9", {"_oqmd_entry_id": 24225, "_oqmd_delta_e": -0.4, "_oqmd_stability": None})],
}
WORK = {
    "title": "Sc<sub>2</sub>C at x < 1", "doi": "https://doi.org/10.1016/0927-0256(96)00008-0",
    "publication_year": 2024, "cited_by_count": 0, "is_retracted": True,
    "authorships": [{"author": {"display_name": "A. Author"}}], "primary_location": None,
    "abstract_inverted_index": {"band": [1, 3], "The": [0], "gap": [2]},
}


@pytest.fixture
def internet(monkeypatch):
    """Replace the internet by a dictionary: host -> response."""
    responses = {}

    def get(url, **options):
        reply = responses[httpx2.URL(url).host]
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(web.httpx2, "get", get)
    return responses


def _databases(internet):
    for host, entries in STRUCTURES.items():
        data = [{"id": key, "attributes": values} for key, values in entries]
        internet[host] = httpx2.Response(200, json={"data": data, "meta": {}})


@pytest.mark.parametrize(
    ("formula", "expected"),
    [("Sc2C", "CSc2"), ("Sc4C2", "CSc2"), ("Ti3C2O2", "C2O2Ti3"), ("Sc4N3", "N3Sc4"),
     ("Sc2C(OH)2", "CH2O2Sc2"), ("Sc", "Sc"), ("NaCl", "ClNa")],
)
def test_reduced_formula(formula, expected):
    assert reduced_formula(formula) == expected


@pytest.mark.parametrize("formula", ["", "sc2c", "Xx2", "Sc0", 'Sc" OR "', "Sc2C(OH", "()2"])
def test_invalid_formula_is_rejected(formula):
    with pytest.raises(ValueError):
        reduced_formula(formula)


def test_missing_values_are_none_and_zero_stays_zero(internet):
    _databases(internet)
    result = materials_database.search("Sc2C")
    assert result.problems == []
    project, jarvis, oqmd = result.materials  # the repeated JARVIS entry is left out
    assert (jarvis.hull_distance, jarvis.band_gap) == (None, 0.0)
    assert (project.a, project.b, project.c) == (3.0, 5.0, 6.0)
    assert (project.formation_energy, project.hull_distance, project.band_gap) == (-0.5, 0.0, None)
    assert (oqmd.formation_energy, oqmd.hull_distance, oqmd.a) == (-0.4, None, None)


def test_one_failing_database_does_not_hide_the_others(internet):
    _databases(internet)
    internet["oqmd.org"] = httpx2.ConnectError("offline")
    internet["jarvis.nist.gov"] = httpx2.Response(200, json={"data": [{"id": "x"}]})
    result = materials_database.search("Sc2C")
    assert [m.source for m in result.materials] == ["Materials Project"]
    assert len(result.problems) == 2


def test_openalex_results(internet):
    internet["api.openalex.org"] = httpx2.Response(200, json={"results": [WORK]})
    service, [paper] = literature_search.search("Sc2C")
    assert service == "OpenAlex"
    assert paper.title == "Sc2C at x < 1"
    assert paper.abstract == "The band gap band"
    assert paper.retracted
    assert paper.doi == "10.1016/0927-0256(96)00008-0"


def test_crossref_is_used_when_openalex_fails(internet):
    internet["api.openalex.org"] = httpx2.Response(429)
    item = {"title": ["Paper"], "DOI": "10.1000/x", "issued": {"date-parts": [[None]]}}
    internet["api.crossref.org"] = httpx2.Response(200, json={"message": {"items": [item]}})
    service, [paper] = literature_search.search("Sc2C")
    assert (service, paper.title, paper.year) == ("Crossref", "Paper", None)


def test_bibtex_must_be_real(internet):
    internet["doi.org"] = httpx2.Response(200, text=" @article{A_2024, title={T}}")
    assert literature_search.bibtex("10.1000/x").startswith("@article")
    internet["doi.org"] = httpx2.Response(200, text="<html>")
    web._cache.clear()
    for doi in ("10.1000/x", "", "../etc"):
        with pytest.raises(ServiceError):
            literature_search.bibtex(doi)


def make_pdf(*pages):
    target = io.BytesIO()
    with rc_context({"pdf.fonttype": 42}), PdfPages(target) as document:
        for text in pages:
            figure = Figure(figsize=(8.3, 11.7))
            figure.text(0.05, 0.95, text.replace("$", r"\$"), va="top", fontsize=6, family="monospace")
            document.savefig(figure)
    return target.getvalue()


def encrypt(content, user, owner):
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(content)))
    writer.encrypt(user, owner, algorithm="AES-256")
    target = io.BytesIO()
    writer.write(target)
    return target.getvalue()


def test_services_get_one_request_at_a_time_with_a_pause(monkeypatch):
    monkeypatch.setattr(web, "GAPS", {"arXiv": 0.1})
    times = []

    def get(url, **_):
        start = time.monotonic()
        time.sleep(0.02)
        times.append((start, time.monotonic()))
        return httpx2.Response(200, text=url)

    monkeypatch.setattr(web.httpx2, "get", get)
    urls = [f"https://export.arxiv.org/{i}" for i in (1, 2, 3, 1, 2, 3)]
    with ThreadPoolExecutor(6) as pool:
        texts = list(pool.map(lambda url: web.fetch("arXiv", url).text, urls))
    assert texts == urls
    assert len(times) == 3  # repeated searches are answered from memory
    assert all(b[0] - a[1] >= 0.09 for a, b in zip(times, times[1:], strict=False))


def test_failed_requests_are_not_remembered(monkeypatch):
    answers = iter([httpx2.Response(500), httpx2.Response(200, text="ok")])
    monkeypatch.setattr(web.httpx2, "get", lambda *_, **__: next(answers))
    with pytest.raises(ServiceError):
        web.fetch("X", "https://example.org")
    assert web.fetch("X", "https://example.org").text == "ok"


def test_pdf_text_is_read():
    pages = read_pages(make_pdf(PAGE_1, "x" * 300))
    assert len(pages) == 2
    assert quote_is_on_page("VASP with a cutoff of 520 eV", pages, 1)


def test_pdf_with_print_restriction_is_read():
    pages = read_pages(encrypt(make_pdf(PAGE_1, PAGE_2), "", "owner"))
    assert quote_is_on_page("Sc2C is -0.42 eV", pages, 2)


def test_unusable_pdfs_are_explained():
    locked = encrypt(make_pdf(PAGE_1), "a", "b")
    for content, message in [
        (b"MZ program", "not a PDF"),
        (b"%PDF-1.7 broken", "damaged|no text"),
        (make_pdf(""), "scanned"),
        (locked, "password"),
    ]:
        with pytest.raises(PdfError, match=message):
            read_pages(content)


def test_quote_check():
    pages = ["Exfolia-\ntion energy of Sc2C", PAGE_2, "last page"]
    assert quote_is_on_page("exfoliation  energy of Sc2C", pages, 1)
    assert quote_is_on_page("Sc2C is -0.42 eV", pages, 2)
    assert quote_is_on_page("Sc2C is -0.42 eV", pages, 1)  # may continue on the next page
    assert not quote_is_on_page("Sc2C is 0.42 eV", pages, 2)  # sign lost
    assert not quote_is_on_page("Sc2C is -0.42 eV", pages, 3)
    assert not quote_is_on_page("last page", pages, 9)


def test_value_check():
    assert value_is_in_quote("-0.42", "is \u22120.42 eV")
    assert value_is_in_quote("3.30", "a = 3.30.")
    for value, quote in [("0.42", "is -0.42 eV"), ("0.4", "is 0.42 eV"), ("2", "is 0.42"), ("", "x")]:
        assert not value_is_in_quote(value, quote)
