"""Phase 6 calculations, checked against exact results."""

import numpy as np
import pytest
from pymatgen.core import Lattice, Structure
from pymatgen.io.vasp import Poscar, VolumetricData

from tools import charge_density as charge
from tools import cohesive_energy, formation_energy, vasp_inputs, work_function
from tools import convergence_analysis as convergence
from tools import surface_energy as surface
from tools import thermodynamics_analysis as thermo
from tools.energies import Total, compare_settings, read_total, typed_totals

SLAB = Structure(Lattice.tetragonal(3.0, 24.0), ["Sc", "N"], [[0, 0, 0.45], [0.5, 0.5, 0.55]])

OUTCAR = """ vasp.6.4.2 20Jul23 complex
{species}   ions per type =               {counts}
   k-points           NKPTS =     {nk}   k-points in BZ     NKDIM =     {nk}
   number of dos      NEDOS =    301   number of ions     NIONS =      2
   ISPIN  =      2    spin polarized calculation?
   ENCUT  =  {encut} eV
   NELM   =     60;
   NSW    =      0
   GGA     =    --    GGA type
   LEXCH   =     8    internal setting for exchange type
   LHFCALC =     F    Hartree Fock is set to
   ZVAL   =   {zval}
{u}      direct lattice vectors                 reciprocal lattice vectors
     {a:.9f}  0.000000000  0.000000000     0.1  0.0  0.0
     0.000000000  {a:.9f}  0.000000000     0.0  0.1  0.0
     0.000000000  0.000000000 20.000000000     0.0  0.0  0.05
--------------------- Iteration      1(   1)  ---------------------
------------------------ aborting loop because EDIFF is reached ------
 E-fermi :  -1.2500     XC(G=0):  -9.3366
  energy  without entropy=      {energy}  energy(sigma->0) =      {energy}
 General timing and accounting informations for this job:
"""


def outcar(folder, atoms, energy, encut="520.0", a=3.0, nk=10, u="", potcar="06Sep2000",
           zval="3.00"):
    """Write a small OUTCAR; `atoms` is e.g. {"Sc": 4, "N": 3}."""
    folder.mkdir(parents=True, exist_ok=True)
    species = "".join(
        f"   VRHFIN ={e}: x\n   TITEL  = PAW_PBE {e} {potcar}\n" for e in atoms
    )
    (folder / "OUTCAR").write_text(OUTCAR.format(
        species=species, counts=" ".join(map(str, atoms.values())), energy=energy, encut=encut,
        a=a, nk=nk, u=f"   U (eV)           for each species LDAUU = {u}\n" if u else "", zval=zval))
    return read_total(folder)


def text(findings, level):
    return " ".join(finding.text for finding in findings if finding.level == level)


# Reading and combining energies ----------------------------------------------------------


def test_read_total(tmp_path):
    run = outcar(tmp_path / "a", {"Sc": 8, "N": 6}, -130.0)
    (tmp_path / "a" / "KPOINTS").write_text("x\n0\nGamma\n9 9 1\n0 0 0\n")
    run = read_total(tmp_path / "a")
    assert (run.formula, run.units, run.atoms, run.energy) == ("Sc4N3", 2, 14, -130.0)
    assert (run.area, run.grid, run.kpoints, run.spin) == (9.0, (9, 9, 1), 10, True)


def test_spellings_of_no_meta_gga_are_equal(tmp_path):
    first, other = outcar(tmp_path / "a", {"Sc": 1}, -5), tmp_path / "b"
    outcar(other, {"Sc": 1}, -5)
    text_ = (other / "OUTCAR").read_text().replace("   LEXCH", "   METAGGA = None\n   LEXCH")
    (other / "OUTCAR").write_text(text_)
    assert not text(compare_settings([first, read_total(other)]), "problem")


def test_different_settings_are_reported(tmp_path):
    first = outcar(tmp_path / "a", {"Sc": 1, "N": 1}, -10)
    same = outcar(tmp_path / "b", {"Sc": 2}, -10)
    assert not text(compare_settings([first, same]), "problem")
    for name, change in (("c", {"encut": "400.0"}), ("d", {"potcar": "07Sep2000"}),
                         ("e", {"u": "4.0"})):
        other = outcar(tmp_path / name, {"Sc": 2}, -10, **change)
        assert "must not be combined" in text(compare_settings([first, other]), "problem")
    typed = typed_totals("Sc2 -10")
    assert "cannot be checked" in text(compare_settings([first, *typed]), "warning")


