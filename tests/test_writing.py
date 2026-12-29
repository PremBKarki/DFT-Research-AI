"""Phase 8: manuscripts, references and the writing agent."""

import io
import json
import zipfile

import pytest

from agents import writing_agent
from core.config import get_settings
from core.llm import LLMError, get_provider
from database import library, manuscripts, results
from tests import fake_claude
from tests.test_dft_pages import _open, _press
from tools import latex, literature_search, references
from tools import manuscript as ms
from tools import material_comparison as mc
from tools.equations import EQUATIONS
from ui.pages.writing import _files, _zip, readable

BIB = ("@article{Müller_2011, title={Two‐Dimensional Crystals of Ti\n   <sub>3</sub>\n   AlC\n"
       "   <sub>2</sub> &amp; MXene}, volume={23}, url={http://x_y}, DOI={10.1/a_b}, "
       "author={Müller, A. and Li, B.}, year={2011}, month=Aug, pages={4248–4253} }")


def paper(number=3, **changes):
    return {"id": number, "title": "Two-Dimensional Crystals", "authors": "A. Müller",
            "year": 2011, "venue": "J", "doi": f"10.1/{number}", "bibtex": BIB, **changes}


def data():
    rows = [("Sc2C", "Formation energy", -0.5, mc.USER), ("Sc4N3", "Formation energy", -1.5, mc.USER),
            ("Sc2C", "Space group", "P-3m1", mc.USER), ("Sc2C", "Band gap", 1.8, mc.DATABASE)]
    found = {i: mc.with_id(mc.make(m, p, v, s, method="PBE, 520 eV", reference="run_1", form="Layer"),
                           i, "")
             for i, (m, p, v, s) in enumerate(rows, 1)}
    return ms.Data(found, ms.prepare_papers([paper()]))


def texts(findings, level="problem"):
    return " ".join(f.text for f in findings if f.level == level)


# References ------------------------------------------------------------------------------


def test_bibtex_is_cleaned():
    entry = references.clean(references.unique_keys([BIB])[0])
    assert entry.startswith("@article{Muller_2011,")
    assert "of {Ti$_{3}$AlC$_{2}$} \\& {MXene}}," in entry
    assert "pages = {4248--4253}" in entry and "month = aug" in entry and "url" not in entry
    escaped = r"@article{A, title={{$\less$}i{$\greater$}Sc{$\less$}/i{$\greater$} {G}as}, year=2020}"
    assert "title = {Sc {G}as}" in references.clean(escaped)


def test_fields_with_nested_braces():
    found = references.fields('@misc{k, title = {A {B {C}} D}, note="x {y} z", year = 2020}')
    assert found == {"title": "A {B {C}} D", "note": "x {y} z", "year": "2020"}


def test_keys_stay_the_same_when_papers_are_added():
    first = ms.prepare_papers([paper(3)])
    both = ms.prepare_papers([paper(5), paper(3), paper(4, bibtex="")])
    assert both[3]["key"] == first[3]["key"] and 4 not in both
    assert both[5]["key"] == "Muller_2011_2"


# Codes -----------------------------------------------------------------------------------


def test_codes_become_values():
    text = ms.fill("E: [[R1]], [[D1-2]], [[Q1-2]], [[R3]] [[P3]]. 5% more, μ", data())
    assert text == ("E: $-$0.500~eV/atom, 1.000~eV/atom, 66.7\\%, $P\\bar{3}m1$ "
                    "\\cite{Muller_2011}. 5\\% more, \\ensuremath{\\mu}")
    assert "(missing: R9)" in ms.fill("[[R9]]", data())


@pytest.mark.parametrize("text, message", [
    ("[[R9]]", "not selected"), ("[[P9]]", "not selected"), ("[[D1-4]]", "cannot be subtracted"),
    ("[[X]]", "unknown code"), ("[[R1", "not closed"), (r"\cite{Smith2020}", "not one of"),
    (r"\ref{fig:x}", "no matching"), (r"\input{C:/secret}", "not allowed"),
    (r"\write18{dir}", "not allowed"), (r"\csname input\endcsname", "not allowed"),
    (r"\begin{filecontents}", "Only equations"), ("^^5cinput", "Only equations"),
    ("{a", "brackets"), ("$x", "$ sign")])
def test_problems_are_found(text, message):
    assert message in texts(ms.check(text, data()))


def test_invented_numbers_are_reported():
    good = (r"Sc$_4$N$_3$, Sc2C, HSE06, C$_{11}$ and P-3m1 in 2D with a cutoff of 520 eV and "
            r"$10^{-3}$: [[R1]] \ref{tab:x}\label{tab:x} [[P3]]")
    assert "do not come from your data: 10." in texts(ms.check(good, data()), "warning")
    assert ms.check(good.replace("$10^{-3}$", ""), data())[0].level == "good"
    assert "0.73, 12." in texts(ms.check("It is 0.73 eV with 12 atoms.", data()), "warning")
    assert ms.check("A 12 x 12 grid.", data(), "k-points 12 12 1")[0].level == "good"
    assert "plain text" in texts(ms.check("Li et al. showed", data()), "warning")


# Storage and agent -----------------------------------------------------------------------


def test_sections_keep_the_previous_version(database):
    number = manuscripts.create(database, "T")
    manuscripts.write_section(database, number, "Abstract", "one")
    manuscripts.write_section(database, number, "Abstract", "two", "claude")
    saved = manuscripts.load(database)[number]
    assert (saved["sections"], saved["previous"], saved["models"]) == (
        {"Abstract": "two"}, {"Abstract": "one"}, {"Abstract": "claude"})
    with pytest.raises(ValueError, match="title"):
        manuscripts.create(database, " ")


