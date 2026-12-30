"""Written and spoken commands, unit conversion, and the tools that need no crystal."""

import hashlib
import json
import zipfile
from contextlib import contextmanager
from types import SimpleNamespace

import numpy as np
import pytest
from pymatgen.core import Lattice, Structure

from tests.test_dft_pages import _open, _press
from tests.test_toolkit import material, nacl, rutile, silicon
from tools import (
    commands, jarvis_table, literature_search, materials_database, materials_search, units, xrd_match,
)
from tools import materials_toolkit as toolkit
from tools.materials_database import SearchResult
from tools.structure_analyzer import StructureError
from tools.web import ServiceError


@pytest.mark.parametrize("text, tool, formulas", [
    ("Show XRD of NaCl.", commands.XRD, ("NaCl",)),
    ("I need VASP inputs for Sc2C(OH)2", commands.INPUTS, ("Sc2C(OH)2",)),
    ("In TiO2, make a vacancy", commands.DEFECT, ("TiO2",)),
    ("distances in Si", commands.RDF, ("Si",)),
    ("Sc2C", commands.DATABASE, ("Sc2C",)),
    ("xrd of silicon", commands.XRD, ("Si",)),
    ("xrd of nacl", commands.XRD, ("NaCl",)),
    ("identify my XRD of TiO2", commands.MATCH, ("TiO2",)),
    ("interface of GaN/AlN", commands.INTERFACE, ("GaN", "AlN")),
    ("band gap of gallium nitride", commands.DATABASE, ("GaN",)),
])
def test_written_commands(text, tool, formulas):
    command = commands.read(text)
    assert (command.tool, command.formulas) == (tool, formulas)


@pytest.mark.parametrize("text, formula, planes", [
    ("surface of copper one one one", "Cu", ((1, 1, 1),)),
    ("surface of titanium dioxide 110", "TiO2", ((1, 1, 0),)),
    ("surface of copper one one minus one", "Cu", ((1, 1, -1),)),
    ("x-ray of n a c l", "NaCl", ()),
    ("X-ray diffraction of NACL", "NaCl", ()),
    ("x-ray diffraction of s c 2 c", "Sc2C", ()),
    ("view sc2n", "Sc2N", ()),
    ("vacancy in tin", "Sn", ()),
    ("band gap of gallium nitride", "GaN", ()),
])
def test_spoken_commands(text, formula, planes):
    command = commands.read(text, spoken=True)
    assert (command.formula, command.planes) == (formula, planes)


def test_settings_in_commands():
    read = commands.read
    assert read("surface of Cu (1 1 -1)").planes == ((1, 1, -1),)
    assert read("GaN (001) on Si (111) interface").planes == ((0, 0, 1), (1, 1, 1))
    assert read("2 by 2 by 1 supercell of silicon", True).repeats == (2, 2, 1)
    vacancy = read("oxygen vacancy in titanium dioxide")
    assert (vacancy.element, vacancy.replacement, vacancy.formula) == ("O", None, "TiO2")
    swap = read("replace oxygen with nitrogen in TiO2")
    assert (swap.element, swap.replacement) == ("O", "N")
    assert read("phase diagram of Ni-Al").elements == ("Ni", "Al")
    assert read("papers about scandium nitride monolayers").text == "ScN monolayers"


@pytest.mark.parametrize("text, spoken, formula", [
    ("XRD of TiN", False, "TiN"), ("xrd of titanium nitride", False, "TiN"),
    ("x-ray of titanium nitride", True, "TiN"), ("TiN", True, "TiN"),
    ("xrd of tin", False, "Sn"), ("XRD of Tin", False, "Sn"),
])
def test_titanium_nitride_is_not_tin(text, spoken, formula):
    assert commands.read(text, spoken).formula == formula


def test_titanium_nitride_in_other_commands():
    assert commands.read("interface of TiN and MgO").formulas == ("TiN", "MgO")
    assert commands.read("papers about TiN films").text == "TiN films"


