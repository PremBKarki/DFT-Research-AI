"""Structure, VASP and Quantum ESPRESSO tools, checked against known values."""

import math

import numpy
import pytest
from pymatgen.core import Lattice, Structure

from tools import qe_reader, structure_analyzer, vasp_inputs, vasp_reader
from tools.structure_analyzer import StructureError, kpoint_grid, layer, read_structure
from tools.volumetric import write_spin_density

NACL = Structure.from_spacegroup("Fm-3m", Lattice.cubic(5.64), ["Na", "Cl"], [[0, 0, 0], [0.5, 0.5, 0.5]])
# A Sc2C-like layer: carbon between two scandium planes, 2.4 angstrom thick.
SLAB = Structure(
    Lattice.hexagonal(3.3, 24.0), ["Sc", "Sc", "C"],
    [[1 / 3, 2 / 3, 0.95], [2 / 3, 1 / 3, 0.05], [0, 0, 0.0]],
)

OUTCAR = """ vasp.6.4.2 20Jul23 complex
   ISPIN  =      2    spin polarized calculation?
   number of dos      NEDOS =    301   number of ions     NIONS =      2
   ENCUT  =  520.0 eV  38.22 Ry
   NELM   =      3;   NELMIN=  2; NELMDL= -5     # of ELM steps
   EDIFF  = 0.1E-05   stopping-criterion for ELM
   EDIFFG = -.1E-01   stopping-criterion for IOM
   NSW    =     50    number of steps for IOM
   IBRION =      2    ionic relax
   ISIF   =      2    stress and relaxation
{steps}{end}"""
STEP = """--------------------- Iteration      {n}(   1)  ---------------------
--------------------- Iteration      {n}(   2)  ---------------------
 number of electron      10.0000000 magnetization       {moment}
  energy without entropy =       -9.00000000  energy(sigma->0) =       -9.00000000
{scf} E-fermi :  -1.2500     XC(G=0):  -9.3366
  external pressure =       -1.50 kB  Pullay stress =        0.00 kB
 POSITION                                       TOTAL-FORCE (eV/Angst)
 -----------------------------------------------------------------------------------
      0.00000      0.00000      0.00000         0.300000      0.400000      0.000000
      1.00000      1.00000      1.00000         0.000000      0.000000      0.100000
 -----------------------------------------------------------------------------------
  energy  without entropy=      {energy}  energy(sigma->0) =      {energy}
"""
DONE = "------------------------ aborting loop because EDIFF is reached ------\n"
FINISH = """ reached required accuracy - stopping structural energy minimisation
 General timing and accounting informations for this job:
                         Elapsed time (sec):       12.500
"""


def outcar(tmp_path, scf=DONE, end=FINISH, energy="-10.50000000", moment="1.5000000"):
    steps = STEP.format(n=1, scf=DONE, energy="-10.0", moment="0.1") + STEP.format(
        n=2, scf=scf, energy=energy, moment=moment
    )
    path = tmp_path / "OUTCAR"
    path.write_text(OUTCAR.format(steps=steps, end=end))
    return path


def levels(findings, level):
    return [finding.text for finding in findings if finding.level == level]


# Structure ---------------------------------------------------------------------------


def test_rock_salt_summary_and_neighbours():
    summary = structure_analyzer.summarize(NACL)
    assert (summary.space_group, summary.space_group_number) == ("Fm-3m", 225)
    assert summary.volume == pytest.approx(5.64**3)
    assert summary.density == pytest.approx(2.164, abs=0.005)  # g/cm3
    assert summary.vacuum is None
    pairs = {(p["atom"], p["neighbour"]): p for p in structure_analyzer.neighbours(NACL)}
    assert pairs["Na", "Cl"]["per_atom"] == 6
    assert pairs["Na", "Cl"]["mean"] == pytest.approx(2.82)


