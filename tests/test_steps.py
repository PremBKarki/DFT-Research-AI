"""Several steps in one command, three-element diagrams, MBJ gaps, and the AI planner."""

import math

import numpy as np
import pytest

from agents import toolkit_planner
from core.config import get_settings
from core.llm import get_provider
from tests.test_commands import _reply, _say, wurtzite
from tests.test_dft_pages import _open
from tests.test_toolkit import material, nacl, rutile, silicon
from tools import commands, materials_database, materials_search, steps
from tools.materials_database import SearchResult
from tools.structure_analyzer import to_poscar
from ui import plots


@pytest.mark.parametrize("text, crystal, expected", [
    ("GaN, 2x2x1 supercell, remove one Ga, then XRD", "GaN", "2x2x1 supercell, then remove Ga, then XRD"),
    ("1. Find GaN 2. Make a 2x1x1 supercell 3. Substitute one Ga with Al 4. Generate powder XRD pattern", "GaN",
     "2x1x1 supercell, then replace Ga with Al, then XRD"),
    ("Take GaN, make a 2x2x1 supercell and create one Ga vacancy", "GaN", "2x2x1 supercell, then remove Ga"),
    ("XRD of a Ga vacancy in GaN", "GaN", "remove Ga, then XRD"),
    ("XRD of N-doped TiO2", "TiO2", "dope with N, then XRD"),
    ("P-doped Si, then XRD", "Si", "replace Si with P, then XRD"),
    ("nacl 2x2x2 supercell then remove Cl", "NaCl", "2x2x2 supercell, then remove Cl"),
    ("VASP inputs for Cu (111) surface", "Cu", "surface (1 1 1), then VASP inputs"),
    # Without a stated order, the useful one is taken. A stated order stays.
    ("VASP inputs for nitrogen-doped TiO2, 2x2x2 supercell", "TiO2",
     "2x2x2 supercell, then dope with N, then VASP inputs"),
    ("GaN, remove Ga, 2x2x1 supercell", "GaN", "2x2x1 supercell, then remove Ga"),
    ("GaN, remove Ga, then 2x2x1 supercell", "GaN", "remove Ga, then 2x2x1 supercell"),
    ("GaN, XRD, remove Ga, XRD", "GaN", "XRD, then remove Ga, then XRD"),
    ("GaN, 2x2x2 supercell, replace Ga with Al, replace Al with In", "GaN",
     "2x2x2 supercell, then replace Ga with Al, then replace Al with In"),
])
def test_steps_are_read(text, crystal, expected):
    command = commands.read(text)
    assert (command.tool, command.formulas, steps.text(command.steps)) == (commands.STEPS, (crystal,), expected)
    assert commands.read_steps(expected, crystal) == command.steps  # the page reads its own text again


def test_spoken_steps():
    said = "gallium nitride two by two by one supercell then remove one gallium then x-ray diffraction"
    assert steps.text(commands.read(said, True).steps) == "2x2x1 supercell, then remove Ga, then XRD"


@pytest.mark.parametrize("text, problem", [
    ("GaN 2x2x1 supercell, wash the car", "wash the car"),
    ("GaN, 2x2x1 supercell, optimize it with a force field", "optimize"),
    ("GaN, supercell, XRD", "size of the supercell"),
    ("GaN, remove two Ga, XRD", "one atom"),
    ("vacancy in TiO2, then XRD", "atom to remove"),
    ("XRD of GaN, then XRD of AlN", "GaN and AlN"),
    ("interface of GaN and AlN, then XRD", "of its own"),
    ("remove O, then XRD", "Name the crystal"),
    ("XRD of iron oxide with an O vacancy", "iron oxide"),
    ("O vacancy in iron oxide", "iron oxide"),  # not a vacancy in oxygen
    ("12x1x1 supercell of Si, XRD", "1 to 10"),
    ("phonons of Si", "phonons"),
    ("molecular dynamics of water at 300 K", "molecular dynamics"),  # not potassium
    ("Si, " + ", ".join(["XRD"] * 9), "At most 8"),
])
def test_unclear_steps_are_refused(text, problem):
    with pytest.raises(ValueError, match=problem):
        commands.read(text)