@pytest.mark.parametrize("text, plane", [
    ("surface of GaN (10-10)", (1, 0, 0)), ("surface of GaN (1 0 -1 0)", (1, 0, 0)),
    ("surface of GaN (11-20)", (1, 1, 0)), ("surface of Al2O3 (0001)", (0, 0, 1)),
    ("surface of GaN 0001", (0, 0, 1)), ("surface of Cu (11-1)", (1, 1, -1)),
    ("surface of Cu (11\u03051)", (1, -1, 1)), ("surface of Cu {111}", (1, 1, 1)),
    ("surface of Cu 111 5 layers", (1, 1, 1)), ("surface of Sc2C(OH)2 001", (0, 0, 1)),
])
def test_planes(text, plane):
    assert commands.read(text).planes == (plane,)
    assert commands.read("surface of gallium nitride one zero minus one zero", True).planes == ((1, 0, 0),)


@pytest.mark.parametrize("text", [
    "surface of Cu (10 -1 0)", "surface of Cu 10 -1 0", "surface of Cu (3 1 10)", "surface of Cu (12)",
    "surface of GaN (1 1 1 1)", "surface of Cu 10-10-1", "interface of GaN (0001) and Si (10 -1 0)",
])
def test_unclear_planes_are_refused(text):
    with pytest.raises(ValueError, match="plane"):
        commands.read(text)


@pytest.mark.parametrize("text, crystal, element, new", [
    ("dope silicon with phosphorus", "Si", None, "P"), ("silicon doped with phosphorus", "Si", None, "P"),
    ("replace silicon with phosphorus", "Si", None, "P"), ("P-doped Si", "Si", None, "P"),
    ("N-doped TiO2", "TiO2", None, "N"), ("nitrogen-doped titanium dioxide", "TiO2", None, "N"),
    ("In-doped ZnO", "ZnO", None, "In"), ("Sc doped TiN", "TiN", None, "Sc"),
    ("replacing O with N in TiO2", "TiO2", "O", "N"), ("replace Ti with O in TiO2", "TiO2", "Ti", "O"),
    ("substitute P for Si in SiC", "SiC", "Si", "P"), ("oxygen vacancy in TiO2", "TiO2", "O", None),
])
def test_doping(text, crystal, element, new):
    command = commands.read(text)
    assert command.tool == commands.DEFECT
    assert (command.formula, command.element, command.replacement) == (crystal, element, new)


@pytest.mark.parametrize("text", ["dope silicon", "dope Si with BN"])
def test_doping_without_an_element_is_refused(text):
    with pytest.raises(ValueError, match="one element"):
        commands.read(text)


def test_likely_site():
    assert toolkit.likely_site(["Ti", "O"], "N") == "O"
    assert toolkit.likely_site(["Ti", "N"], "Sc") == "Ti"
    assert toolkit.likely_site(["Ti", "O"], "") == toolkit.likely_site(["Ti", "O"], "Ar") == "Ti"


def test_searches_in_commands():
    stiff = commands.read("stiffest material with silicon and oxygen", True)
    assert (stiff.tool, stiff.elements, stiff.quantity) == (commands.FIND, ("Si", "O"), commands.BULK)
    assert stiff.highest_first
    gaps = commands.read("materials with Ga and N and band gap between 1 and 3.5")
    assert (gaps.quantity, gaps.low, gaps.high) == (commands.BAND_GAP, 1, 3.5)
    dense = commands.read("compounds of Ti and C with density below 5")
    assert (dense.quantity, dense.low, dense.high) == (commands.DENSITY, None, 5)
    assert not commands.read("lowest formation energy with Sc and N").highest_first


@pytest.mark.parametrize("text, message", [
    ("", "Write or say"), ("xrd of salt", "capital letters"), ("XRD of iron oxide", "iron oxide"),
    ("interface of GaN", "two crystals"), ("phase diagram of Ni", "two or three elements"),
    ("convert 5 apples to pears", "two units"), ("papers", "topic"), ("materials with bulk modulus above 200", "at least one of the elements"),
    ("widest band gap of all materials", "give a limit"), ("compare JVASP-30 and JVASP-1002", "one JARVIS ID"),
])
def test_unclear_commands_are_explained(text, message):
    with pytest.raises(ValueError, match=message):
        commands.read(text)


def test_every_name_is_a_formula():
    for formula in (*commands._COMPOUNDS.values(), *commands._NAMES.values(), *commands._KNOWN.values()):
        materials_database.reduced_formula(formula)


