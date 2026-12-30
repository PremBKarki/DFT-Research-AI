"""Phase 6 pages and agents."""

import json
from dataclasses import replace

import numpy as np
import pytest
from pymatgen.core import Lattice, Structure
from pymatgen.io.vasp import Chgcar, Poscar, VolumetricData

from core.agent_manager import AGENTS, load_agent
from core.config import get_settings
from core.llm import get_provider
from tests.test_dft_pages import _open, _press
from tests.test_energy import ACF, SLAB, outcar
from tests.test_property_pages import _dataset


@pytest.fixture
def calculations(database):
    folder = database.parent / "calculations"
    folder.mkdir()
    return folder


def test_cohesive_page_from_folders_and_agent(calculations, claude):
    outcar(calculations / "ScN", {"Sc": 1, "N": 1}, -18.0)
    outcar(calculations / "Sc_atom", {"Sc": 1}, -2.0)
    outcar(calculations / "N_atom", {"N": 1}, -3.0, encut="400.0")
    app = _open("cohesive")
    app.multiselect[0].set_value(["ScN"]).run()
    assert any("missing value" in item.value for item in app.info)
    app.selectbox(key="cohesive_atom_Sc").set_value("Sc_atom").run()
    app.selectbox(key="cohesive_atom_N").set_value("N_atom").run()
    assert not app.exception
    assert _dataset(app, "Material")["Cohesive energy (eV/atom)"][0] == "6.5000"
    assert any("ENCUT" in item.value for item in app.error)
    app = _press(app, "Ask")
    content = claude.requests[0]["body"]["messages"][0]["content"]
    facts = json.loads(content.split("<facts>\n")[1].split("\n</facts>")[0])
    assert facts["results"][0]["per_atom"] == pytest.approx(6.5)
    app.selectbox(key="cohesive_atom_N").set_value("Sc_atom").run()
    assert any("not only N" in item.value for item in app.error)


def test_formation_page_with_typed_values():
    app = _open("formation")
    app.radio[0].set_value("Typed values").run()
    app.text_area[0].set_value("ScN -18\nSc2N -21.5").run()
    app.number_input[0].set_value(-6.0).run()
    app.number_input[1].set_value(-8.0).run()
    assert not app.exception
    table = _dataset(app, "Material")
    assert table["Formation energy (eV/atom)"].tolist() == ["-2.0000", "-0.5000"]
    assert table["Above competing phases (meV/atom)"].tolist() == ["0.0", "833.3"]


def test_surface_page(calculations):
    outcar(calculations / "bulk", {"Sc": 1, "N": 1}, -10.0)
    for n in (3, 5):
        outcar(calculations / f"slab{n}", {"Sc": n, "N": n}, -10.0 * n + 1.8)
    app = _open("surface")
    app.multiselect[0].set_value(["slab3", "slab5"]).run()
    app.selectbox(key="surface_bulk").set_value("bulk").run()
    assert not app.exception and not app.error
    assert _dataset(app, "Slab")["Surface energy (J/m²)"].tolist() == ["1.6022"] * 2


def test_work_function_page(calculations):
    outcar(calculations / "slab", {"Sc": 1, "N": 1}, -10.0)
    VolumetricData(SLAB, {"total": np.full((2, 2, 240), 3.0)}).write_file(
        calculations / "slab" / "LOCPOT")
    app = _press(_open("work_function"), "Analyze")
    assert not app.exception
    values = _dataset(app).set_index("Quantity")["Value"]
    assert values["Work function, upper surface"] == "4.250"  # 3 - (-1.25)


