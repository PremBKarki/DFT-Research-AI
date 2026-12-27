"""Phase 7: collecting and comparing results."""

import json
import sqlite3

import numpy as np
import pytest
from pymatgen.core import Lattice, Structure
from pymatgen.io.vasp import Poscar

from core.llm import Completion
from database import library, results
from tests.test_dft_pages import _open, _press
from tests.test_energy import SLAB, outcar
from tests.test_properties import OUTCAR as MAGNETIC
from tests.test_properties import band_yaml
from tools import calculation_summary as summary
from tools import material_comparison as mc
from tools.materials_database import Material
from ui.plots import Line, Plot, export, interactive, to_csv

ROCKSALT = Structure.from_spacegroup(
    "Fm-3m", Lattice.cubic(4.5), ["Sc", "N"], [[0, 0, 0], [0.5, 0.5, 0.5]])


def entry(structure, **changes):
    values = {
        "source": "OQMD", "entry": "1", "url": "https://oqmd.org/1", "kind": None, "method": "PBE",
        "space_group": None, "a": 1.0, "b": 1.0, "c": 1.0, "atoms": len(structure),
        "formation_energy": -2.0, "hull_distance": 0.0, "band_gap": None,
        "cell": (structure.lattice.matrix.tolist(), [s.specie.symbol for s in structure],
                 structure.cart_coords.tolist()), **changes}
    return Material(**values)


def texts(findings, level="warning"):
    return " ".join(f.text for f in findings if f.level == level)


# Results ---------------------------------------------------------------------------------


@pytest.mark.parametrize("written, expected", [
    ("N3Sc4", "Sc4N3"), ("Sc8N6", "Sc4N3"), ("Sc2C", "Sc2C"), ("O2CSc2", "Sc2CO2"),
    ("Sc2C(OH)2", "Sc2CO2H2"), ("C2F2Sc3", "Sc3C2F2")])
def test_one_name_per_material(written, expected):
    assert mc.name(written) == expected


def test_typed_values_keep_their_digits():
    def value(text, unit="Å", **details):
        return mc.typed("Sc2C", "Lattice parameter a", text, unit, mc.EXPERIMENT,
                        reference="doi", **details)

    assert (value("3.30").value, value("3.30").shown) == (3.3, "3.30")
    assert (value("3.21(2)").value, value("3.21(2)").shown) == (3.21, "3.21(2)")
    assert value("3.21 ± 0.02").value == 3.21
    nm = value("0.330", "nm", note="300 K")
    assert (nm.value, nm.shown) == (pytest.approx(3.3), "3.30")
    assert nm.note == "300 K; converted from 0.330 nm"
    assert mc.typed("ScN", "Formation energy", "−0.50", "eV/atom", mc.USER).value == -0.5
    kj = mc.typed("ScN", "Formation energy", "-192.97", "kJ/mol of atoms", mc.USER)
    assert kj.shown == "-2.0000"


@pytest.mark.parametrize("text, source, reference, message", [
    ("about 3", mc.EXPERIMENT, "doi", "Write a number"), ("", mc.EXPERIMENT, "doi", "Enter a value"),
    ("3.2", None, "doi", "Choose where"), ("3.2", mc.THEORY, " ", "Enter a reference"),
    ("nan", mc.USER, "", "Write a number")])
def test_unclear_entries_are_refused(text, source, reference, message):
    with pytest.raises(ValueError, match=message):
        mc.typed("Sc2C", "Lattice parameter a", text, "Å", source, reference=reference)


def test_storage_hides_instead_of_deleting(database):
    one = mc.make("ScN", "Band gap", 0.9, mc.USER, reference="run")
    text = mc.make("ScN", "Space group", "Fm-3m", mc.USER, reference="run")
    assert results.save(database, [one, text, one]) == 2
    saved = results.load(database)
    assert (saved[0].value, saved[1].value, saved[1].shown) == (0.9, None, "Fm-3m")
    results.set_hidden(database, [saved[0].id], True)
    assert [r.property for r in results.load(database)] == ["Space group"]
    assert results.load(database, hidden=True)[0].shown == "0.900"
    assert results.save(database, [one]) == 1  # shown again, not doubled
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT count(*) FROM results").fetchone()[0] == 2


# Structures ------------------------------------------------------------------------------