def test_further_settings_are_compared(tmp_path):
    first = outcar(tmp_path / "a", {"Sc": 1}, -5, u="3.0")

    def changed(name, extra):
        outcar(tmp_path / name, {"Sc": 1}, -5, u="3.0")
        path = tmp_path / name / "OUTCAR"
        path.write_text(path.read_text().replace("   LEXCH", extra + "   LEXCH"))
        return read_total(tmp_path / name)

    j0, j1 = (changed(f"j{j}", f"   LDAUL =     2\n   LDAUJ =   {j}.0\n") for j in (0, 1))
    assert "The U term of Sc differs" in text(compare_settings([j0, j1]), "problem")
    neutral, charged = (changed(f"n{n}", f"   POMASS =   44.9; ZVAL   =    3.000\n   NELECT =  {n}.0000\n")
                        for n in (3, 2))
    assert (neutral.strict["charge of the cell"], charged.strict["charge of the cell"]) == ("0.00", "1.00")
    assert "charge of the cell differs" in text(compare_settings([neutral, charged]), "problem")
    with_aspherical, without = changed("t", "   LASPH = T\n"), changed("f", "   LASPH = F\n")
    found = compare_settings([with_aspherical, without])
    assert "LASPH differs" in text(found, "warning") and not text(found, "problem")
    # What is not in a file is unknown, not different.
    assert not text(compare_settings([first, with_aspherical]), "warning")
    # GGA = PE with a PBE potential is the same as no GGA.
    path = tmp_path / "f" / "OUTCAR"
    path.write_text(path.read_text().replace("GGA     =    --", "GGA     =    PE"))
    assert not text(compare_settings([first, read_total(tmp_path / "f")]), "problem")


def test_typed_energies():
    first, second = typed_totals("Sc4N3 -65.5\n\nSc8C6 -120")
    assert (first.composition, first.energy, second.units) == ({"Sc": 4, "N": 3}, -65.5, 2)
    for bad in ("Sc4N3", "Sc4N3 x", "Hello -3", "Sc0.5N -3", "Sc -1\nSc -2"):
        with pytest.raises(ValueError):
            typed_totals(bad)


# Cohesive, formation and surface energy --------------------------------------------------


def test_cohesive_energy():
    compound = Total("x", {"Sc": 8, "N": 6}, -130.0)
    result = cohesive_energy.cohesive_energy(compound, {"Sc": -2.0, "N": -3.0})
    assert result["per_atom"] == pytest.approx((-16 - 18 + 130) / 14)
    assert result["per_formula_unit"] == pytest.approx(48)
    with pytest.raises(ValueError, match="N"):
        cohesive_energy.cohesive_energy(compound, {"Sc": -2.0})


def test_formation_energy_and_competing_phases():
    references = {"Sc": -6.0, "N": -8.0}
    compounds = [Total("ScN", {"Sc": 1, "N": 1}, -18.0), Total("Sc2N", {"Sc": 2, "N": 1}, -21.5),
                 Total("Sc4N3", {"Sc": 4, "N": 3}, -60.0)]
    values = [formation_energy.formation_energy(c, references)["per_atom"] for c in compounds]
    assert values == pytest.approx([-2.0, -0.5, -12 / 7])
    hull = formation_energy.above_hull(compounds, values)
    # ScN + Sc is the best mixture for the others: -4 eV per N atom.
    assert hull == pytest.approx([0, -0.5 + 4 / 3, -12 / 7 + 12 / 7], abs=1e-9)
    unstable = formation_energy.above_hull(compounds[:1], [0.3])
    assert unstable == pytest.approx([0.3])
    assert "not negative" in text(formation_energy.assess(["a"], [0.3], unstable), "problem")


def test_surface_energy(tmp_path):
    bulk = outcar(tmp_path / "bulk", {"Sc": 1, "N": 1}, -10.0)
    slabs = [outcar(tmp_path / f"s{n}", {"Sc": n, "N": n}, -10.0 * n + 1.8) for n in (3, 5, 7)]
    result = surface.surface_energy(slabs[0], bulk)
    assert result["surface_energy"] == pytest.approx(0.1 * 16.0217663)  # 1.8 eV / 18 angstrom^2
    assert result["cleavage_energy"] == pytest.approx(0.2 * 16.0217663)
    fit = surface.from_thickness(slabs, bulk)
    assert fit["surface_energy"] == pytest.approx(result["surface_energy"])
    assert fit["bulk_energy_from_fit"] == pytest.approx(-10)
    with pytest.raises(ValueError, match="different compositions"):
        surface.surface_energy(outcar(tmp_path / "x", {"Sc": 4, "N": 3}, -65), bulk)


# Work function ---------------------------------------------------------------------------


def _potential(structure, step=0.0, slope=0.0):
    z = np.arange(240) / 240
    values = np.where((z > 0.4) & (z < 0.6), -10.0, 5.0)
    # The middle of the vacuum is at z = 0.
    values = values + np.where(z < 0.5, step, 0) + slope * np.where(z > 0.5, z, z + 1)
    return work_function.analyze(structure, values, fermi=0.5)