def test_charge_pages(calculations):
    grid = np.full((4, 4, 24), 6.0)
    for name, sites, values in (("whole", list(SLAB), 2 * grid), ("Sc", [SLAB[0]], grid),
                                ("N", [SLAB[1]], grid)):
        (calculations / name).mkdir()
        part = SLAB.from_sites(sites)
        Chgcar(Poscar(part), {"total": values}).write_file(calculations / name / "CHGCAR")
    outcar(calculations / "bader", {"Sc": 1, "N": 1}, -10, zval=" 3.00  5.00")
    (calculations / "bader" / "ACF.dat").write_text(ACF.format(first="1.5000"))
    VolumetricData(SLAB, {"total": grid / 10}).write_file(
        calculations / "bader" / "ELFCAR")
    app = _open("charge")
    app.selectbox(key="charge_whole").set_value("whole").run()
    app.multiselect(key="charge_parts").set_value(["Sc", "N"]).run()
    app = _press(app, "Calculate difference")
    app.button(key="bader_run").click().run()
    app.button(key="elf_run").click().run()
    assert not app.exception and not app.error
    values = [v for d in app.dataframe if "Value" in d.value for v in
              d.value.set_index("Quantity")["Value"].items()]
    assert ("Electrons that moved", "0.0000") in values
    assert ("Sc", "1.500") in values
    assert ("ELF at the midpoint", "0.600") in values


def test_convergence_page(calculations):
    for cutoff, energy in ((400, -10.0), (500, -10.019), (600, -10.02), (700, -10.0201)):
        outcar(calculations / str(cutoff), {"Sc": 1, "N": 1}, energy, encut=f"{cutoff}.0")
    app = _open("convergence")
    app.multiselect[0].set_value(["400", "500", "600", "700"]).run()
    assert not app.exception
    assert any("from 500 eV" in item.value for item in app.success)
    app.radio[0].set_value("Typed values").run()
    app.text_area[0].set_value("400 -10\n500 -10.0199\n600 -10.02").run()
    assert not app.exception
    assert any("from 500" in item.value for item in app.success)


def test_thermodynamics_page(calculations):
    (calculations / "phonons").mkdir()
    rows = "\n".join(f"{nu:.4f} {3.0 if 2 <= nu < 3 else 0.0}" for nu in np.arange(0, 6, 0.01))
    (calculations / "phonons" / "total_dos.dat").write_text("# Sigma\n" + rows)
    app = _press(_open("thermodynamics"), "Analyze")
    app.number_input[1].set_value(-10.0).run()
    assert not app.exception and not app.error
    assert "Not available" not in _dataset(app)["Value"].tolist()


def test_bad_files_give_a_message(calculations):
    for name in ("LOCPOT", "ACF.dat", "ELFCAR", "OUTCAR", "total_dos.dat"):
        (calculations / name).write_text("not a result")
    for page, key in (("work_function", "work_function_run"), ("charge", "bader_run"),
                      ("charge", "elf_run"), ("thermodynamics", "thermo_run")):
        app = _open(page)
        app.button(key=key).click().run()
        assert not app.exception, page
        assert app.error, page


def test_energy_agents_use_the_shared_rules(claude):
    provider = get_provider(get_settings())
    modules = [agent.module for agent in AGENTS if agent.phase == 6]
    assert len(modules) == 8
    for module in modules:
        assert load_agent(module).respond(provider, "{}", "Hello")
        assert "never estimate it" in claude.requests[-1]["body"]["system"]


def test_charge_difference_is_saved_for_vesta(calculations, tmp_path, monkeypatch):
    for name in ("Sc2N", "Sc"):
        (calculations / name).mkdir()
        (calculations / name / "CHGCAR").touch()
    settings = replace(get_settings(), exports_path=tmp_path / "exports")
    monkeypatch.setattr("ui.pages.charge.get_settings", lambda: settings)
    app = _open("charge")
    structure = Structure(Lattice.orthorhombic(3, 3, 10), ["Sc"], [[0, 0, 0.5]])
    app.session_state["charge_difference"] = (
        "Sc2N", ["Sc", "N"], structure, np.zeros((4, 4, 8)), np.linspace(0, 10, 8), np.zeros(8))
    _press(app.run(), "Save for VESTA")
    assert not app.exception
    assert (tmp_path / "exports" / "Sc2N_charge_difference.vasp").is_file()