def test_steps_build_the_same_crystal_as_the_tools():
    gan = wurtzite(3.19, 5.19, "Ga", 0.377)
    first, second, _ = commands.read("GaN, 2x2x1 supercell, remove Ga, then XRD").steps
    large = steps.apply(gan, first).cells[0].structure
    built = steps.apply(large, second, (first,))
    assert len(large) == 16 and built.cells[0].structure.composition.formula == "Ga7 N8"
    assert "larger supercell" in " ".join(built.notes)  # 2x2x1 is smaller than 10 angstrom
    alone = steps.apply(gan, second)  # without a supercell, one is made and named
    assert "first repeated 4x4x2" in alone.notes[0] and len(alone.cells[0].structure) == 4 * 4 * 2 * 4 - 1
    assert "repeated too" in steps.apply(alone.cells[0].structure, first, (second,)).notes[0]


def test_order_that_would_be_wrong_is_refused():
    supercell, surface = steps.Step("supercell", repeats=(2, 2, 2)), steps.Step("surface", plane=(1, 0, 0))
    with pytest.raises(ValueError, match="surface first"):
        steps.apply(nacl(), surface, (supercell,))
    slab = steps.apply(nacl(), surface).cells[0].structure
    with pytest.raises(ValueError, match="vacuum"):
        steps.apply(slab, supercell, (surface,))


def test_steps_on_the_page(database, monkeypatch):
    app = _say(monkeypatch, "NaCl, XRD, 2x2x2 supercell, remove Cl, XRD, distances, VASP inputs", material(nacl()))
    assert not app.error
    reply = _reply(app).replace("\\:", ":")
    assert "Step 1: The pattern has" in reply
    assert "Step 3: one Cl removed, 63 atoms" in reply and "Nothing is relaxed" in reply
    assert "large cell with the defect" in reply
    assert app.text_input(key="steps_text").value.startswith("XRD, then 2x2x2 supercell")


def test_a_failing_step_stops_the_chain(database, monkeypatch):
    app = _say(monkeypatch, "NaCl, surface (1 0 0), XRD, VASP inputs", material(nacl()))
    assert "vacuum" in app.error[0].value
    assert "Step 2, XRD, did not work" in _reply(app) and "Step 3" not in _reply(app)


def test_the_page_says_what_it_chose_in_a_step(database, monkeypatch):
    app = _say(monkeypatch, "XRD of N-doped TiO2", material(rutile()))
    assert "so I chose O" in _reply(app) and "one O replaced by N" in _reply(app)


# ---- MBJ ----


def test_mbj_gap(database, monkeypatch):
    values = {"_jarvis_jid": "JVASP-1", "_jarvis_optb88vdw_bandgap": 1.9, "_jarvis_mbj_bandgap": 3.1,
              "_jarvis_func": "OptB88vdW"}
    assert materials_database._jarvis("dft_3d_1", values)[0].mbj_gap == 3.1
    missing = materials_database._jarvis("dft_3d_1", values | {"_jarvis_mbj_bandgap": -99999})[0]
    assert missing.mbj_gap is None and missing.band_gap == 1.9
    command = commands.read("highest MBJ band gap with Ga and N")
    assert command.quantity == commands.MBJ_GAP and materials_search._FIELDS[command.quantity] == "mbj_bandgap"
    assert commands.read("highest band gap with Ga and N").quantity == commands.BAND_GAP
    app = _say(monkeypatch, "NaCl", material(nacl(), mbj_gap=8.4))
    assert "5.00 electron volts with OptB88vdW" in _reply(app) and "it is 8.40 electron volts" in _reply(app)
    app = _say(monkeypatch, "NaCl", material(nacl()))
    assert "MBJ" not in _reply(app)


