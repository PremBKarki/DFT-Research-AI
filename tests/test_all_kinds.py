"""Crystals, layers, wires and molecules of any elements must work in the same places."""

import re
import subprocess

import numpy as np
import pytest
from pymatgen.core import Lattice, Structure

from tests.test_job_setup import BASH, needs_bash
from tools import job_setup, lattice_scan
from tools.energies import Total
from tools.structure_analyzer import kpoint_grid, open_axes
from tools.vasp_inputs import band_path, check_inputs, make_band_kpoints, make_incar

WATER = Structure(Lattice.cubic(15), ["O", "H", "H"], [[0.5] * 3, [0.55, 0.54, 0.5], [0.45, 0.54, 0.5]])
WIRE = Structure(Lattice.tetragonal(15, 2.9), ["Se", "Se"], [[0.5, 0.5, 0], [0.55, 0.5, 0.5]])
TURNED = Structure(Lattice.orthorhombic(20, 2.5, 4.3), ["C", "C"], [[0.5, 0, 0], [0.5, 0.5, 0.3]])
OBLIQUE = Structure(Lattice.from_parameters(5, 6, 20, 90, 90, 100), ["Re", "S", "S"],
                    [[0, 0, 0.5], [0.3, 0.3, 0.56], [0.6, 0.6, 0.44]])
SILICON = Structure.from_spacegroup("Fd-3m", Lattice.cubic(5.43), ["Si"], [[0, 0, 0]])
KINDS = [(WATER, "molecule"), (WIRE, "wire"), (TURNED, "turned layer"), (OBLIQUE, "layer"), (SILICON, "crystal")]


def setup(structure):
    return job_setup.Setup(structure, 60, kpoint_grid(structure, 0.25))


@pytest.mark.parametrize("structure, kind", KINDS)
def test_vacuum_is_never_relaxed(structure, kind):
    found = setup(structure)
    assert found.kind == kind
    assert all(n == 1 for n, empty in zip(found.grid, open_axes(structure), strict=True) if empty)
    files = job_setup.vasp_package(found, ["relax", "static", "dos"])
    isif = "ISIF = 3" if kind == "crystal" else "ISIF = 2"
    assert isif in files["01_relax/INCAR"]
    assert ("ISMEAR = -5" in files["03_dos/INCAR"]) == (kind not in ("wire", "molecule"))
    assert re.search(r"ISIF +" + isif[5:], make_incar(structure, "Relaxation", 500, False, False, False))
    text = job_setup.qe_package(found, ["relax", "scf"])["01_relax/pw.in"]
    assert ("'vc-relax'" in text) == ("&CELL" in text) == (kind in ("crystal", "layer"))
    assert ("assume_isolated = '2D'" in text) == (kind == "layer")
    assert bool(job_setup.kind_notes(found)) == (kind not in ("crystal", "layer"))
    wrong = check_inputs("IBRION = 2\nNSW = 50\nISIF = 3\n", None, structure, [])
    assert any("vacuum" in f.text for f in wrong) == (kind != "crystal")


def test_atoms_in_any_order():
    mixed = Structure(Lattice.cubic(4), ["Au", "Cu", "Au", "Cu"], [[0, 0, 0], [0.5, 0.5, 0], [0.5, 0, 0.5], [0, 0.5, 0.5]])
    found = setup(mixed)
    found.moments = [1, 2, 3, 4]
    files = job_setup.vasp_package(found, ["relax", "static"])
    assert files["POSCAR"].splitlines()[5:7] == ["Au Cu", "2 2"]
    assert "MAGMOM = 1 3 2 4" in files["01_relax/INCAR"]


def test_u_of_split_elements_is_not_lost_silently(tmp_path):
    (tmp_path / "POSCAR").write_text("x\n1\n4 0 0\n0 4 0\n0 0 4\nNi O Ni\n1 1 1\ndirect\n0 0 0\n.5 .5 0\n.5 0 .5\n")
    (tmp_path / "INCAR").write_text("LDAU = .TRUE.\nLDAUTYPE = 2\nLDAUL = 2 -1 2\nLDAUU = 5 0 6\nLDAUJ = 0 0 0\n")
    found, notes = job_setup.from_folder(tmp_path)
    assert not found.hubbard and any("LDAUU" in note for note in notes)