def test_agent_gets_codes_and_unconfirmed_items_stay_out(claude):
    analysis = {"title": "Two-dimensional  crystals", "methods": [], "conclusions": [], "results": [
        {"material": "Sc2C", "value": "1", "checked": True, "quote": "q", "page": 1},
        {"material": "Sc2C", "value": "9.99", "checked": False, "quote": "q", "page": 1}]}
    facts = ms.facts(data(), {"tab:comparison": "Table"}, [analysis])
    assert facts["papers"][0]["content"]["results"] == [{"material": "Sc2C", "value": "1"}]
    text, model = writing_agent.draft(get_provider(get_settings()), "Abstract", facts, "my note")
    assert text and model == "claude-opus-5-6"
    body = claude.requests[0]["body"]
    sent = body["messages"][0]["content"]
    assert "[[R1]]" in sent and "my note" in sent and "Write the section Abstract" in sent
    assert "never the values" in body["system"]


def test_incomplete_draft_is_refused():
    class Cut:
        def stream(self, system, messages):
            from core.llm import Completion

            yield "The energy"
            yield Completion("m", 1, 1, True)

    with pytest.raises(LLMError, match="before its end"):
        writing_agent.draft(Cut(), "Abstract", {})


# Files -----------------------------------------------------------------------------------


def details(**changes):
    return manuscripts.EMPTY | {
        "title": "Sc$ & Co_1", "authors": "A. Müller", "affiliation": "Dept. #1",
        "materials": ["Sc2C", "Sc4N3"], "sources": list(mc.SOURCES), "forms": list(mc.FORMS),
        "papers": [3], "figures": ["Formation energy"], "equations": list(EQUATIONS),
        "sections": {
            "Abstract": "Sc$_2$C has [[R1]], “100%” – α and Å in $a = 3$ Å.",
            "Results and discussion": "See Table~\\ref{tab:comparison}, Fig.~\\ref{fig:formation-"
                                      "energy}, Eq.~\\eqref{eq:cohesive}: [[D1-2]] ([[Q1-2]]), "
                                      "[[R3]], [[R4]] [[P3]].\n\\begin{equation}E = mc²\\end{equation}",
        }, **changes}


def test_manuscript_files():
    files = _files(details(), data())
    assert set(files) == {"manuscript.tex", "references.bib", "results.csv",
                          "figures/formation-energy.pdf"}
    source = files["manuscript.tex"].decode()
    assert r"\title{Sc\$ \& Co\_1}" in source and "[[" not in source
    assert source.count(r"\label{tab:comparison}") == 1
    assert zipfile.ZipFile(io.BytesIO(_zip(files))).testzip() is None
    uncited = details(sections={"Abstract": "No citation"})
    assert "references.bib" not in _files(uncited, data())


@pytest.mark.skipif(not latex.available(), reason="needs MiKTeX or TeX Live")
@pytest.mark.parametrize("report", [False, True])
def test_pdf_is_created(report):
    from pypdf import PdfReader

    pdf = latex.to_pdf(_files(details(), data(), report))
    text = "".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages)
    assert "0.500" in text and "??" not in text and "[?]" not in text
    assert report or "Two-dimensional crystals of" in text


@pytest.mark.skipif(not latex.available(), reason="needs MiKTeX or TeX Live")
def test_latex_errors_are_explained():
    with pytest.raises(latex.LatexError, match="Undefined control sequence"):
        latex.to_pdf({"manuscript.tex": b"\\documentclass{article}\\begin{document}\\nope"})


def test_preview_shows_no_outside_content():
    text = readable(r"\textbf{A} \cite{x} 5\% ![i](http://x) <img> \text{\AA{}} \ensuremath{\mu}")
    assert text == "**A** [x] 5% ![i] (http://x) &lt;img> Å $\\mu$"


# Page ------------------------------------------------------------------------------------


def test_write_a_manuscript(database, claude, monkeypatch):
    results.save(database, [mc.make("Sc2C", "Band gap", 1.8, mc.USER, reference="run", form="Layer")])
    monkeypatch.setattr(literature_search, "bibtex", lambda doi: BIB)
    monkeypatch.setattr(fake_claude, "ANSWER", ["The gap is [[R1]] ", "[[P1]], not 7.77 eV."])
    app = _open("writing")
    app.text_input[0].set_value("Gaps")
    app = _press(app, "Create")
    next(t for t in app.text_input if t.label == "Add a paper by DOI").set_value(
        "https://doi.org/10.1/a")
    app = _press(app, "Add")
    assert not app.exception and library.references(database)[0]["doi"] == "10.1/a"
    next(m for m in app.multiselect if m.label == "Materials").set_value(["Sc2C"])
    next(m for m in app.multiselect if m.label.startswith("Papers")).set_value([1])
    app = _press(app, "Save content")
    app = _press(app, "Write a draft")
    assert not app.exception
    assert any("7.77" in item.value for item in app.warning)
    assert manuscripts.load(database)[1]["sections"] == {}  # not accepted yet
    app = _press(app, "Use this draft")
    assert not app.exception and not app.error
    assert manuscripts.load(database)[1]["sections"]["Abstract"].startswith("The gap is [[R1]]")
    assert any("1.800" in item.value for item in app.markdown)
    assert any("Drafted with AI: Abstract" in item.value for item in app.info)
    results.set_hidden(database, [1], True)  # an outdated result blocks the export
    app = app.run()
    assert not app.exception
    assert any("Correct the problems" in item.value for item in app.error)
    assert json.dumps(manuscripts.load(database)[1])