def test_lattice_does_not_depend_on_the_cell():
    for cell in (ROCKSALT, ROCKSALT.get_primitive_structure(), ROCKSALT * (2, 1, 1)):
        form, values = mc.describe_structure(cell)
        assert (form, values["Space group"]) == ("Bulk", "Fm-3m")
        assert values["Lattice parameter a"] == pytest.approx(4.5, abs=1e-4)
        assert values["Volume per atom"] == pytest.approx(4.5**3 / 8)


def test_layer_has_no_c_parameter():
    for cell in (SLAB, SLAB * (2, 2, 1)):
        form, values = mc.describe_structure(cell)
        assert form == "Layer" and "Lattice parameter c" not in values
        assert values["Lattice parameter a"] == pytest.approx(3.0, abs=1e-4)
        assert values["Layer thickness"] == pytest.approx(2.4)


def test_database_entry():
    found = {r.property: r for r in
             mc.from_database(entry(ROCKSALT.get_primitive_structure()), "2026-01-01")}
    assert found["Lattice parameter a"].shown == "4.500"
    assert found["Energy above hull"].shown == "0.000"
    assert "Band gap" not in found  # missing is not zero
    assert {r.material for r in found.values()} == {"ScN"}
    assert found["Formation energy"].reference == "OQMD 1"
    with pytest.raises(ValueError, match="no atom positions"):
        mc.from_database(entry(ROCKSALT, cell=None), "2026-01-01")


# Comparison ------------------------------------------------------------------------------


def sample():
    return [
        mc.make("Sc2C", "Formation energy", -0.5, mc.USER, method="PBE", reference="run_1",
                form="Layer"),
        mc.make("Sc2C", "Formation energy", -0.6, mc.DATABASE, method="r2SCAN",
                reference="MP mp-1", form="Layer"),
        mc.make("Sc4N3", "Formation energy", -1.5, mc.USER, method="PBE", reference="50%_a&b",
                form="Bulk"),
        mc.make("Sc2C", "Space group", "P-3m1", mc.USER, method="PBE", reference="run_1",
                form="Layer"),
    ]


def test_sources_stay_separate():
    rows = mc.overview(sample(), ["Sc4N3", "Sc2C"])
    assert [(r["Property"], r["Source"], r["Sc4N3"], r["Sc2C"]) for r in rows] == [
        ("Space group", mc.USER, "–", "P-3m1"),
        ("Formation energy (eV/atom)", mc.USER, "-1.500", "-0.500"),
        ("Formation energy (eV/atom)", mc.DATABASE, "–", "-0.600")]


def test_deviation_from_a_reference():
    row, = mc.deviations(sample(), mc.DATABASE, {})
    assert row["difference"] == pytest.approx(0.1)
    assert row["percent"] == pytest.approx(100 / 6)
    zero = [mc.make("ScN", "Energy above hull", v, s, form="Bulk")
            for v, s in ((0, mc.DATABASE), (0.1, mc.USER))]
    assert mc.deviations(zero, mc.DATABASE, {})[0]["percent"] is None


def test_different_phases_are_not_compared():
    def results(database_group):
        return [r for group, value, source in (("P6_3/mmc", 3.8, mc.USER),
                                               (database_group, 5.4, mc.DATABASE))
                for r in (mc.make("ScN", "Space group", group, source, reference="x", form="Bulk"),
                          mc.make("ScN", "Lattice parameter a", value, source, reference="x",
                                  form="Bulk"))]
    other, same = results("Fm-3m"), results("P63/mmc")
    assert mc.deviations(other, mc.DATABASE, mc.phases(other)) == []
    assert "different phases" in texts(mc.assess(other))
    assert mc.deviations(same, mc.DATABASE, mc.phases(same))[0]["phase"] == "Same (P63/mmc)"
    assert "different phases" not in texts(mc.assess(same))


def test_unequal_methods_and_forms_are_reported():
    found = texts(mc.assess(sample()))
    assert "the methods differ (PBE; r2SCAN)" in found
    assert "bulk crystals and of layers are mixed" in found
    clean = [r for r in sample() if r.source == mc.USER and r.material == "Sc2C"]
    assert not texts(mc.assess(clean)) and texts(mc.assess(clean), "good")
    old = mc.make("Sc2C", "Band gap", 0.4, mc.USER, reference="run", method="PBE", form="Layer")
    new = mc.make("Sc2C", "Band gap", 0.5, mc.USER, reference="run", method="PBE", form="Layer")
    assert "several saved values" in texts(mc.assess([old, new]))