def test_work_function_of_equal_and_different_surfaces():
    equal = _potential(SLAB)
    assert (equal.above, equal.below, equal.variation) == (5, 5, 0)
    different = _potential(SLAB, step=1.0)  # dipole correction: step in the vacuum
    assert (different.above, different.below, different.variation) == (5, 6, 0)
    assert "different vacuum levels" in text(work_function.assess(different), "warning")
    assert "no clear vacuum level" in text(work_function.assess(_potential(SLAB, slope=2)), "problem")
    # 0.135 eV over the vacuum (0.9 of the cell) changes each region by less than the limit, but is not flat.
    tilted = _potential(SLAB, slope=0.15)
    assert tilted.variation < work_function.FLAT and tilted.drop == pytest.approx(0.135)
    assert "falls steadily" in text(work_function.assess(tilted), "problem")
    with pytest.raises(ValueError, match="No vacuum"):
        _potential(Structure(Lattice.cubic(4), ["Sc"], [[0, 0, 0]]))


def test_locpot_is_not_scaled_by_volume(tmp_path):
    grid = np.full((4, 4, 240), 3.0)
    VolumetricData(SLAB, {"total": grid}).write_file(tmp_path / "LOCPOT")
    data = work_function.read_potential(tmp_path)
    assert data.above == pytest.approx(3.0) and data.fermi is None
    (tmp_path / "LOCPOT").write_text("hello")
    with pytest.raises(ValueError):
        work_function.read_potential(tmp_path)


# Charge density --------------------------------------------------------------------------


def test_charge_difference(tmp_path):
    grid = np.zeros((4, 4, 24))
    grid[:, :, :12], grid[:, :, 12:] = 13.0, 11.0
    parts = [(Structure(SLAB.lattice, [site.specie], [site.frac_coords]), np.full(grid.shape, 6.0))
             for site in SLAB]
    change = charge.difference((SLAB, grid), parts)
    assert change.mean() == pytest.approx(0)
    assert charge.moved_charge(SLAB, change) == pytest.approx(0.5)
    height, per_length = charge.profile(SLAB, change)
    assert per_length[0] * 12 == pytest.approx(0.5)  # the lower half gained 0.5 electrons
    target = tmp_path / "out" / "d.vasp"
    charge.write_grid(SLAB, change, target)
    with pytest.raises(ValueError, match="already exists"):
        charge.write_grid(SLAB, change, target)
    moved = parts[0][0].copy()
    moved.translate_sites([0], [0, 0, 0.05])
    with pytest.raises(ValueError, match="positions"):
        charge.difference((SLAB, grid), [(moved, parts[0][1]), parts[1]])
    with pytest.raises(ValueError, match="grids"):
        charge.difference((SLAB, grid), [(parts[0][0], np.zeros((2, 2, 2)))])


ACF = """    #         X           Y           Z       CHARGE      MIN DIST   ATOMIC VOL
 --------------------------------------------------------------------------------
    1    0.0000      0.0000      0.0000      {first}      1.0000     10.0000
    2    1.0000      1.0000      1.0000      6.5000      1.0000     10.0000
 --------------------------------------------------------------------------------
    VACUUM CHARGE:               0.0000
"""


def test_bader_charges(tmp_path):
    outcar(tmp_path, {"Sc": 1, "N": 1}, -10, zval=" 3.00  5.00")
    (tmp_path / "ACF.dat").write_text(ACF.format(first="1.5000"))
    report = charge.read_bader(tmp_path)
    assert report["mean_net_charge_e"] == {"Sc": pytest.approx(1.5), "N": pytest.approx(-1.5)}
    assert not text(charge.assess_bader(report), "problem")
    (tmp_path / "ACF.dat").write_text(ACF.format(first="1.2000"))
    assert "0.300 electrons" in text(charge.assess_bader(charge.read_bader(tmp_path)), "problem")
    for name in ("ACF.dat", "OUTCAR"):
        (tmp_path / name).write_text("not a result")
    with pytest.raises(ValueError, match="no atoms"):
        charge.read_bader(tmp_path)


def test_values_along_a_bond_cross_the_cell_border():
    cell = Structure(Lattice.cubic(4), ["C", "C"], [[0.1, 0, 0], [0.9, 0, 0]])
    grid = np.zeros((20, 20, 20))
    grid[0] = 0.8
    distance, values = charge.along_bond(cell, grid, 0, 1)
    assert distance[-1] == pytest.approx(0.8)
    assert values[50] == pytest.approx(0.8)
    assert charge.along_bond(cell, grid, 0, 0)[0][-1] == pytest.approx(4)