def test_cells():
    assert len(structure_analyzer.transform(NACL, "primitive")) == 2
    primitive = structure_analyzer.transform(NACL, "primitive")
    assert len(structure_analyzer.transform(primitive, "conventional")) == 8
    big = structure_analyzer.transform(NACL, "supercell", (2, 1, 1))
    assert (len(big), len(NACL)) == (16, 8)  # the original is unchanged
    with pytest.raises(StructureError):
        structure_analyzer.transform(NACL, "supercell", (10, 10, 10))


def test_vacuum_verdict():
    assert "too small" in structure_analyzer.vacuum_verdict(9.0)
    assert "large enough" in structure_analyzer.vacuum_verdict(15.0)


def test_slab_thickness_does_not_depend_on_its_position():
    for shift in (0, 0.2, 0.5, 0.97):
        moved = SLAB.copy()
        moved.translate_sites([0, 1, 2], [0, 0, shift])
        assert layer(moved) == pytest.approx((2.4, 21.6))


def test_files_can_be_written_and_read_again():
    big = SLAB * (2, 1, 1)
    poscar = structure_analyzer.to_poscar(big)
    assert poscar.splitlines()[5].split() == ["Sc", "C"]
    for name, text in (("POSCAR", poscar), ("a.cif", structure_analyzer.to_cif(big))):
        again = read_structure(name, text)
        assert again.composition == big.composition
        assert again.volume == pytest.approx(big.volume, rel=1e-5)


def test_unusable_structures_are_explained():
    old = "\n".join(line for i, line in enumerate(structure_analyzer.to_poscar(SLAB).splitlines()) if i != 5)
    for text in ("", "a\n" * 9, old):
        with pytest.raises(StructureError):
            read_structure("POSCAR", text)


def test_kpoint_grid_follows_kspacing():
    # |b| = 2 pi / 5.64 = 1.114 per angstrom
    assert kpoint_grid(NACL, 0.2) == (6, 6, 6)
    assert kpoint_grid(NACL, 2.0) == (1, 1, 1)
    b = 2 * math.pi / (3.3 * math.sin(math.radians(60)))
    assert kpoint_grid(SLAB, 0.2) == (math.ceil(b / 0.2),) * 2 + (1,)


# VASP --------------------------------------------------------------------------------


def test_outcar_values(tmp_path):
    run = vasp_reader.read_outcar(outcar(tmp_path))
    assert run.version == "vasp.6.4.2"
    assert (run.finished, run.electronic_converged, run.ionic_converged) == (True, True, True)
    assert run.energies == [-10.0, -10.5]
    assert run.electronic_steps == [2, 2]
    assert (run.fermi, run.pressure, run.magnetization) == (-1.25, -1.5, 1.5)
    assert run.max_force == pytest.approx(0.5)
    assert run.parameters["EDIFFG"] == -0.01


def test_fixed_directions_are_left_out_of_the_force(tmp_path):
    movable = [[False, False, True], [True, True, True]]
    assert vasp_reader.read_outcar(outcar(tmp_path), movable).max_force == pytest.approx(0.1)


def test_unfinished_and_unconverged_runs_are_reported(tmp_path):
    run = vasp_reader.read_outcar(outcar(tmp_path, scf="", end=""))
    problems = " ".join(levels(vasp_reader.assess(run), "problem"))
    for text in ("did not finish", "electronic loop did not converge", "did not reach"):
        assert text in problems


def test_unreadable_numbers_are_missing_not_zero(tmp_path):
    run = vasp_reader.read_outcar(outcar(tmp_path, moment="*********"))
    assert run.magnetization is None


def test_known_messages_and_positive_energy(tmp_path):
    path = outcar(tmp_path, energy="5.0", end=" ZBRENT: fatal error in bracketing\n" + FINISH)
    problems = " ".join(levels(vasp_reader.assess(vasp_reader.read_outcar(path)), "problem"))
    assert "Copy CONTCAR" in problems
    assert "positive" in problems


