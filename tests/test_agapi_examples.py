"""The example requests of the AGAPI README (https://github.com/atomgptlab/agapi), read by this app.

Each one opens the right tool with everything it names, or is refused with a reason. Nothing is left out.
"""

import pytest

from tests.test_commands import _reply, _say
from tests.test_toolkit import material, nacl, silicon
from tools import commands, materials_database, materials_search
from tools.materials_database import SearchResult
from tools.web import ServiceError


@pytest.mark.parametrize("text, tool, formulas", [
    ("Show me all MgB2 polymorphs", commands.DATABASE, ("MgB2",)),
    ("What's the Tc_Supercon for MgB2", commands.COMPARE, ("MgB2",)),
    ("Compare bandgaps across BN, AlN, GaN, InN", commands.COMPARE, ("BN", "AlN", "GaN", "InN")),
    ("What are the formation energies of SiC, AlN, MgO?", commands.COMPARE, ("SiC", "AlN", "MgO")),
    ("Make a 2x1x1 supercell of the most stable GaN.", commands.VIEW, ("GaN",)),
    ("Substitute one Ga with Al in this GaAs structure.", commands.DEFECT, ("GaAs",)),
    ("Create a Ga vacancy in GaAs", commands.DEFECT, ("GaAs",)),
    ("Create a GaN/AlN heterostructure interface", commands.INTERFACE, ("GaN", "AlN")),
    ("GaN, 2x1x1 supercell, substitute one Ga with Al, then powder XRD pattern", commands.STEPS, ("GaN",)),
    ("Find recent papers on perovskite solar cells", commands.PAPERS, ()),
    ("Which has the highest bulk modulus, GaN or AlN?", commands.COMPARE, ("GaN", "AlN")),
    ("band gaps of C and SiC", commands.COMPARE, ("C", "SiC")),
    ("formation energy of O in TiO2", commands.DATABASE, ("TiO2",)),
    ("band gap of GaN and NGa", commands.DATABASE, ("NGa",)),
    ("most stable GaN", commands.DATABASE, ("GaN",)),
    ("VASP inputs for the band structure of Si", commands.INPUTS, ("Si",)),
])
def test_example_opens_its_tool(text, tool, formulas):
    command = commands.read(text)
    assert (command.tool, command.formulas) == (tool, formulas)


def test_examples_keep_their_settings():
    assert commands.read("Make a 2x1x1 supercell of the most stable GaN.").repeats == (2, 1, 1)
    assert commands.read("Compare bandgaps across BN, AlN").quantity == commands.BAND_GAP
    assert commands.read("What's the Tc_Supercon for MgB2").quantity == commands.CRITICAL
    stiff = commands.read("What's the stiffest Si,O material?")
    assert (stiff.tool, stiff.elements, stiff.quantity) == (commands.FIND, ("Si", "O"), commands.BULK)
    assert commands.read("most stable material with Fe and O").tool == commands.FIND
    everywhere = commands.read("Find materials with band gap > 9 eV")
    assert (everywhere.tool, everywhere.elements, everywhere.low) == (commands.FIND, (), 9)


@pytest.mark.parametrize("text, message", [
    ("Find materials with bulk modulus > 200 GPa", "search bulk modulus in all"),
    ("Compute the band structure of Si.", "band structure"), ("Optimize structure of Si", "Optimize"),
    ("Predict properties of JARVIS-ID JVASP-1002 with ALIGNN", "Predict"),
    ("What defects are visible in this HRTEM image?", "HRTEM"),
    ("XRD of Si and Ge", "Si and Ge"), ("VASP inputs for GaN, AlN", "GaN and AlN"),
    ("interface of GaN and AlN on Si", "GaN, AlN and Si"),
    ("2x2x1 supercell of the stiffest material with Si and O", "Find the material first"),
])
def test_impossible_examples_are_refused(text, message):
    with pytest.raises(ValueError, match=message):
        commands.read(text, entry_formula="Si")


def test_jarvis_id_in_commands():
    first = commands.read("XRD of jvasp 1002")
    assert (first.tool, first.formulas, first.entry) == (commands.XRD, ("JVASP-1002",), "JVASP-1002")
    vacancy = commands.read("remove Ga from JVASP-30", entry_formula="GaN")
    assert (vacancy.tool, vacancy.formula, vacancy.element) == (commands.DEFECT, "GaN", "Ga")
    assert commands.read("JVASP-5, 2x2x1 supercell, then XRD", entry_formula="In").formula == "In"
    # The entry itself is compared, not the most stable one of its formula.
    assert commands.read("bulk modulus of JVASP-1002", entry_formula="Si").formulas == ("JVASP-1002",)


def _entry(number, formula, gap, above=0.0, kind="3d"):
    return {"id": f"dft_{kind}_JVASP-{number}", "attributes": {
        "chemical_formula_reduced": formula, "_jarvis_jid": f"JVASP-{number}", "_jarvis_formula": formula,
        "_jarvis_spg_symbol": "F-43m",
        "_jarvis_typ": "bulk" if kind == "3d" else "SingleLayer", "_jarvis_optb88vdw_bandgap": gap,
        "_jarvis_ehull": above}}