# Convergence -----------------------------------------------------------------------------


def test_cutoff_convergence(tmp_path):
    runs = [outcar(tmp_path / str(e), {"Sc": 1, "N": 1}, energy, encut=f"{e}.0")
            for e, energy in ((500, -10.0190), (400, -10.0), (600, -10.0200), (700, -10.0201))]
    series = convergence.from_runs(runs)
    assert series.labels == ["400 eV", "500 eV", "600 eV", "700 eV"]
    assert series.differences[0] == pytest.approx(10.05)
    assert "from 500 eV" in text(convergence.assess(series, 1, 0.01), "good")
    assert "from 600 eV" in text(convergence.assess(series, 0.1, 0.01), "good")
    assert "not converged" in text(convergence.assess(series, 0.01, 0.01), "problem")


def test_kpoint_convergence_and_mixed_changes(tmp_path):
    runs = []
    for n in (4, 8, 12):
        folder = tmp_path / str(n)
        folder.mkdir()
        (folder / "KPOINTS").write_text(f"x\n0\nGamma\n{n} {n} 1\n0 0 0\n")
        runs.append(outcar(folder, {"Sc": 1}, -5 - n / 1e6, nk=n))
    series = convergence.from_runs(runs)
    assert series.values == [16, 64, 144] and series.labels[0] == "4 × 4 × 1"
    runs[0].settings["ENCUT (eV)"] = 400.0
    with pytest.raises(ValueError, match="only one"):
        convergence.from_runs(runs)


def test_first_converged_ignores_a_lucky_run():
    assert convergence.first_converged([0.1, 5, 0.5, 0], 1) == 2
    assert convergence.first_converged([9, 5, 0], 1) is None
    assert convergence.first_converged([None, 0], 1) is None


# Thermodynamics --------------------------------------------------------------------------


def test_thermodynamics_of_one_frequency():
    # A narrow peak at 5 THz with three modes is an Einstein solid of one atom.
    nu = np.linspace(4.9, 5.1, 401)
    peak = np.exp(-(((nu - 5) / 0.02) ** 2))
    data = thermo.from_dos(nu, 3 * peak / np.trapezoid(peak, nu))
    x = 5 * 47.99243073 / 300
    values = thermo.at(data, 300)
    assert data.atoms == pytest.approx(1)
    assert data.zero_point == pytest.approx(1.5 * 5 * 47.99243073 * thermo.GAS / 1000, rel=1e-4)
    assert values["heat_capacity"] == pytest.approx(
        3 * thermo.GAS * x**2 * np.exp(x) / (np.exp(x) - 1) ** 2, rel=1e-3)
    assert values["entropy"] == pytest.approx(
        3 * thermo.GAS * (x / (np.exp(x) - 1) - np.log(1 - np.exp(-x))), rel=1e-3)
    # S = -dF/dT
    slope = -np.gradient(data.free_energy, data.temperature)[30] * 1000
    assert values["entropy"] == pytest.approx(slope, rel=1e-3)


def test_imaginary_modes_and_yaml(tmp_path):
    nu = np.linspace(-2, 5, 200)
    data = thermo.from_dos(nu, np.ones(200))
    assert "imaginary" in text(thermo.assess(data), "problem")
    path = tmp_path / "thermal_properties.yaml"
    path.write_text(
        "unit:\n  temperature:   K\n  free_energy:   kJ/mol\n  entropy:       J/K/mol\n"
        "natom:     2\nnum_modes: 60\nnum_integrated_modes: 54\nzero_point_energy: 4.5\n\n"
        "thermal_properties:\n- temperature: 0.0\n  free_energy: 4.5\n  entropy: 0.0\n"
        "  heat_capacity: 0.0\n- temperature: 300.0\n  free_energy: 1.0\n  entropy: 40.0\n"
        "  heat_capacity: 45.0\n")
    data = thermo.read_folder(tmp_path)
    assert (data.atoms, data.zero_point, data.imaginary_share) == (2, 4.5, pytest.approx(0.05))
    assert thermo.at(data, 150)["entropy"] == pytest.approx(20)
    # The three acoustic modes at Γ are always missing. They do not make a crystal unstable.
    path.write_text(path.read_text().replace("modes: 54", "modes: 57"))
    data = thermo.read_folder(tmp_path)
    assert data.imaginary_share == 0 and not text(thermo.assess(data), "problem")
    assert "acoustic modes" in text(thermo.assess(data), "good")


def test_work_function_input():
    text = vasp_inputs.make_incar(SLAB, "Work function", 520, False, True, False)
    assert "LVHAR  = .TRUE." in text and "IDIPOL = 3" in text