@pytest.mark.parametrize("value, first, second, expected", [
    (1, "eV", "kJ/mol", 96.48533), (1, "Ry", "eV", 13.605693), (1, "eV/Å³", "GPa", 160.21766),
    (1, "eV/Å²", "J/m²", 16.021766), (1, "bohr", "Å", 0.52917721), (1, "Ry/bohr", "eV/Å", 25.711034),
    (300, "K", "meV", 25.85200), (1, "THz", "cm⁻¹", 33.35641), (1, "kcal/mol", "eV", 0.0433641),
    (10, "kbar", "GPa", 1),
])
def test_units(value, first, second, expected):
    assert units.convert(value, first, second) == pytest.approx(expected, rel=1e-6)
    assert units.convert(units.convert(value, first, second), second, first) == pytest.approx(value)


def test_units_are_found_by_their_names():
    assert units.find("electron volts") == "eV" and units.find("meV") == "meV" and units.find("meter") is None
    assert commands.read("5 electron volts to kilojoules per mole", True).units == ("eV", "kJ/mol")
    assert set(units._NAMES.values()) == {unit for sizes in units.tables().values() for unit in sizes}
    with pytest.raises(ValueError, match="different quantities"):
        units.convert(1, "eV", "Å")


def _jarvis(number, gap, prefix="dft_3d"):
    return {"id": f"{prefix}_JVASP-{number}", "attributes": {
        "chemical_formula_reduced": "GaN", "_jarvis_jid": f"JVASP-{number}", "_jarvis_formula": "GaN",
        "_jarvis_optb88vdw_bandgap": gap, "_jarvis_ehull": 0.0}}


def test_property_search_reads_all_pages_and_filters_here(monkeypatch):
    pages = {1: [_jarvis(1, 0.5), _jarvis(2, 3.0), _jarvis(3, -99999), _jarvis(9, 9.0, "surfacedb_Surface")],
             2: [_jarvis(4, "na"), _jarvis(5, 2.0), _jarvis(2, 3.0)]}
    asked = []

    def fetch(service, url, params):
        asked.append(params)
        return {"data": pages[params["page"]], "meta": {"data_returned": 27, "more_data_available": params["page"] < 2}}

    monkeypatch.setattr(materials_search, "fetch_json", fetch)
    result = materials_search.find(("Ga", "N"), commands.BAND_GAP, low=1)
    assert [m.entry for m in result.materials] == ["JVASP-2", "JVASP-5"]
    assert (result.read, result.without_value, result.total) == (5, 2, 27)  # missing is not zero
    assert sorted(params["page"] for params in asked) == [1, 2]
    lowest = materials_search.find(("Ga", "N"), commands.BAND_GAP, highest_first=False)
    assert [m.value for m in lowest.materials] == [0.5, 2.0, 3.0]
    with pytest.raises(ValueError, match="Xx"):
        materials_search.find(("Xx",), commands.BAND_GAP)
    monkeypatch.setattr(materials_search, "fetch_json", lambda *_: {"data": [{}], "meta": {}})
    with pytest.raises(ServiceError):
        materials_search.find(("Ga",), commands.BAND_GAP)


@pytest.mark.parametrize("text, wanted, excluded", [
    ("materials with Si and no O", ("Si",), ("O",)),
    ("highest bulk modulus with silicon without oxygen or nitrogen", ("Si",), ("O", "N")),
    ("materials with Ga, no O, N and band gap above 1", ("Ga",), ("O", "N")),
    ("materials with Ga and N without O and band gap above 1", ("Ga", "N"), ("O",)),
    ("materials without O with Ti", ("Ti",), ("O",)),
    ("lead-free materials with Sn", ("Sn",), ("Pb",)),
    ("materials with Ti but not containing O, and no C", ("Ti",), ("O", "C")),
    ("materials with band gap above 9 without F", (), ("F",)),
    ("materials with Si and O", ("Si", "O"), ()),
])
def test_elements_are_left_out(text, wanted, excluded):
    command = commands.read(text)
    assert (command.tool, command.elements, command.excluded) == (commands.FIND, wanted, excluded)


def test_leaving_out_needs_a_search():
    for text in ("Si without O", "phase diagram of Ti and Al without N"):
        with pytest.raises(ValueError, match="Only a search can leave out"):
            commands.read(text)
    with pytest.raises(ValueError, match="with and without O"):
        commands.read("materials with Si and O without O")


