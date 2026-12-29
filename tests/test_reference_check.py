"""Reference check with records copied from Crossref."""

import json

import httpx2
import pytest

from tests.test_dft_pages import _open
from tools import reference_check as check
from tools import web

PBE = {"title": ["Generalized Gradient Approximation Made Simple"], "DOI": "10.1103/PhysRevLett.77.3865",
       "author": [{"given": "John P.", "family": "Perdew"}, {"given": "Kieron", "family": "Burke"},
                  {"given": "Matthias", "family": "Ernzerhof"}],
       "issued": {"date-parts": [[1996, 10, 28]]}, "container-title": ["Physical Review Letters"], "volume": "77",
       "page": "3865-3868"}
PAW = {"title": ["Projector augmented-wave method"], "DOI": "10.1103/PhysRevB.50.17953",
       "author": [{"given": "P. E.", "family": "Blöchl"}], "issued": {"date-parts": [[1994, 12, 15]]},
       "container-title": ["Physical Review B"], "volume": "50", "page": "17953-17979"}
HYDRIDE = {"title": ["RETRACTED ARTICLE: Evidence of near-ambient superconductivity in a N-doped lutetium hydride"],
           "author": [{"given": "Nathan", "family": "Dasenbrock-Gammon"}], "DOI": "10.1038/s41586-023-05742-0",
           "issued": {"date-parts": [[2023, 3, 8]]}, "container-title": ["Nature"], "volume": "615", "page": "244-250",
           "updated-by": [{"type": "retraction"}, {"type": "correction"}]}
CULTURE = {"title": ["The Curtain Within: Haida Social and Mythical Discourse"], "DOI": "10.7202/1",
           "author": [{"given": "J.", "family": "Smith"}], "issued": {"date-parts": [[2021]]},
           "container-title": ["Culture"], "volume": "10", "page": "125-126"}
RECORDS = [PBE, PAW, HYDRIDE, CULTURE]


@pytest.fixture(autouse=True)
def services(monkeypatch):
    def get(service, url, params, accept, timeout):
        if service == "Crossref":
            return httpx2.Response(200, text=json.dumps({"message": {"items": RECORDS}}))
        for record in RECORDS:
            if url.lower().endswith(record["DOI"].lower()):
                return httpx2.Response(200, text=json.dumps(record))
        raise web.ServiceError("doi.org returned an error (404).", 404)

    monkeypatch.setattr(web, "_get", get)


def _one(text):
    return next(check.check([text]))


@pytest.mark.parametrize("text", [
    "J. P. Perdew, K. Burke, and M. Ernzerhof, Phys. Rev. Lett. 77, 3865 (1996).",
    "Perdew et al., PRL 77, 3865 (1996)",
    "Perdew JP, Burke K, Ernzerhof M. Generalized gradient approximation made simple. Phys Rev Lett. 1996;77(18):3865-8.",
    "Blochl, P.E. Projector augmented-wave method, Phys. Rev. B 1994",
    "https://doi.org/10.1103/PhysRevB.50.17953",
    r'@article{a, author={Bl{\"o}chl, P. E.}, title={Projector augmented-wave method}, journal={Phys. Rev. B}, '
    r'volume=50, pages={17953--17979}, year=1994}',
])
def test_real_references_are_found(text):
    result = _one(text)
    assert (result.status, result.notes) == (check.FOUND, ())


@pytest.mark.parametrize("text, note", [
    ("P. E. Blöchl, Projector augmented-wave method, Phys. Rev. B 50, 17953 (1993).", "The year differs"),
    ("P. E. Blöchl, Projector augmented-wave method, Phys. Rev. B 51, 17953 (1994).", "Volume or page differ"),
    ("G. Kresse, K. Burke, Generalized gradient approximation made simple, Phys. Rev. Lett. 77, 3865 (1996)", "first author"),
    ("J. P. Perdew, Accurate hybrid functionals describe magnetic layers, Phys. Rev. Lett. 77, 3865 (1996)", "title differs"),
])
def test_wrong_details_are_named(text, note):
    result = _one(text)
    assert result.status == check.PARTLY and note in result.notes[0]


@pytest.mark.parametrize("text", [
    "Q. Author, Quantum neural networks for MXene phonons, Nature Materials 21, 1234 (2022)",
    "J. P. Perdew et al., Phys. Rev. Lett. 78, 3865 (1996)",
    "J. Smith, Ferromagnetism of Sc2C layers, J. Phys. Chem. C 125, 4567 (2021), https://doi.org/10.1021/acs.jpcc.1c9",
])
def test_invented_references_are_not_found(text):
    result = _one(text)
    assert (result.status, result.record) == (check.NOT_FOUND, None)


def test_doi_of_another_paper_or_of_none():
    notes = _one("A. Smith, Magnetic MXenes, Phys. Rev. Lett. 120, 1 (2018), doi:10.1103/PhysRevLett.77.3865").notes
    assert "belongs to another publication: Perdew" in notes[0]
    result = _one("P. E. Blöchl, Projector augmented-wave method, Phys. Rev. B 50, 17953 (1994). doi:10.1103/wrong")
    assert result.status == check.PARTLY and "does not exist" in result.notes[0]


def test_retraction_is_shown():
    result = _one("N. Dasenbrock-Gammon et al., Evidence of near-ambient superconductivity in a N-doped lutetium "
                  "hydride, Nature 615, 244 (2023)")
    assert result.status == check.FOUND and "retracted" in result.notes[0]
    assert not str(result.record).startswith("RETRACTED")


def test_no_answer_is_not_the_same_as_not_found(monkeypatch):
    def fail(*_):
        raise web.ServiceError("Crossref returned an error (503).", 503)

    monkeypatch.setattr(web, "_get", fail)
    assert _one("P. E. Blöchl, Phys. Rev. B 50, 17953 (1994)").status == check.NOT_CHECKED
    assert _one("https://doi.org/10.1103/PhysRevB.50.17953").status == check.NOT_CHECKED


def test_lists_are_split():
    assert len(check.split("[1] First paper of someone,\n  second line 1996\n[2] Second paper, 1997")) == 2
    assert len(check.split("1. First paper of someone\n2. Second paper of someone")) == 2
    assert len(check.split("First paper of someone\nSecond paper of someone")) == 2
    assert len(check.split("First paper\nof someone\n\nSecond paper of someone")) == 2
    assert len(check.split("@article{a, title={One two}}\n@book{b, title={Three}}")) == 2
    assert check.split(" \n\n") == []


def test_check_on_the_page(database):
    app = _open("literature")
    app.text_area[0].input("P. E. Blöchl, Phys. Rev. B 50, 17953 (1994)\nQ. Author, Invented words of nobody, Nature 1, 2 (2022)")
    next(b for b in app.button if b.label == "Check").click().run()
    assert not app.exception
    text = " ".join(m.value for m in app.markdown)
    assert "1. Found" in text and "2. Not found" in text and "Search by hand" in text