def test_oszicar_and_mixed_runs(tmp_path):
    outcar(tmp_path)
    (tmp_path / "OSZICAR").write_text(
        "DAV:   1    -0.6E+01   -0.6E+01\nRMM:   2    -0.6E+01   -0.6E+01\n"
        "   1 F= -.10645278E+02 E0= -.10645000E+02  d E =0.0E+00  mag=     1.2000\n"
    )
    run = vasp_reader.read_oszicar(tmp_path / "OSZICAR")
    assert (run.energies, run.electronic_steps, run.magnetization) == ([-10.645], [2], 1.2)
    (tmp_path / "vasprun.xml").write_text("<modeling>")
    problems = " ".join(levels(vasp_reader.check_folder(tmp_path)["findings"], "problem"))
    assert "different runs" in problems
    assert "vasprun.xml is incomplete" in problems


def test_wrong_files_are_rejected(tmp_path):
    path = tmp_path / "x"
    path.write_text("hello\n")
    for read in (vasp_reader.read_outcar, vasp_reader.read_oszicar, vasp_reader.read_vasprun):
        with pytest.raises(ValueError):
            read(path)


def test_potcar_summary_contains_only_names(tmp_path):
    path = tmp_path / "POTCAR"
    path.write_text(
        "  PAW_PBE Sc_sv 07Sep2000\n   TITEL  = PAW_PBE Sc_sv 07Sep2000\n"
        "   ENMAX  =  222.660; ENMIN  =  166.995 eV\n secret numbers 1 2 3\n"
    )
    assert vasp_reader.read_potcar_summary(path) == [
        {"functional": "PAW_PBE", "name": "Sc_sv", "element": "Sc", "enmax": 222.66}
    ]


def test_input_checks():
    potentials = [
        {"functional": "PAW_PBE", "name": "C", "element": "C", "enmax": 400.0},
        {"functional": "PAW_PBE", "name": "Sc_sv", "element": "Sc", "enmax": 222.7},
    ]
    incar = "ENCUT = 300 ; ISIF=3 # comment\nNSW = 50\nIBRION = 2\nISPIN = 2\nMAGMOM = 2*1.0\n"
    found = vasp_inputs.check_inputs(incar, "k\n0\nGamma\n9 9 3\n", SLAB, potentials)
    text = " ".join(finding.text for finding in found)
    for part in ("order must be the same", "below the recommended", "vacuum of a slab",
                 "MAGMOM has 2 values for 3 atoms", "along the vacuum", "EDIFFG is not negative"):
        assert part in text


@pytest.mark.parametrize("structure", [NACL, SLAB])
@pytest.mark.parametrize("kind", vasp_inputs.KINDS)
def test_templates_pass_our_own_checks(structure, kind):
    incar = vasp_inputs.make_incar(structure, kind, 520, False, True, True)
    kpoints = vasp_inputs.make_kpoints(structure, 0.2)
    found = vasp_inputs.check_inputs(incar, kpoints, structure, [])
    assert [finding.level for finding in found] == ["good"], found


def test_spin_density(tmp_path):
    from pymatgen.io.vasp import Chgcar, Poscar

    grid = numpy.ones((4, 4, 4))
    source, target = tmp_path / "CHGCAR", tmp_path / "out" / "spin.vasp"
    Chgcar(Poscar(SLAB), {"total": 10 * grid, "diff": 1.5 * grid}).write_file(source)
    assert write_spin_density(source, target) == pytest.approx(1.5)
    assert Chgcar.from_file(target).data["total"].mean() == pytest.approx(1.5)
    with pytest.raises(ValueError, match="already exists"):
        write_spin_density(source, target)
    Chgcar(Poscar(SLAB), {"total": grid}).write_file(source)
    with pytest.raises(ValueError, match="no collinear spin"):
        write_spin_density(source, tmp_path / "other.vasp")


# Quantum ESPRESSO --------------------------------------------------------------------

QE = """     Program PWSCF v.7.2 starts on  1Jan2024
     number of atoms/cell      =            2
     kinetic-energy cutoff     =      60.0000  Ry
     the Fermi energy is    -2.0409 ev
!    total energy              =     -10.00000000 Ry
     total magnetization       =     1.25 Bohr mag/cell
     convergence has been achieved in  13 iterations
"""