@pytest.mark.parametrize("text, instead", [
    ("compare hardness of TiN and SiC", "compare bulk modulus of TiN and SiC"),
    ("hardest material with W and C", "stiffest material with W and C"),
    ("hard materials with Si", "highest bulk modulus with W and C"),
])
def test_hardness_is_not_answered_with_band_gaps(text, instead):
    with pytest.raises(ValueError, match="no hardness") as error:
        commands.read(text)
    assert str(error.value).endswith(f"You can write: {instead}")
    assert commands.read(instead).quantity == commands.BULK
    assert commands.read("papers about hardness of TiN").tool == commands.PAPERS


def _file(tmp_path, *entries):
    """Write a small file with the form of the official one."""
    archive = tmp_path / "file.zip"
    with zipfile.ZipFile(archive, "w") as file:
        file.writestr("jdft_3d.json", json.dumps([
            {"jid": f"JVASP-{number}", "formula": formula, "typ": "bulk", "spg_symbol": "P1", "bulk_modulus_kv": value,
             "ehull": 0.1, "atoms": "x" * 500} for number, (formula, value) in enumerate(entries, 1)]))
    return archive


def test_table_finds_all_compounds(tmp_path, monkeypatch):
    monkeypatch.setattr(jarvis_table, "_CHUNK", 700)  # entries are cut between two parts
    archive = _file(tmp_path, ("SiC", 212), ("Si", 87), ("SiO2", 320), ("SnO2", 200), ("Fe2SiC", "na"), ("ScN", -99999), ("CoSi", 5))
    table = jarvis_table.path(tmp_path / "data")
    table.parent.mkdir()
    assert jarvis_table.build(archive, table) == 7 and [p.name for p in table.parent.iterdir()] == ["jarvis_3d.db"]

    def fetch(service, url, params):  # the online service is only asked for hull distances
        number = int(params["filter"].removeprefix('id="dft_3d_JVASP-').rstrip('"'))
        if number == 2:
            raise ServiceError("busy")
        return {"data": [{"attributes": {"_jarvis_jid": f"JVASP-{number}", "_jarvis_ehull": 0.3}}] if number != 1 else []}

    monkeypatch.setattr(materials_search, "fetch_json", fetch)

    def find(*elements, **more):
        result = materials_search.find(elements, commands.BULK, table=table, **more)
        assert result.complete
        return [m.formula for m in result.materials], result.without_value

    assert find("Si") == (["SiO2", "SiC", "Si", "CoSi"], 1)
    found = materials_search.find(("Si",), commands.BULK, table=table).materials
    assert [m.hull_distance for m in found] == [0.3, None, None, 0.3]  # never the 0.1 of the file
    assert find("Si", without=("O",)) == (["SiC", "Si", "CoSi"], 1)
    assert find("C", "Si", low=100) == (["SiC"], 1)
    assert find("Si", only=True) == (["Si"], 0)
    assert find("S") == find("Sc", without=("N",)) == find("Co", without=("Si",)) == ([], 0)  # S is not Si; Co is not C and O
    assert find("N") == ([], 1)  # a missing value is not a number
    with pytest.raises(ValueError, match="left out"):
        find("Si", without=("Si",))


def test_table_is_only_made_from_the_whole_official_file(tmp_path, monkeypatch):
    archive = _file(tmp_path, ("SiC", 212))
    content = archive.read_bytes()

    @contextmanager
    def stream(*_, **__):
        yield SimpleNamespace(is_success=True, status_code=200, iter_bytes=lambda: [content[:50], content[50:]])

    monkeypatch.setattr(jarvis_table.httpx2, "stream", stream)
    table = tmp_path / "data" / "jarvis_3d.db"
    with pytest.raises(ServiceError, match="incomplete or was changed"):
        jarvis_table.download(table)
    monkeypatch.setattr(jarvis_table, "SIZE", len(content))
    with pytest.raises(ServiceError, match="incomplete or was changed"):
        jarvis_table.download(table)
    assert not list(table.parent.iterdir())
    monkeypatch.setattr(jarvis_table, "MD5", hashlib.md5(content).hexdigest())
    assert jarvis_table.download(table) == 1 and [p.name for p in table.parent.iterdir()] == ["jarvis_3d.db"]
    with zipfile.ZipFile(archive, "w") as file:
        file.writestr("jdft_3d.json", '[{"jid": "JVASP-1", "formula": "Si"}, {"jid"')
    with pytest.raises(ServiceError, match="could not be made"):
        jarvis_table.build(archive, table)
    assert jarvis_table.rows(table, "bulk_modulus_kv", ("Si",), (), False)[0][1] == "SiC"  # the old table stays


