"""Phase 5 pages, plots and agents."""

import json

import numpy as np
import pytest

from core.agent_manager import AGENTS, load_agent
from core.config import get_settings
from core.llm import get_provider
from tests.test_dft_pages import _open, _press
from tests.test_properties import OUTCAR, band_yaml, cubic
from tools import band_analysis, dos_analysis, optical_analysis
from ui.plots import Line, Plot, branches, export, to_csv

SETTINGS = {"formula": "Sc2C", "functional": "GGA", "ISMEAR": 0}


def _folder(database, name):
    folder = database.parent / "calculations" / name
    folder.mkdir(parents=True)
    return folder


def _dataset(app, column="Value"):
    return next(d.value for d in app.dataframe if column in d.value)


def _bands(metal):
    k = np.array([[0, 0, 0], [0.1, 0, 0], [0.2, 0, 0], [0.3, 0, 0]])
    top = np.array([0.0, 0.2, 0.4, 2.5 if metal else 0.5])
    energies = {"all": np.stack([top, np.array([1.0, 1.1, 1.2, 2.6])], axis=1)}
    return band_analysis.Bands(
        k, np.arange(4) / 10, [], [(0.0, "Γ"), (0.3, "M")], energies, 1.0, 2.0, True,
        band_analysis.find_gap(energies, 2, 2, k), {"all": None}, SETTINGS)


@pytest.mark.parametrize("metal", [True, False])
def test_band_structure_page(database, monkeypatch, metal):
    (_folder(database, "Sc2C") / "vasprun.xml").write_text("x")
    monkeypatch.setattr(band_analysis, "read_bands", lambda folder: _bands(metal))
    app = _press(_open("electronic"), "Analyze")
    assert not app.exception
    values = _dataset(app).set_index("Quantity")["Value"]
    assert values["Band gap"] == ("Not available" if metal else "0.5000")


def test_dos_page(database, monkeypatch):
    (_folder(database, "Sc2C") / "vasprun.xml").write_text("x")
    grid = np.linspace(-8, 8, 200)
    spins = {"up": grid * 0 + 2, "down": grid * 0 + 1}
    report = dos_analysis.Dos(grid, 1.0, spins, {"Sc": {"s": spins, "d": spins}},
                              {"up": 2.0, "down": 1.0}, SETTINGS)
    monkeypatch.setattr(dos_analysis, "read_dos", lambda folder: report)
    app = _open("electronic")
    app.button(key="dos_run").click().run()
    app.radio(key="dos_kind").set_value("By orbital").run()
    assert not app.exception
    assert any("33 %" in item.value for item in app.success)


def test_magnetic_page_and_agent(database, claude):
    for name, second, total, energy in (("FM", "0.900", "2.0", "-40.0"),
                                        ("AFM", "-0.900", "0.0", "-40.1")):
        (_folder(database, name) / "OUTCAR").write_text(OUTCAR.format(
            first="0.900", second=second, total=total, energy=energy, encut="520.0"))
    app = _press(_open("magnetic"), "Analyze")
    app.multiselect[0].set_value(["AFM", "FM"]).run()
    app = _press(app, "Compare")
    assert not app.exception
    assert _dataset(app, "pattern")["calculation"].tolist() == ["AFM", "FM"]
    app.button(key="FormSubmitter:comparison_question-Ask").click().run()
    assert not app.exception
    facts = claude.requests[0]["body"]["messages"][0]["content"]
    facts = json.loads(facts.split("<facts>\n")[1].split("\n</facts>")[0])
    assert facts["comparison"][1]["relative_mev_per_fu"] == pytest.approx(50)


def test_magnetic_comparison_names_the_file_with_a_problem(database):
    for name in ("good", "broken"):
        (_folder(database, name) / "OUTCAR").write_text(OUTCAR.format(
            first="0.900", second="0.900", total="2.0", energy="-40.0", encut="520.0"))
    file = database.parent / "calculations" / "broken" / "OUTCAR"
    file.write_text(file.read_text().split(" magnetization (x)")[0])
    app = _open("magnetic")
    app.multiselect[0].set_value(["broken", "good"]).run()
    app = _press(app, "Compare")
    assert not app.exception
    assert any(item.value.startswith("broken: ") for item in app.error)