def test_band_path_in_another_primitive_cell():
    from pymatgen.symmetry.bandstructure import HighSymmKpath

    standard = HighSymmKpath(SILICON).prim
    known = band_path(standard)
    other = standard.copy()
    other.make_supercell([[1, 1, 0], [0, 1, 0], [0, 1, 1]], to_unit_cell=True)
    other.translate_sites(range(2), [0.1, 0.2, 0.3])
    path = band_path(other)
    assert [[n for n, _ in part] for part in path] == [[n for n, _ in part] for part in known]
    for one, two in zip((p for part in path for _, p in part), (p for part in known for _, p in part), strict=True):
        a = other.lattice.reciprocal_lattice.get_cartesian_coords(one)
        b = standard.lattice.reciprocal_lattice.get_cartesian_coords(two)
        assert np.linalg.norm(a) == pytest.approx(np.linalg.norm(b), abs=1e-6)
    with pytest.raises(ValueError, match="primitive cell"):
        band_path(SILICON)  # eight atoms: the bands would be folded


def test_band_paths_with_vacuum():
    assert band_path(WIRE) == [[("Gamma", (0, 0, 0)), ("Z", (0, 0, 0.5))]]
    assert [p for _, p in band_path(TURNED)[0]][1] == (0, 0.5, 0)
    assert [p for _, p in band_path(TURNED)[0]][3] == (0, 0, 0.5)
    assert "compare with the DOS" in make_band_kpoints(OBLIQUE).splitlines()[0]
    with pytest.raises(ValueError, match="molecule"):
        band_path(WATER)


@needs_bash
def test_relaxed_atoms_of_a_molecule_reach_the_next_input(tmp_path):
    """pw.x writes no cell when only the atoms move."""
    script = job_setup._QE_FUNCTIONS
    text = job_setup.qe_package(setup(WATER), ["relax", "scf"])["02_scf/pw.in"]
    (tmp_path / "s").mkdir()
    (tmp_path / "s/pw.in").write_text(text, newline="\n")
    atoms = "ATOMIC_POSITIONS (crystal)\nO 0.51 0.5 0.5\nH 0.55 0.54 0.5\nH 0.45 0.54 0.5\n"
    (tmp_path / "out").write_text(f"Begin final coordinates\n\n{atoms}End final coordinates\n", newline="\n")
    prepare = script[script.index("prepare()"):script.index("run() {")]
    subprocess.run([BASH, "-c", 'PATH="/usr/bin:$PATH"; stop() { echo "$@"; exit 1; }\nstructure=out\n' + prepare
                    + "\nprepare s"], cwd=tmp_path, check=True)
    result = (tmp_path / "s/pw.run.in").read_text()
    assert result == text[:text.index("ATOMIC_POSITIONS")] + atoms


def make_run(name, vectors, energy):
    return Total(name, {"Ti": 1, "O": 2}, float(energy), lattice=vectors)


def test_scan_with_relaxed_shape():
    """A tetragonal crystal whose c/a changes with the volume: the volume and the bulk modulus are known."""
    v0, b0 = 62.0, 1.3  # angstrom^3, eV/angstrom^3
    runs = []
    for v in np.linspace(0.94, 1.06, 9) * v0:
        ratio = 0.64 + 0.3 * (v / v0 - 1)
        a = (v / ratio) ** (1 / 3)
        x = (v0 / v) ** (2 / 3)
        runs.append(make_run(f"{v:.1f}", np.diag([a, a, ratio * a]).tolist(), -50 + 9 * v0 * b0 / 8 * (x - 1) ** 2))
    scan = lattice_scan.analyze(runs, 5)
    a, b, c, volume = scan.cell
    assert scan.dimensions == 3 and volume == pytest.approx(v0, rel=1e-4)
    assert (a, c / a) == pytest.approx(((v0 / 0.64) ** (1 / 3), 0.64), rel=1e-4) and a == pytest.approx(b)
    assert scan.modulus == pytest.approx(b0 * 160.21766, rel=1e-3) and scan.cubic
    assert any("ISIF = 4" in f.text for f in scan.findings) and not any("upper limit" in f.text for f in scan.findings)


def test_scan_of_one_axis_is_refused():
    runs = [make_run(str(a), np.diag([a, 4.0, 5.0]).tolist(), (a - 3) ** 2) for a in (2.8, 2.9, 3, 3.1, 3.2)]
    with pytest.raises(ValueError, match="one axis"):
        lattice_scan.analyze(runs)
