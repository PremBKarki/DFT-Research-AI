"""Materials Toolkit: known crystals with published or exact values."""

import io
import math
import zipfile

import numpy as np
import pytest
from pymatgen.core import Lattice, Structure

from tests.test_dft_pages import _open, _press
from tools import job_setup, materials_database
from tools import materials_toolkit as toolkit
from tools.materials_database import Material, SearchResult
from tools.structure_analyzer import StructureError, to_poscar, transform


def nacl():
    return Structure.from_spacegroup(
        "Fm-3m", Lattice.cubic(5.6402), ["Na", "Cl"], [[0, 0, 0], [0.5, 0.5, 0.5]])


def silicon():
    return Structure.from_spacegroup("Fd-3m", Lattice.cubic(5.4309), ["Si"], [[0, 0, 0]])


def rutile():
    return Structure.from_spacegroup("P4_2/mnm", Lattice.tetragonal(4.594, 2.959), ["Ti", "O"],
                                     [[0, 0, 0], [0.305, 0.305, 0]])


def material(structure, **options):
    values = dict(
        source="JARVIS-DFT", entry="JVASP-1", url="https://example.org/1", kind="bulk", method="OptB88vdW",
        space_group="Fm-3m", a=1.0, b=1.0, c=1.0, atoms=len(structure), formation_energy=-2.0,
        hull_distance=0.0, band_gap=5.0,
        cell=(structure.lattice.matrix.tolist(), [s.specie.symbol for s in structure],
              structure.cart_coords.tolist()),
    )
    return Material(**values | options)


def test_silicon_pattern_has_the_published_angles():
    # Powder diffraction card 27-1402 of silicon, Cu K-alpha 1.
    peaks = toolkit.xrd(silicon(), 1.54056)
    angles = [28.443, 47.304, 56.123, 69.131, 76.380, 88.032]
    assert [p.angle for p in peaks] == pytest.approx(angles, abs=0.006)
    assert [p.hkl for p in peaks][:4] == [(1, 1, 1), (2, 2, 0), (3, 1, 1), (4, 0, 0)]
    assert [p.planes for p in peaks][:4] == [8, 12, 24, 6]
    assert peaks[0].spacing == pytest.approx(5.4309 / math.sqrt(3))


@pytest.mark.parametrize("make", [nacl, silicon, rutile])
@pytest.mark.parametrize("wavelength", [1.54184, 0.71073])
def test_pattern_agrees_with_pymatgen(make, wavelength):
    diffraction = pytest.importorskip("pymatgen.analysis.diffraction.xrd")
    expected = diffraction.XRDCalculator(wavelength).get_pattern(make(), (10, 90))
    peaks = toolkit.xrd(make(), wavelength)
    ours = [(p.angle, p.intensity) for p in peaks if p.intensity > 0.01]
    theirs = [pair for pair in zip(expected.x, expected.y, strict=True) if pair[1] > 0.01]
    np.testing.assert_allclose(ours, theirs, atol=1e-6)


def test_pattern_does_not_depend_on_the_cell():
    primitive = transform(nacl(), "primitive")
    small, large = toolkit.xrd(primitive, 1.54056), toolkit.xrd(nacl() * (2, 1, 1), 1.54056)
    assert [p.angle for p in small] == pytest.approx([p.angle for p in large])
    assert [p.intensity for p in small] == pytest.approx([p.intensity for p in large], abs=1e-6)
    x, y = toolkit.broaden(small, 0.2, 10, 90)
    assert y.max() == 100 and x[y.argmax()] == pytest.approx(31.70, abs=0.02)


def test_distances_count_the_neighbours():
    r, g, inside = toolkit.rdf(nacl(), 6, 0.1)
    # Rock salt: 6 at a/2, 12 at a/sqrt(2), 8 at a sqrt(3)/2, 6 at a.
    found = [round(float(n), 6) for n, value in zip(inside, g, strict=True) if value > 0]
    assert found == [6, 18, 26, 32]
    # Far away, the mean of g(r) with the volume as weight is close to 1.
    r, g, inside = toolkit.rdf(nacl(), 20, 0.1)
    assert inside[-1] / (4 / 3 * math.pi * 20**3 * 8 / 5.6402**3) == pytest.approx(1, abs=0.02)


def test_vacuum_is_refused_for_bulk_results():
    slab = toolkit.slabs(nacl(), (1, 0, 0))[0].structure
    for action in (lambda: toolkit.xrd(slab, 1.54), lambda: toolkit.rdf(slab),
                   lambda: toolkit.slabs(slab, (1, 0, 0))):
        with pytest.raises(StructureError, match="vacuum"):
            action()


def test_defects_change_the_right_atom():
    cell = rutile()
    [vacancy] = toolkit.point_defects(cell, "O", None, (2, 2, 3))
    assert vacancy.name == "V_O" and vacancy.structure.composition.formula == "Ti24 O47"
    assert vacancy.facts["Equal sites in the starting cell"] == 4
    [dopant] = toolkit.point_defects(cell, "O", "N", (2, 2, 3))
    assert dopant.structure.composition.formula == "Ti24 N1 O47"
    [nitrogen] = [site for site in dopant.structure if site.specie.symbol == "N"]
    first = next(site for site in cell if site.specie.symbol == "O")
    shift = cell.lattice.get_fractional_coords(nitrogen.coords - first.coords)
    assert shift == pytest.approx(np.round(shift), abs=1e-6)
    for element, other in (("O", "O"), ("O", "Xx"), ("Fe", None)):
        with pytest.raises(ValueError):
            toolkit.point_defects(cell, element, other)