def test_mechanical_page_with_typed_matrix():
    app = _open("mechanical")
    app.radio[0].set_value("Typed matrix").run()
    text = "\n".join(" ".join(map(str, row)) for row in cubic(165.7, 63.9, 79.6))
    app.text_area[0].set_value(text).run()
    assert not app.exception and not app.error
    app.number_input[0].set_value(20.0).run()  # the same numbers as a layer
    assert not app.exception and not app.error


def test_dynamical_page(database):
    folder = _folder(database, "phonons")
    band_yaml(folder / "band.yaml", [[0, 0, 0], [1, 2, 3], [-2, 3, 4]])
    (folder / "total_dos.dat").write_text("# Sigma\n-2 0.1\n0 0\n4 1\n")
    app = _press(_open("dynamical"), "Analyze")
    assert not app.exception
    assert any("dynamically unstable" in item.value for item in app.error)


@pytest.mark.parametrize("height", [None, 24.0])
def test_optical_page(database, monkeypatch, height):
    (_folder(database, "Sc2C") / "vasprun.xml").write_text("x")
    energy = np.linspace(0, 20, 100)
    report = optical_analysis.Optics(energy, np.full((100, 3), 3.0), np.full((100, 3), 4.0),
                                     height, True, SETTINGS)
    monkeypatch.setattr(optical_analysis, "read_optics", lambda folder: report)
    app = _press(_open("optical"), "Analyze")
    assert not app.exception
    assert "Drude" in app.error[0].value
    assert ("Absorbance of the layer" in app.selectbox[1].options) == (height is not None)
    for kind in app.selectbox[1].options:
        app.selectbox[1].set_value(kind).run()
        assert not app.exception


def test_transport_page(database):
    text = "#  Ef[Ry] T[K] N DOS S[V/K] sigma/tau0 RH kappae/tau0 cv chi\n"
    text += "".join(f"{mu} {t} 40 1 1E-4 1E19 0 1E14 0 0\n" for mu in (-0.1, 0, 0.1)
                    for t in (300, 600))
    (_folder(database, "bt") / "x.trace").write_text(text)
    app = _press(_open("transport"), "Analyze")
    assert not app.exception
    table = _dataset(app, "Seebeck coefficient (μV/K)")
    assert table["Seebeck coefficient (μV/K)"][0] == pytest.approx(100)


def test_bad_files_give_a_message(database):
    folder = _folder(database, "broken")
    for name in ("vasprun.xml", "OUTCAR", "band.yaml", "x.trace"):
        (folder / name).write_text("not a result")
    for page in ("electronic", "magnetic", "mechanical", "dynamical", "optical", "transport"):
        app = _press(_open(page), "Analyze")
        assert not app.exception, page
        assert app.error, page


def test_plot_files():
    x, y = branches(np.arange(4.0), np.arange(8.0).reshape(4, 2), [2])
    assert np.isnan(y).sum() == 4  # two bands, two path parts
    plot = Plot("", "E (eV)", [Line("a", x, y), Line("b", x, y, 1, "dash")],
                ticks=[(0.0, "Γ"), (3.0, "M")], zero_y=True)
    starts = {"png": b"\x89PNG", "pdf": b"%PDF", "svg": b"<?xml"}
    for kind, start in starts.items():
        assert export(plot, kind).startswith(start)
    assert "a,0.0,0.0" in to_csv(plot).decode("utf-8-sig")


def test_plots_do_not_use_the_unsafe_json_library(database, monkeypatch):
    import orjson

    def refuse(*_, **__):
        raise AssertionError("orjson was used")

    monkeypatch.setattr(orjson, "dumps", refuse)
    folder = _folder(database, "phonons")
    band_yaml(folder / "band.yaml", [[0, 0, 0], [1, 2, 3], [2, 3, 4]])
    app = _press(_open("dynamical"), "Analyze")
    assert not app.exception and app.get("plotly_chart")


def test_property_agents_use_the_shared_rules(claude):
    provider = get_provider(get_settings())
    modules = [agent.module for agent in AGENTS if agent.phase == 5]
    assert len(modules) == 7
    for module in modules:
        assert load_agent(module).respond(provider, "{}", "Hello")
        assert "never estimate it" in claude.requests[-1]["body"]["system"]