def test_latex_table():
    table = mc.to_latex(sample(), ["Sc2C", "Sc4N3"])
    assert r"Property & Sc$_{2}$C & Sc$_{4}$N$_{3}$ \\" in table
    assert r"$P\bar{3}m1$\textsuperscript{1} & -- \\" in table
    assert r"$-$0.500\textsuperscript{1}, $-$0.600" in table
    assert r"This work, PBE, 50\%\_a\&b" in table
    assert mc.escape_latex(r"\input{x}") == r"\textbackslash{}input\{x\}"


def interactive_ticks(plot):
    return interactive(plot).layout.xaxis.ticktext


def test_plot_with_material_names():
    plot = Plot("Material", "Band gap (eV)", [
        Line("Database", np.array([0.0, 1.0]), np.array([0.9, 1.5]), marks="markers", symbol=1)],
        names=["ScN", "Sc2CO2"])
    assert "Database,Sc2CO2,1.5" in to_csv(plot).decode("utf-8-sig")
    assert export(plot, "svg").startswith(b"<?xml")
    ticks = interactive_ticks(plot)
    assert ticks == ("ScN", "Sc<sub>2</sub>CO<sub>2</sub>")


# Calculation folders ---------------------------------------------------------------------


def test_collect_a_folder(tmp_path):
    outcar(tmp_path / "run", {"Sc": 1, "N": 1}, -10.0, u="3.0 0.0")
    Poscar(SLAB).write_file(tmp_path / "run" / "CONTCAR")
    band_yaml(tmp_path / "run" / "band.yaml", [[0.0, 1.0, 2.0], [1.0, 2.0, 3.0], [1.5, 2.5, 3.5]])
    found = summary.collect(tmp_path / "run")
    assert (found.formula, found.form) == ("ScN", "Layer")
    assert found.method == "PBE + U (Sc: 3 eV), 520 eV"
    assert found.values["Lattice parameter a"] == pytest.approx(3.0, abs=1e-4)
    assert "Highest phonon frequency" in found.values and "Dynamical stability" in found.values
    assert "Magnetic moment" not in found.values and "Band gap" not in found.values
    (tmp_path / "empty").mkdir()
    (tmp_path / "empty" / "OUTCAR").write_text("nothing")
    with pytest.raises(ValueError, match="no result"):
        summary.collect(tmp_path / "empty")


def test_unfinished_runs_are_marked(tmp_path):
    outcar(tmp_path / "run", {"Sc": 1, "N": 1}, -10.0)
    path = tmp_path / "run" / "OUTCAR"
    path.write_text(path.read_text().split(" General timing")[0])
    Poscar(SLAB).write_file(tmp_path / "run" / "POSCAR")
    found = summary.collect(tmp_path / "run")
    assert found.notes["Space group"] == (
        "from POSCAR, the starting structure; not final: did not finish")
    assert "not final" in texts(found.findings, "problem")


def test_moment_per_formula_unit(tmp_path):
    (tmp_path / "OUTCAR").write_text(MAGNETIC.format(
        first="-0.900", second="-0.900", total="-2.0000000", energy="-40.0", encut="520.0"))
    found = summary.collect(tmp_path)
    assert found.values["Magnetic order"] == "Ferromagnetic"
    assert found.values["Magnetic moment"] == pytest.approx(1.0)  # 2 units, sign dropped


def test_energy_difference_needs_equal_settings(tmp_path):
    def run(name, atoms, energy, **options):
        outcar(tmp_path / name, atoms, energy, **options)
        return summary.collect(tmp_path / name)

    low, double = run("a", {"Sc": 1, "N": 1}, -10.0), run("b", {"Sc": 2, "N": 2}, -19.6)
    assert summary.relative_energies([low, double])[0] == pytest.approx({"a": 0, "b": 100})
    other = run("c", {"Sc": 1, "N": 1}, -10.0, encut="400.0")
    values, findings = summary.relative_energies([low, other])
    assert values == {} and "ENCUT" in texts(findings, "problem")
    assert summary.relative_energies([low, run("d", {"Sc": 2, "N": 1}, -10.0)])[0] == {}