JARVIS = [_entry(1, "GaN", 2.1, kind="2d"), _entry(2, "GaN", 1.6, 0.4), _entry(30, "GaN", 1.94), _entry(4, "AlN", -99999)]


def _jarvis(service, url, params):
    data = [e for e in JARVIS if f'"{e["id"]}"' in params["filter"]
            or f'"{e["attributes"]["chemical_formula_reduced"]}"' in params["filter"]]
    return {"data": data, "meta": {"data_returned": len(data)}}


def test_comparison_takes_the_stable_bulk_entry(monkeypatch):
    monkeypatch.setattr(materials_search, "fetch_json", _jarvis)
    gan, aln, chosen, none = materials_search.compare(("GaN", "AlN", "JVASP-2", "InN"), commands.BAND_GAP)
    assert (gan.chosen.entry, gan.chosen.value, gan.entries) == ("JVASP-30", 1.94, 3)
    assert aln.chosen.value is None  # missing, not zero
    assert chosen.chosen.value == 1.6 and none.chosen is None
    with pytest.raises(ValueError, match="At most 8"):
        materials_search.compare(tuple("H B C N O F P S K".split()), commands.BAND_GAP)


def test_comparison_on_the_page(database, monkeypatch):
    monkeypatch.setattr(materials_search, "fetch_json", _jarvis)
    app = _say(monkeypatch, "compare band gaps of GaN, AlN and InN")
    assert _reply(app) == ("Band gap in eV\\: GaN 1.94 (F-43m). No value for the chosen entry of AlN. "
                           "JARVIS-DFT has no entry for InN.")


def test_entry_is_looked_up(database, monkeypatch):
    asked = []

    def fetch(service, url, params):
        asked.append(params["filter"])
        return {"data": [_entry(664, "MoS2", 1.6, kind="2d")] if "dft_2d_JVASP-664" in params["filter"] else []}

    monkeypatch.setattr(materials_database, "fetch_json", fetch)
    formula, result = materials_database.by_id("JVASP-664")
    assert (formula, result.materials[0].entry, len(asked)) == ("MoS2", "JVASP-664", 2)
    with pytest.raises(ValueError, match="no entry JVASP-9"):
        materials_database.by_id("JVASP-9")
    # An unknown filter is ignored by the database: it then answers with other entries.
    monkeypatch.setattr(materials_database, "fetch_json", lambda *_: {"data": [_entry(1, "GaN", 1)]})
    with pytest.raises(ValueError, match="no entry JVASP-9"):
        materials_database.by_id("JVASP-9")


def test_entry_on_the_page(database, monkeypatch):
    monkeypatch.setattr(materials_database, "by_id", lambda _: (
        "Si", SearchResult([material(silicon(), entry="JVASP-1002")], [])))
    app = _say(monkeypatch, "XRD of JVASP-1002", material(nacl()))  # a search by formula would give NaCl
    assert not app.exception and _reply(app).startswith("Si, JARVIS-DFT JVASP-1002\\: ")

    def fail(_):
        raise ServiceError("JARVIS-DFT could not be reached. Try again later.")

    monkeypatch.setattr(materials_database, "by_id", fail)
    assert "could not be reached" in _reply(_say(monkeypatch, "XRD of JVASP-1002"))


def _oqmd(number, gap, above=0.0):
    return {"id": str(number), "attributes": {"chemical_formula_reduced": "LiF", "_oqmd_entry_id": number,
                                              "_oqmd_band_gap": gap, "_oqmd_stability": above, "_oqmd_delta_e": -3.0}}


def test_search_without_elements(database, monkeypatch):
    asked = []

    def fetch(service, url, params, timeout=30):
        asked.append(params)
        if len(asked) == 1:
            raise ServiceError("OQMD returned an error (503).", 503)  # it is busy; asked once more
        start = params.get("page_offset", 0)
        return {"data": [_oqmd(start + 1, 9.1), _oqmd(start + 2, 9.5 + start / 1000), _oqmd(start + 3, None)],
                "meta": {"data_returned": 500, "more_data_available": True}}

    monkeypatch.setattr(materials_search, "fetch_json", fetch)
    monkeypatch.setattr(materials_search.time, "sleep", lambda _: None)
    result = materials_search.find((), commands.BAND_GAP, low=9)
    assert "_oqmd_band_gap>=9" in asked[1]["filter"] and "_oqmd_stability<=0.1" in asked[1]["filter"]
    assert (result.source, result.read, result.total, result.without_value) == ("OQMD", 6, 500, 2)
    assert [m.value for m in result.materials] == [9.6, 9.5, 9.1, 9.1]
    app = _say(monkeypatch, "materials with band gap above 9")
    assert "500 entries of OQMD fit, but I read only 6. Among these, the highest is LiF, 9.6 eV" in _reply(app)
    materials_search.find((), commands.FORMATION, high=-3, highest_first=False)
    assert asked[-1]["sort"] == "_oqmd_delta_e"
    for quantity, low in ((commands.BULK, 200), (commands.BAND_GAP, None)):
        with pytest.raises(ValueError, match="at least one element"):
            materials_search.find((), quantity, low)