def test_different_sites_give_different_defects():
    # Fe4N: one iron at the corner, three at the faces.
    cell = Structure.from_spacegroup("Pm-3m", Lattice.cubic(3.79), ["Fe", "Fe", "N"],
                                     [[0, 0, 0], [0.5, 0.5, 0], [0.5, 0.5, 0.5]])
    cells = toolkit.point_defects(cell, "Fe", None, (2, 2, 2))
    assert [c.facts["Equal sites in the starting cell"] for c in cells] == [1, 3]
    assert [c.name for c in cells] == ["V_Fe1", "V_Fe2"]


def test_suggested_size_keeps_defects_apart_but_not_the_vacuum():
    cell = transform(nacl(), "primitive")
    repeats = toolkit.repeats_for(cell)
    big = (cell * repeats).lattice
    nearest = min(np.linalg.norm(big.get_cartesian_coords(v)) for v in np.ndindex(2, 2, 2) if any(v))
    assert nearest >= 10
    assert toolkit.repeats_for(toolkit.slabs(nacl(), (1, 0, 0))[0].structure)[2] == 1


def test_slabs_have_the_right_area_and_size():
    copper = Structure.from_spacegroup("Fm-3m", Lattice.cubic(3.615), ["Cu"], [[0, 0, 0]])
    for start in (copper, transform(copper, "primitive")):  # indices always mean the cubic cell
        [slab] = toolkit.slabs(start, (1, 1, 1))
        assert slab.facts["Area (Å²)"] == pytest.approx(math.sqrt(3) / 4 * 3.615**2, rel=1e-5)
        assert slab.facts["Vacuum (Å)"] >= 15 and slab.facts["Two equal surfaces"]
        assert slab.structure.lattice.alpha == pytest.approx(90)
    for cell, plane in ((nacl(), (1, 1, 1)), (rutile(), (1, 1, 0)), (copper, (2, 0, 0))):
        for slab in toolkit.slabs(cell, plane, 10, 15):
            assert 10 <= slab.facts["Thickness (Å)"] < 20 and slab.facts["Vacuum (Å)"] >= 15
    zinc_oxide = Structure.from_spacegroup("P6_3mc", Lattice.hexagonal(3.25, 5.207), ["Zn", "O"],
                                           [[1 / 3, 2 / 3, 0], [1 / 3, 2 / 3, 0.382]])
    assert not any(s.facts["Two equal surfaces"] for s in toolkit.slabs(zinc_oxide, (0, 0, 1)))
    with pytest.raises(ValueError):
        toolkit.slabs(copper, (0, 0, 0))


@pytest.mark.parametrize("text, expected", [
    ("Show XRD of NaCl.", (toolkit.XRD, "NaCl", None)),
    ("surface of Cu (1 1 -1)", (toolkit.SURFACE, "Cu", (1, 1, -1))),
    ("I need VASP inputs for Sc2C(OH)2", (toolkit.INPUTS, "Sc2C(OH)2", None)),
    ("In TiO2, make a vacancy", (toolkit.DEFECT, "TiO2", None)),
    ("distances in Si", (toolkit.RDF, "Si", None)),
    ("Sc2C", (toolkit.DATABASE, "Sc2C", None)),
])
def test_commands(text, expected):
    assert toolkit.read_command(text) == expected


def test_command_without_a_formula_is_explained():
    with pytest.raises(ValueError, match="capital letters"):
        toolkit.read_command("xrd of silicon")


def test_inputs_for_many_materials():
    files = toolkit.vasp_files({"NaCl": nacl(), "Si": silicon()}, "Static", 520, 0.2, False, False, False)
    with zipfile.ZipFile(io.BytesIO(job_setup.to_zip("vasp_inputs", files))) as archive:
        assert len(archive.namelist()) == 6
        assert b"NaCl static" in archive.read("vasp_inputs/NaCl/INCAR")


def _command(monkeypatch, text, *materials):
    monkeypatch.setattr(materials_database, "search", lambda _: SearchResult(list(materials), []))
    app = _open("toolkit")
    assert not app.exception
    app.text_input[0].set_value(text)
    return _press(app, "Go")


def test_command_opens_the_tool_with_the_most_stable_entry(database, monkeypatch):
    app = _command(monkeypatch, "XRD of NaCl", material(nacl(), entry="JVASP-2", hull_distance=0.3),
                   material(nacl()))
    assert not app.exception and not app.error
    assert "JVASP-1" in app.selectbox(key="toolkit_entry").options[0]
    assert app.dataframe[0].value["h k l" if "h k l" in app.dataframe[0].value else "hkl"][1] == "2 0 0"


@pytest.mark.parametrize("text", ["NaCl", "distances in NaCl", "vacancy in NaCl",
                                  "surface of NaCl (100)", "VASP inputs for NaCl"])
def test_every_tool_opens(database, monkeypatch, text):
    app = _command(monkeypatch, text, material(nacl()))
    assert not app.exception and not app.error
    if "surface" in text:
        # Two layers of a/2 at a time: four layers give 8.5 angstrom, six give 14.1.
        assert app.dataframe[0].value["Atoms"].tolist() == [12]
        assert [app.number_input(key=f"toolkit_{axis}").value for axis in "hkl"] == [1, 0, 0]
        app.toggle[0].set_value(True).run()
        assert not app.exception


def test_nothing_found_is_said(database, monkeypatch):
    app = _command(monkeypatch, "XRD of NaCl")
    assert not app.exception and any("No structure" in item.value for item in app.info)
    app = _command(monkeypatch, "xrd of salt")
    assert "capital letters" in app.error[0].value


def test_poscar_of_a_defect_can_be_read_again():
    [cell] = toolkit.point_defects(nacl(), "Cl", "Br", (2, 2, 2))
    assert Structure.from_str(to_poscar(cell.structure), "poscar").composition == cell.structure.composition