# ---- Three elements ----


def _entry(formula, energy, above):
    return {"id": f"mp-{formula}", "attributes": {
        "chemical_formula_reduced": formula, "_mp_stability": {"gga_gga+u": {
            "formation_energy_per_atom": energy, "energy_above_hull": above}}}}


def _ternary(service, url, params):
    data = {'"Ti","Al"': [_entry("AlTi", -0.4, 0)], '"Ti","N"': [_entry("NTi", -1.8, 0)],
            '"Al","N"': [_entry("AlN", -1.6, 0)], '"Ti","Al","N"': [_entry("AlNTi2", -1.4, 0), _entry("AlN2Ti", -1.5, 0.2)]}
    return {"data": data[params["filter"].split("HAS ALL ")[1].split(" AND")[0]], "meta": {}}


def test_ternary_diagram(database, monkeypatch):
    monkeypatch.setattr(materials_search, "fetch_json", _ternary)
    elements = ("Ti", "Al", "N")
    _, found = materials_search.phases(*elements)
    parts = {p.formula: p.parts for p in found}
    assert parts["AlNTi2"] == {"Ti": 0.5, "Al": 0.25, "N": 0.25} and parts["NTi"] == {"Ti": 0.5, "Al": 0, "N": 0.5}
    corners = [materials_search.place({e: float(e == c) for e in elements}, elements) for c in elements]
    assert np.allclose(corners, [(0, 0), (1, 0), (0.5, math.sqrt(3) / 2)])
    lines = materials_search.tie_lines(found, elements)
    ends = {tuple(np.round(point, 6)) for point in lines if not math.isnan(point[0])}
    places = {p.formula: tuple(np.round(materials_search.place(p.parts, elements), 6)) for p in found}
    assert {places[f] for f in ("AlTi", "NTi", "AlN", "AlNTi2")} < ends and places["AlN2Ti"] not in ends
    # Euler: a triangulation of 7 points, 6 of them on the border, has 12 lines.
    assert sum(math.isnan(x) for x, _ in lines) == 12

    app = _say(monkeypatch, "phase diagram of Ti, Al and N")
    assert "three elements\\: AlNTi2" in _reply(app) and not app.exception
    assert materials_search.tie_lines([], elements)  # only the border
    with pytest.raises(ValueError):
        materials_search.phases("Ti", "Al", "Ti")


def test_triangle_can_be_exported():
    plot = plots.Plot("x", "y", [plots.Line("a", np.array([0, 1.0]), np.array([0, 0.0]))], corners=("Ti", "Al", "N"),
                      notes=[(0.5, 0.0, "Al2Ti")])
    svg = plots.export(plot, "svg").decode()
    assert plots.export(plot, "png")[:4] == b"\x89PNG" and "Ti" in svg


# ---- Planner. The accepted tools are fixed for each goal, as in a benchmark. ----


def _plan(claude, request, *plans):
    claude.plans[:] = [{"topic": "materials", "commands": commands_, "note": "ok"} for commands_ in plans]
    return toolkit_planner.plan(get_provider(get_settings()), request)


def test_every_command_in_the_prompt_can_be_read():
    listed = [line[2:] for line in toolkit_planner.ROLE.split("Properties for")[0].splitlines() if line.startswith("- ")]
    assert len(listed) == 19
    assert {commands.read(text).tool for text in listed} == set(commands.TOOLS) - {commands.MATCH}


def test_plan_is_checked_by_the_app(claude):
    planned, _, model = _plan(claude, "Ga vacancy in gallium nitride, pattern",
                              ["GaN, 2x2x1 supercell, remove Ga, then XRD", "GaN, 2x2x1 supercell, remove Ga, then XRD"])
    assert [(p.tool, p.added) for p in planned] == [(commands.STEPS, ("2x2x1",))]  # no repeats; own choices are named
    assert model and len(claude.requests) == 1