def test_table_on_the_page(database, tmp_path, monkeypatch):
    monkeypatch.setattr(materials_search, "fetch_json", lambda *_: {"data": [_jarvis(1, 2.0)], "meta": {}})
    monkeypatch.setattr(jarvis_table, "download", lambda table: jarvis_table.build(
        _file(tmp_path, ("GaN", 170), ("CaGaN", 180)), table))
    app = _say(monkeypatch, "highest bulk modulus with Ga and N")
    assert "exactly these elements" in app.warning[0].value
    app.button(key="find_download").click().run()
    assert not app.exception and not app.warning and list(app.dataframe[0].value["formula"]) == ["CaGaN", "GaN"]
    assert not [b for b in app.button if b.key == "find_download"]
    app = _say(monkeypatch, "lowest hull distance with Ga and N")
    assert "hull distances are wrong" in app.warning[0].value


def test_search_without_the_table_says_what_is_missing(monkeypatch):
    monkeypatch.setattr(materials_search, "fetch_json", lambda *_: {"data": [_jarvis(1, 2.0)], "meta": {}})
    assert not materials_search.find(("Ga", "N"), commands.BAND_GAP).complete
    assert materials_search.find(("Ga", "N"), commands.BAND_GAP, only=True).complete


def _phase(formula, nickel, energy, above, method="gga_gga+u"):
    return {"id": f"mp-{formula}", "attributes": {
        "chemical_formula_reduced": formula, "elements": ["Al", "Ni"], "elements_ratios": [nickel, 1 - nickel],  # in another order than the elements, as in the database
        "_mp_stability": {method: {"formation_energy_per_atom": energy, "energy_above_hull": above}}}}


NI_AL = [_phase("AlNi", 0.5, -0.6, 0), _phase("AlNi3", 0.75, -0.4, 0), _phase("AlNi2", 2 / 3, -0.4, 0.0667),
         _phase("Al9Ni", 0.1, 0.2, 0.32), _phase("AlNi4", 0.8, -9, 0, "r2scan")]


def test_phase_diagram(monkeypatch):
    monkeypatch.setattr(materials_search, "fetch_json", lambda *_: {"data": NI_AL, "meta": {}})
    method, found = materials_search.phases("Al", "Ni")
    assert method == "GGA / GGA+U" and "AlNi4" not in [p.formula for p in found]  # methods are not mixed
    assert [p.fraction for p in found] == pytest.approx([0.1, 0.5, 2 / 3, 0.75])
    line = materials_search.hull_line(found)
    assert line == [(0, 0), (0.5, -0.6), (0.75, -0.4), (1, 0)]
    x, y = np.array(line).T
    for phase in found:  # the distance to the line is the one that the database gives
        assert phase.formation_energy - np.interp(phase.fraction, x, y) == pytest.approx(
            phase.hull_distance, abs=1e-4)
    assert materials_search.phases("Ni", "Al")[1][0].fraction == pytest.approx(0.25)
    with pytest.raises(ValueError, match="different"):
        materials_search.phases("Ni", "Ni")


def wurtzite(a, c, metal, u):
    return Structure.from_spacegroup("P6_3mc", Lattice.hexagonal(a, c), [metal, "N"],
                                     [[1 / 3, 2 / 3, 0], [1 / 3, 2 / 3, u]])


def test_interface_strains_only_the_film():
    film, substrate = wurtzite(3.11, 4.98, "Al", 0.382), wurtzite(3.19, 5.19, "Ga", 0.377)
    cells = toolkit.interfaces(film, substrate, (0, 0, 1), (0, 0, 1), gap=2.5)
    assert len(cells) == 4  # metal or nitrogen on both sides
    for cell in cells:
        assert cell.structure.lattice.a == pytest.approx(3.19)
        assert cell.facts["Area (Å²)"] == pytest.approx(3.19**2 * np.sqrt(3) / 2)
        strains = cell.facts["Smallest film strain (%)"], cell.facts["Largest film strain (%)"]
        assert strains == pytest.approx([100 * (3.19 / 3.11 - 1)] * 2)
        assert 0 < cell.facts["Film atoms"] < cell.facts["Atoms"] == len(cell.structure)
        height = {s: [x.coords[2] for x in cell.structure if x.specie.symbol == s] for s in ("Al", "Ga")}
        assert min(height["Al"]) > max(height["Ga"])
    with pytest.raises(StructureError, match="No common cell"):
        toolkit.interfaces(film, substrate, (0, 0, 1), (0, 0, 1), misfit=0.5, max_area=20)
    with pytest.raises(StructureError, match="vacuum"):
        toolkit.interfaces(toolkit.slabs(nacl(), (1, 0, 0))[0].structure, substrate, (0, 0, 1), (0, 0, 1))
    with pytest.raises(ValueError):
        toolkit.interfaces(film, substrate, (0, 0, 0), (0, 0, 1))