def test_qe_output():
    run = qe_reader.read_output(QE + "!!   total energy              =     -10.5 Ry\n JOB DONE.\n")
    assert run.energies[-1] == pytest.approx(-10.5 * 13.605693)
    assert (run.finished, run.scf_converged, run.relaxed) == (True, True, None)
    assert (run.atoms, run.fermi, run.magnetization, run.pressure) == (2, -2.0409, 1.25, None)


def test_qe_problems():
    text = QE + "     convergence NOT achieved after 100 iterations: stopping\n" \
                "     Error in routine cdiaghg (159):\n      S matrix not positive definite\n"
    problems = " ".join(levels(qe_reader.assess(qe_reader.read_output(text)), "problem"))
    for part in ("did not finish", "did not converge", "S matrix not positive"):
        assert part in problems
    with pytest.raises(ValueError):
        qe_reader.read_output("something else")


@pytest.mark.parametrize("ending, relaxed", [
    ("bfgs converged in   9 scf cycles and   8 bfgs steps\n\n", True),
    ("bfgs failed after   9 scf cycles and   8 bfgs steps, convergence not achieved\n\n", False),
    ("The maximum number of steps has been reached.\n\n", False),
])
def test_qe_failed_relaxation_is_not_called_converged(ending, relaxed):
    # Texts of terminate_bfgs in Modules/bfgs_module.f90, which ends all three in the same way.
    run = qe_reader.read_output(f"{QE}     BFGS Geometry Optimization\n     {ending}"
                                "     End of BFGS Geometry Optimization\n JOB DONE.\n")
    assert run.relaxed is relaxed


def test_qe_spin_input_is_accepted_without_metal():
    # pw.x: "fixed occupations and lsda need tot_magnetization"
    text = qe_reader.make_input(SLAB, "scf", 60, 0.2, True, False)
    assert "occupations = 'smearing'" in text and "smearing = 'gauss'" in text
    assert "starting_magnetization(1) = 0.2" in text
    assert "occupations" not in qe_reader.make_input(SLAB, "scf", 60, 0.2, False, False)


def test_qe_layer_is_turned_to_z_and_must_fit():
    turn = numpy.array([[0, 0, 1], [1, 0, 0], [0, 1, 0]])  # c along another axis
    lattice = SLAB.lattice.matrix
    turned = Structure(lattice @ turn, SLAB.species, SLAB.frac_coords)
    cell = qe_reader.cell_vectors(turned)
    assert numpy.allclose(cell[:2, 2], 0) and numpy.allclose(cell[2, :2], 0) and cell[2, 2] > 0
    assert numpy.allclose(cell @ cell.T, lattice @ lattice.T)  # same lengths and angles
    assert numpy.array_equal(qe_reader.cell_vectors(SLAB), lattice)
    tilted = lattice.copy()
    tilted[2, 0] += 3
    with pytest.raises(ValueError, match="right angles"):
        qe_reader.cell_vectors(Structure(tilted, SLAB.species, SLAB.frac_coords))
    thick = Structure([[3, 0, 0], [0, 3, 0], [0, 0, 30]], ["Sc"] * 9,
                      [[0, 0, z / 15] for z in range(9)])
    with pytest.raises(ValueError, match="more vacuum than layer"):
        qe_reader.make_input(thick, "scf", 60, 0.2, False, True)


def test_qe_input_centres_the_slab():
    moved = SLAB.copy()
    moved.translate_sites([0, 1, 2], [0, 0, 0.4])
    text = qe_reader.make_input(moved, "vc-relax", 60, 0.2, True, True)
    assert "nat = 3" in text and "ntyp = 2" in text and "cell_dofree = '2Dxy'" in text
    rows = text.split("ATOMIC_POSITIONS crystal\n")[1].splitlines()
    assert [float(row.split()[3]) for row in rows] == pytest.approx([-0.05, 0.05, 0.0])