def test_unreadable_plan_is_corrected_once(claude):
    planned, _, _ = _plan(claude, "XRD of salt", ["bake a cake"], ["XRD of NaCl"])
    assert [p.tool for p in planned] == [commands.XRD]
    assert "could not read" in claude.requests[1]["body"]["messages"][0]["content"]
    planned, _, _ = _plan(claude, "XRD of salt", ["bake a cake"])
    assert planned[0].problem and not planned[0].tool and len(claude.requests) == 4  # it stops


def test_incomplete_plan_is_corrected_or_named(claude):
    goal = "VASP input files for N-doped TiO2 in a 2x2x2 supercell"
    short, whole = "TiO2, 2x2x2 supercell, replace O with N", "TiO2, 2x2x2 supercell, replace O with N, then VASP inputs"
    planned, _, _ = _plan(claude, goal, [short], [whole])
    assert [p.text for p in planned] == [whole] and toolkit_planner.left_out(planned, goal) == []
    assert "VASP inputs that the user asked for is missing" in claude.requests[1]["body"]["messages"][0]["content"]
    planned, _, _ = _plan(claude, goal, [short], [short])
    assert toolkit_planner.left_out(planned, goal) == ["VASP inputs"]


def test_single_values_become_one_comparison(claude):
    planned, _, _ = _plan(claude, "Which is denser, PbTe or Bi2Te3?", ["density of PbTe", "XRD of PbTe", "density of Bi2Te3"])
    assert [p.text for p in planned] == ["compare density of PbTe, Bi2Te3", "XRD of PbTe"]
    for quantity in commands._NOT_IN_DATABASE_TOOL:  # each merged command can be read again
        name = quantity.split(" (")[0].lower()
        [merged], _, _ = _plan(claude, "Si or Ge?", [f"{name} of Si", f"{name} of Ge"])
        again = commands.read(merged.text)
        assert (again.formulas, again.quantity) == (("Si", "Ge"), quantity)


def test_copied_example_is_dropped(claude):
    assert _plan(claude, "What is the weather in Kathmandu?", ["Database values of GaN"])[0] == []
    assert len(_plan(claude, "Data of gallium nitride", ["Database values of GaN"])[0]) == 1


@pytest.mark.parametrize("goal, command, fixed", [
    ("Find a hard oxide of silicon", "highest bulk modulus with Si", "highest bulk modulus with Si and O"),
    ("Nitrides of gallium with a gap above 3 eV according to a good functional",
     "materials with Ga and N and band gap above 3", "materials with Ga and N and MBJ band gap above 3"),
    ("Which oxide of zinc has the widest gap, closer to experiment?", "highest band gap with Zn",
     "highest MBJ band gap with Zn and O"),
    ("Which nitride of titanium is the hardest?", "highest hardness with Ti", "highest bulk modulus with Ti and N"),
    ("Hardest nitride of titanium", "hardest material with Ti and N", "stiffest material with Ti and N"),
    ("Is TiN harder than SiC?", "compare hardness of TiN and SiC", "compare bulk modulus of TiN and SiC"),
    ("Stiff silicon compounds without oxygen or lead", "highest bulk modulus with Si",
     "highest bulk modulus with Si without O or Pb"),
    ("Accurate band gaps of GaN and AlN", "compare band gaps of GaN and AlN", "compare MBJ band gaps of GaN and AlN"),
])
def test_clear_mistakes_are_corrected(claude, goal, command, fixed):
    [planned], _, _ = _plan(claude, goal, [command])
    assert planned.text == fixed and planned.corrected and not planned.problem
    assert toolkit_planner.left_out([planned], goal) == [] and len(claude.requests) == 1  # no second question