# Page ------------------------------------------------------------------------------------


def test_folders_to_comparison_and_agent(database, claude):
    root = database.parent / "calculations"
    outcar(root / "ScN", {"Sc": 1, "N": 1}, -10.0)
    Poscar(SLAB).write_file(root / "ScN" / "CONTCAR")
    app = _open("comparison")
    app.multiselect(key="cmp_folders").set_value(["ScN"]).run()
    app = _press(app, "Read")
    app = _press(app, "Add to Material Comparison")
    assert not app.exception and not app.error
    assert any("results added" in item.value for item in app.success)
    saved = {r.property: r for r in results.load(database)}
    assert saved["Lattice parameter a"].shown == "3.000"
    assert saved["Space group"].source == mc.USER
    app = _press(app, "Ask")
    assert not app.exception
    body = claude.requests[0]["body"]
    assert "never estimate it" in body["system"]
    facts = json.loads(body["messages"][0]["content"].split("<facts>\n")[1].split("\n</facts>")[0])
    assert {r["source"] for r in facts["results"]} == {mc.USER}


def test_type_a_result_and_compare_sources(database):
    results.save(database, [mc.make("Sc2C", "Lattice parameter a", 3.36, mc.USER, form="Bulk")])
    app = _open("comparison")
    app.selectbox(key="typed_property").set_value("Lattice parameter a").run()
    fields = {item.label: item for item in app.text_input}
    fields["Material"].set_value("CSc2")
    fields["Value"].set_value("3.20")
    app = _press(app, "Save result")
    assert "Choose where" in app.error[0].value
    for label, value in (("Source", mc.EXPERIMENT), ("Bulk or layer", "Bulk")):
        next(s for s in app.selectbox if s.label == label).set_value(value)
    next(t for t in app.text_input if t.label == "Reference").set_value("doi:10.1/x")
    app = _press(app, "Save result")
    assert not app.exception and not app.error
    table = next(d.value for d in app.dataframe if "percent" in d.value)
    assert table["percent"][0] == pytest.approx(5.0)


def test_only_confirmed_paper_results_are_offered(database):
    item = {"material": "Sc2C", "property": "lattice", "value": "3.31", "unit": "Å",
            "method": "PBE", "page": 4, "quote": "a is 3.31 Å"}
    data = {"title": "On Sc2C", "authors": ["A. Author", "B. Author"], "year": 2024,
            "results": [{**item, "checked": True}, {**item, "value": "9.99", "checked": False}]}
    library.save_analysis(database, "x.pdf", data, Completion("claude", 1, 1, False))
    app = _open("comparison")
    assert not app.exception
    key = next(s.key for s in app.selectbox if s.key and s.key.startswith("paper_"))
    app.selectbox(key=key).set_value("Lattice parameter a").run()
    assert not app.exception
    values = [t.value for t in app.text_input]
    assert "3.31" in values and "9.99" not in str(values)
    assert "A. Author et al., On Sc2C (2024), PDF page 4" in values
    next(s for s in app.selectbox if s.label == "Source").set_value(mc.THEORY)
    _press(app, "Save result")
    assert results.load(database)[0].source == mc.THEORY


def test_formation_energy_is_offered_only_with_equal_settings(database):
    root = database.parent / "calculations"
    outcar(root / "ScN", {"Sc": 1, "N": 1}, -18.0)
    outcar(root / "Sc", {"Sc": 2}, -12.0)
    outcar(root / "N2", {"N": 2}, -16.0)
    outcar(root / "N2_low", {"N": 2}, -16.0, encut="400.0")
    app = _open("formation")
    app.multiselect[0].set_value(["ScN"]).run()
    app.selectbox(key="formation_reference_Sc").set_value("Sc").run()
    app.selectbox(key="formation_reference_N").set_value("N2_low").run()
    assert not app.exception
    assert not any(b.label == "Add to Material Comparison" for b in app.button)
    app.selectbox(key="formation_reference_N").set_value("N2").run()
    app = _press(app, "Add to Material Comparison")
    assert not app.exception
    saved, = results.load(database)
    assert (saved.material, saved.value, saved.method) == ("ScN", -2.0, "PBE, 520 eV")