def _measured():
    """A noisy pattern of NaCl on a sloping background."""
    x, y = toolkit.broaden(toolkit.xrd(nacl(), 1.54184, 15, 80), 0.25, 15, 80)
    noise = np.random.default_rng(1).normal(0, 20, len(x))
    return "2theta counts\n" + "\n".join(
        f"{a:.4f} {b:.3f}" for a, b in zip(x, 30 * y + 500 * np.exp(-x / 30) + noise, strict=True))


def test_measured_pattern_finds_its_crystal():
    x, y = xrd_match.remove_background(*xrd_match.read_pattern(_measured()))
    large = nacl()
    large.scale_lattice(large.volume * 1.02**3)
    slab = toolkit.slabs(nacl(), (1, 0, 0))[0].structure
    found, left_out = xrd_match.match(x, y, {"Si": silicon(), "NaCl": large, "TiO2": rutile(), "slab": slab}, 1.54184)
    assert found[0].name == "NaCl" and found[0].similarity > 0.95
    assert found[0].scale == pytest.approx(1 / 1.02, abs=0.0013)
    assert found[1].similarity < 0.6 and "vacuum" in left_out["slab"]
    for text in ("28.4 100\n47.3 55", "\n".join(f"{n} 5" for n in range(10, 80)), "no numbers"):
        with pytest.raises(ValueError):
            xrd_match.read_pattern(text)


def _say(monkeypatch, text, *materials):
    """Open the page as if the microphone had heard this."""
    monkeypatch.setattr(materials_database, "search", lambda _: SearchResult(list(materials), []))
    app = _open("toolkit")
    app.session_state["toolkit_heard"] = text
    app.run()
    assert not app.exception
    return app


def _reply(app):
    return app.chat_message[1].markdown[0].value


def test_spoken_command_is_answered(database, monkeypatch):
    app = _say(monkeypatch, "x-ray diffraction of sodium chloride", material(nacl()))
    assert app.chat_message[0].markdown[0].value == "x-ray diffraction of sodium chloride"
    assert "The strongest is 2 0 0" in _reply(app)
    assert app.session_state["toolkit_turn"] == 1
    app.run()  # nothing new was said, so nothing is read again
    assert app.session_state["toolkit_turn"] == 1
    app.session_state["toolkit_heard"] = "x-ray of iron oxide"
    app.run()
    assert "iron oxide" in _reply(app) and app.session_state["toolkit_turn"] == 2


def test_commands_fill_in_the_settings(database, monkeypatch):
    app = _say(monkeypatch, "replace oxygen with nitrogen in TiO2", material(rutile()))
    assert "O replaced by N" in _reply(app)
    app = _say(monkeypatch, "2 by 2 by 1 supercell of NaCl", material(nacl()))
    assert "32 atoms" in _reply(app)
    app = _say(monkeypatch, "surface of NaCl one one zero", material(nacl()))
    assert "1 1 0" in _reply(app)
    app.session_state["toolkit_heard"] = "interface of NaCl and NaCl"
    app.run()
    assert not app.exception and not app.error
    assert "strained by 0.0 percent" in _reply(app)
    assert [app.number_input(key=f"toolkit_film_{axis}").value for axis in "hkl"] == [0, 0, 1]


@pytest.mark.parametrize("tool", commands.CRYSTAL_TOOLS)
def test_every_answer_names_the_crystal(database, monkeypatch, tool):
    app = _say(monkeypatch, "interface of NaCl and NaCl", material(nacl(), entry="JVASP-7"))
    app.button_group(key="toolkit_tool").set_value(tool).run()
    assert not app.exception and not app.error
    assert _reply(app).startswith("NaCl, JARVIS-DFT JVASP-7")