@pytest.mark.parametrize("goal, command, missing", [
    ("Oxides or nitrides of titanium with a wide gap", "highest band gap with Ti", ["element O", "element N"]),
    ("Stiff compounds of silicon and carbon", "highest bulk modulus with Si", ["element C"]),
    ("Materials with a gap above 9 eV by a good functional", "materials with band gap above 9", ["MBJ band gap"]),
])
def test_unclear_mistakes_are_named(claude, goal, command, missing):
    planned, _, _ = _plan(claude, goal, [command])
    assert planned[0].text == command and not planned[0].corrected
    assert toolkit_planner.left_out(planned, goal) == missing and len(claude.requests) == 2


@pytest.mark.parametrize("goal, command", [
    ("Find a carbide harder than silicon", "highest bulk modulus with C"),
    ("Stiff silicon compounds that aren't oxides", "highest bulk modulus with Si"),
    ("Can I find a zinc semiconductor for 300 K? In which one is the gap widest?", "highest band gap with Zn"),
    ("Which choices of zinc lead to a wide gap?", "highest band gap with Zn"),
    ("Find a good material with zinc and a wide gap", "highest band gap with Zn"),
    ("MBJ band gap of GaN", "Database values of GaN"),
])
def test_right_plans_stay(claude, goal, command):
    [planned], _, _ = _plan(claude, goal, [command])
    assert (planned.text, planned.corrected) == (command, "") and len(claude.requests) == 1
    assert toolkit_planner.left_out([planned], goal) == []


def test_goals_without_a_tool(claude):
    claude.plans[:] = [{"topic": "something else", "commands": ["XRD of GaN"], "note": "weather"}]
    assert toolkit_planner.plan(get_provider(get_settings()), "Weather in Kathmandu?")[0] == []
    with pytest.raises(ValueError, match="phonons"):
        toolkit_planner.plan(get_provider(get_settings()), "Predict the phonons of silicon")
    assert len(claude.requests) == 1  # refused before the AI was asked


def test_planner_on_the_page(claude, database, monkeypatch):
    claude.plans[:] = [{"topic": "materials", "commands": ["XRD of NaCl"], "note": "ok"}]
    app = _say(monkeypatch, "Si", material(silicon()))
    app.text_area[0].input("pattern of table salt and VASP files")
    next(b for b in app.button if b.label == "Plan").click().run()
    assert any("leaves out a part of your goal: VASP inputs" in w.value for w in app.warning)
    assert not app.exception and app.chat_message[0].markdown[0].value == "Si"  # nothing ran by itself
    monkeypatch.setattr(materials_database, "search", lambda _: SearchResult([material(nacl())], []))
    app.button(key="toolkit_plan_0").click().run()
    assert app.chat_message[0].markdown[0].value == "XRD of NaCl" and "The strongest is 2 0 0" in _reply(app)


def test_planner_without_ai(database):
    app = _open("toolkit")
    app.text_area[0].input("pattern of table salt")
    next(b for b in app.button if b.label == "Plan").click().run()
    assert "API key" in app.error[0].value


# ---- A crystal that no database has, as for new monolayers ----


def test_own_file_is_kept_by_a_command(database, monkeypatch):
    app = _say(monkeypatch, "XRD of NaCl")  # the databases find nothing
    assert "No structure of NaCl was found" in _reply(app) and "Upload" in _reply(app)
    app.radio(key="toolkit_source").set_value("Upload").run()
    app.file_uploader(key="toolkit_file").set_value(("POSCAR", to_poscar(nacl()).encode(), "text/plain")).run()
    app.session_state["toolkit_heard"] = "NaCl, 2x2x2 supercell, remove Cl, then XRD"
    app.run()
    assert not app.exception and app.radio(key="toolkit_source").value == "Upload"
    assert _reply(app).startswith("NaCl, POSCAR") and "63 atoms" in _reply(app)
    app.session_state["toolkit_heard"] = "XRD of silicon"  # another crystal comes from the databases
    app.run()
    assert app.radio(key="toolkit_source").value == "Databases" and "No structure of Si" in _reply(app)