def test_the_app_says_which_atom_it_chose(database, monkeypatch):
    app = _say(monkeypatch, "N-doped TiO2", material(rutile()))
    assert "O replaced by N (you did not name the atom to change, so I chose O)" in _reply(app)
    app = _say(monkeypatch, "replace O with N in TiO2", material(rutile()))
    assert "O replaced by N" in _reply(app) and "I chose" not in _reply(app)


def test_four_indices_on_the_page(database, monkeypatch):
    app = _say(monkeypatch, "surface of GaN (10-10)", material(wurtzite(3.19, 5.19, "Ga", 0.377)))
    assert _reply(app).startswith("GaN, ") and "plane 1 0 0" in _reply(app)
    app.session_state["toolkit_heard"] = "surface of GaN (10 -1 0)"
    app.run()
    assert "is not clear" in _reply(app)


def test_tools_without_a_crystal(database, monkeypatch):
    app = _say(monkeypatch, "convert 5 eV to kJ/mol")
    assert "482.43 kJ/mol" in _reply(app)
    monkeypatch.setattr(materials_search, "fetch_json", lambda *_: {
        "data": [_jarvis(1, 0.5), _jarvis(2, 3.0)], "meta": {"data_returned": 2}})
    app = _say(monkeypatch, "materials with gallium and nitrogen and band gap above two")
    assert "I found 1 entry. The highest is GaN, band gap 3 eV" in _reply(app)
    monkeypatch.setattr(materials_search, "fetch_json", lambda *_: {"data": NI_AL, "meta": {}})
    app = _say(monkeypatch, "phase diagram of aluminum and nickel")
    assert "AlNi, AlNi3." in _reply(app)
    paper = literature_search.Paper("Layers of ScN", "A", 2020, "J", "", "https://example.org", 1, "", False)
    monkeypatch.setattr(literature_search, "search", lambda *_: ("OpenAlex", [paper]))
    app = _say(monkeypatch, "papers about scandium nitride")
    assert "Layers of ScN, from 2020" in _reply(app)


def test_failing_service_is_explained(database, monkeypatch):
    def fail(*_):
        raise ServiceError("Materials Project could not be reached. Try again later.")

    monkeypatch.setattr(materials_search, "fetch_json", fail)
    app = _say(monkeypatch, "phase diagram of Ni and Al")
    assert "could not be reached" in app.error[0].value


@pytest.mark.parametrize("tool", commands.TOOLS)
def test_every_tool_opens_by_hand(database, monkeypatch, tool):
    app = _say(monkeypatch, "NaCl", material(nacl()))
    app.button_group(key="toolkit_tool").set_value(tool).run()
    assert not app.exception and not app.error


def test_measured_pattern_on_the_page(database, monkeypatch):
    app = _say(monkeypatch, "match my XRD of NaCl", material(nacl(), entry="JVASP-7"))
    assert "upload" in _reply(app)
    app.file_uploader(key="match_file").set_value(("nacl.xy", _measured().encode(), "text/plain")).run()
    assert not app.exception and not app.error
    assert "JVASP-7" in _reply(app)


def test_crystal_is_drawn_to_scale(database):
    def page():
        import numpy as np

        from tests.test_toolkit import nacl, rutile
        from tools.materials_toolkit import slabs
        from ui import plots

        slab = slabs(nacl(), (1, 0, 0))[0].structure
        figure = plots.crystal(slab)
        scene, size = figure.layout.scene, []
        for axis in "xyz":
            low, high = scene[f"{axis}axis"].range
            size.append((high - low) / scene.aspectratio[axis])
            for trace in figure.data:
                assert all(low - 1e-6 <= value <= high + 1e-6 for value in trace[axis] if value == value)
        assert max(size) - min(size) < 1e-6 * max(size)
        assert sum(len(t.x) for t in figure.data if t.mode == "markers") == len(slab)
        bonds = next(t for t in plots.crystal(rutile() * (2, 2, 2)).data if t.name == "Bonds")
        ends = [np.array(row) for row in zip(bonds.x, bonds.y, bonds.z, strict=True)]
        lengths = [np.linalg.norm(b - a) for a, b in zip(ends[::3], ends[1::3], strict=True)]
        assert 1.9 < min(lengths) <= max(lengths) < 2.1  # Ti-O; two Ti atoms are 2.96 apart

    from streamlit.testing.v1 import AppTest

    assert not AppTest.from_function(page, default_timeout=60).run().exception
