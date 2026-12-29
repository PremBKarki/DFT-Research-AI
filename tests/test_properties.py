"""Phase 5 calculations, checked against exact results and published values."""

from types import SimpleNamespace

import numpy as np
import pytest
from pymatgen.core import Lattice, Structure

from tools.energies import read_total
from tools import band_analysis as bands
from tools import dos_analysis, magnetic_analysis, vasp_inputs
from tools import elastic_analysis as elastic
from tools import optical_analysis as optical
from tools import phonon_analysis as phonon
from tools import transport_analysis as transport

K = np.array([[0, 0, 0], [0.25, 0, 0], [0.5, 0, 0]])
SILICON = Structure.from_spacegroup("Fd-3m", Lattice.cubic(5.43), ["Si"], [[0, 0, 0]])
LAYER = Structure(Lattice.hexagonal(3.3, 24.0), ["Sc", "Sc", "C"],
                  [[1 / 3, 2 / 3, 0.55], [2 / 3, 1 / 3, 0.45], [0, 0, 0.5]])


def levels(findings, level):
    return " ".join(finding.text for finding in findings if finding.level == level)


# Bands ---------------------------------------------------------------------------------


def test_indirect_gap_from_electron_count():
    energies = {"all": np.array([[0.0, 3.0], [0.5, 2.5], [1.0, 2.9]])}
    gap = bands.find_gap(energies, 2, 2, K)
    assert (gap.kind, gap.direct) == ("gap", False)
    assert gap.gap == pytest.approx(1.5)
    assert gap.direct_gap == pytest.approx(1.9)
    assert (gap.vbm_k, gap.cbm_k) == ([0.5, 0, 0], [0.25, 0, 0])


def test_metals_touching_bands_and_missing_empty_bands():
    overlap = {"all": np.array([[0.0, 1.0], [0.5, 0.6], [1.2, 1.5]])}
    assert bands.find_gap(overlap, 2, 2, K).kind == "metal"
    assert bands.find_gap(overlap, 1, 2, K).kind == "metal"  # half-filled band
    touching = {"all": np.array([[0.0, 1.0], [0.5, 0.5], [0.2, 1.5]])}
    assert bands.find_gap(touching, 2, 2, K).kind == "touching"
    with pytest.raises(ValueError, match="NBANDS"):
        bands.find_gap(overlap, 4, 2, K)


def test_spin_polarized_gap_and_half_metal():
    up = np.array([[-2.0, -1.0, 3.0]] * 3)
    down = np.array([[-1.5, 2.0, 4.0]] * 3)
    gap = bands.find_gap({"up": up, "down": down}, 3, 1, K)
    assert (gap.gap, gap.vbm, gap.cbm) == (3.0, -1.0, 2.0)
    crossing = np.array([[-1.0], [0.0], [1.0]])
    assert bands.spin_gap(crossing, 0.2) is None
    assert bands.spin_gap(down, 0.2) == pytest.approx(3.5)


def test_path_break_and_labels():
    points = np.array([[0, 0, 0], [0.1, 0, 0], [0.2, 0, 0], [0.5, 0.5, 0], [0.5, 0.4, 0],
                       [0.5, 0.3, 0]])
    distances, breaks = bands.path_distances(points, np.eye(3))
    assert breaks == [3]
    assert distances[-1] == pytest.approx(0.4)  # the jump has no length
    text = "path\n40\nLine-mode\nReciprocal\n0 0 0 ! \\Gamma\n0.5 0 0 ! M\n"
    assert bands.read_labels(text) == [([0, 0, 0], "Γ"), ([0.5, 0, 0], "M")]


def _vasprun(**changes):
    data = SimpleNamespace(
        final_structure=LAYER, vasp_version="6.4", run_type="GGA", incar={},
        parameters={"NELECT": 2.0, "ENMAX": 520.0, "ISPIN": 1, "ISMEAR": 0, "SIGMA": 0.05},
        actual_kpoints=[[0, 0, 0], [0.1, 0, 0], [0.2, 0, 0], [0.3, 0, 0]],
        actual_kpoints_weights=[0.25] * 4, kpoints=SimpleNamespace(style="Line_mode"),
        eigenvalues={1: np.array([[[0.0 + i / 10, 1], [2.0, 0]] for i in range(4)])},
        efermi=5.0,
    )
    vars(data).update(changes)
    return data


def _use(monkeypatch, module, data, folder):
    (folder / "vasprun.xml").write_text("")
    monkeypatch.setattr(module, "open_vasprun", lambda *args, **options: data)


def test_read_bands_warns_about_a_wrong_fermi_energy(monkeypatch, tmp_path):
    _use(monkeypatch, bands, _vasprun(), tmp_path)
    report = bands.read_bands(tmp_path)
    assert report.is_path and report.gap.gap == pytest.approx(1.7)
    assert "Fermi energy used lies outside" in levels(bands.assess(report), "warning")
    fixed = bands.with_fermi(report, 1.0)
    assert "lies outside" not in levels(bands.assess(fixed), "warning")


def test_hybrid_path_uses_only_points_without_weight(monkeypatch, tmp_path):
    _use(monkeypatch, bands, _vasprun(actual_kpoints_weights=[0.5, 0.5, 0, 0]), tmp_path)
    report = bands.read_bands(tmp_path)
    assert report.is_path and len(report.kpoints) == 2
    # The highest filled state (0.3 eV) lies on the regular grid, not on the path (0.1 eV).
    _use(monkeypatch, bands, _vasprun(actual_kpoints_weights=[0, 0, 0.5, 0.5]), tmp_path)
    report = bands.read_bands(tmp_path)
    assert len(report.kpoints) == 2 and report.gap.gap == pytest.approx(1.7)


def test_dos_at_fermi_energy(monkeypatch, tmp_path):
    grid = np.linspace(-1, 9, 1001)
    data = _vasprun(
        efermi=4.0, pdos=[],
        tdos=SimpleNamespace(energies=grid, densities={1: grid * 0 + 3, -1: grid * 0 + 1}),
    )
    _use(monkeypatch, dos_analysis, data, tmp_path)
    dos = dos_analysis.read_dos(tmp_path)
    assert dos.at_fermi == {"up": 3.0, "down": 1.0}
    assert dos.polarization == pytest.approx(0.5)
    assert dos.energies[0] == pytest.approx(-5)
    assert "LORBIT" in levels(dos_analysis.assess(dos), "warning")


def test_dos_of_a_relaxation_is_refused(monkeypatch, tmp_path):
    grid = np.linspace(-1, 9, 1001)
    data = _vasprun(efermi=4.0, pdos=[], tdos=SimpleNamespace(energies=grid, densities={1: grid * 0 + 0.4}))
    _use(monkeypatch, dos_analysis, data, tmp_path)
    dos_analysis.read_dos(tmp_path)  # two electrons in 5 eV
    data.parameters["NSW"] = 100
    dos_analysis.read_dos(tmp_path)  # the sum is right, so this version did not divide
    data.tdos.densities = {1: grid * 0 + 0.004}
    with pytest.raises(ValueError, match="divides the density of states"):
        dos_analysis.read_dos(tmp_path)


# Magnetism -----------------------------------------------------------------------------

OUTCAR = """ vasp.6.4.2 20Jul23 complex
   VRHFIN =Sc: 3p4s3d
   VRHFIN =N: s2p3
   ions per type =               2   2
   LNONCOLLINEAR =      F non collinear calculations
   ISPIN  =      2    spin polarized calculation?
   number of dos      NEDOS =    301   number of ions     NIONS =      4
   ENCUT  =  {encut} eV
   NELM   =     60;
   NSW    =      0
--------------------- Iteration      1(   1)  ---------------------
 number of electron      32.0000000 magnetization       {total}
------------------------ aborting loop because EDIFF is reached ------
  energy  without entropy=      {energy}  energy(sigma->0) =      {energy}

 magnetization (x)

# of ion       s       p       d       tot
------------------------------------------
    1        0.010   0.020   {first}   {first}
    2        0.010   0.020   {second}   {second}
    3        0.000   0.010   0.000   0.010
    4        0.000   0.010   0.000   0.010
--------------------------------------------------
tot          0.020   0.060   0.000   0.000

 General timing and accounting informations for this job:
"""


def outcar(folder, first="0.900", second="0.900", total="2.0000000", energy="-40.0", encut="520.0"):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "OUTCAR").write_text(
        OUTCAR.format(first=first, second=second, total=total, energy=energy, encut=encut)
    )
    return magnetic_analysis.read_moments(folder)


def test_moments_and_patterns(tmp_path):
    fm = outcar(tmp_path / "fm")
    assert (fm.formula, fm.units, fm.elements) == ("ScN", 2, ["Sc", "Sc", "N", "N"])
    assert fm.order == "Ferromagnetic"
    assert fm.total == [2.0] and fm.atom_sum[0] == pytest.approx(1.82)
    assert outcar(tmp_path / "afm", second="-0.900", total="0.0").order.startswith("Antiferro")
    assert outcar(tmp_path / "fi", second="-0.400", total="0.5").order.startswith("Ferrimag")
    assert outcar(tmp_path / "nm", "0.000", "0.000", "0.0").order == "Non-magnetic"


def totals(root, *names):
    return [read_total(root / name) for name in names]


def test_comparison_checks_u_and_kpoints(tmp_path):
    runs = {"fm": outcar(tmp_path / "fm"), "afm": outcar(tmp_path / "afm", second="-0.900")}
    both = totals(tmp_path, "fm", "afm")
    assert "k-point grid is not known" in levels(magnetic_analysis.compare(runs, both)[1], "warning")
    both[0].grid, both[1].grid = (12, 12, 1), (9, 9, 1)
    both[0].hubbard, both[1].hubbard = {"Sc": 3.0}, {"Sc": 5.0}
    found = levels(magnetic_analysis.compare(runs, both)[1], "problem")
    assert "U of Sc differs" in found and "12 × 12 × 1" in found
    both[1].grid, both[1].hubbard = both[0].grid, both[0].hubbard
    assert not levels(magnetic_analysis.compare(runs, both)[1], "problem")


def test_compare_configurations(tmp_path):
    fm = outcar(tmp_path / "fm")
    afm = outcar(tmp_path / "afm", second="-0.900", total="0.0", energy="-40.1")
    rows, findings = magnetic_analysis.compare(
        {"FM": fm, "AFM": afm}, totals(tmp_path, "fm", "afm"))
    assert [row["calculation"] for row in rows] == ["AFM", "FM"]
    assert rows[1]["relative_mev_per_fu"] == pytest.approx(50)
    assert not levels(findings, "problem")
    other = outcar(tmp_path / "other", encut="400.0")
    assert "ENCUT" in levels(magnetic_analysis.compare(
        {"a": fm, "b": other}, totals(tmp_path, "fm", "other"))[1], "problem")
    with pytest.raises(ValueError):
        magnetic_analysis.compare({"FM": fm}, totals(tmp_path, "fm"))


def test_run_without_spin_is_the_nonmagnetic_reference(tmp_path):
    fm = outcar(tmp_path / "fm")
    text = (tmp_path / "fm" / "OUTCAR").read_text().split(" magnetization (x)")[0]
    (tmp_path / "nm").mkdir()
    (tmp_path / "nm" / "OUTCAR").write_text(
        text.replace("magnetization       2.0000000", "")
        .replace("-40.0", "-39.8")
        .replace("ISPIN  =      2", "ISPIN  =      1"))
    with pytest.raises(ValueError, match="no atomic moments"):
        magnetic_analysis.read_moments(tmp_path / "nm")
    nm = magnetic_analysis.read_moments(tmp_path / "nm", allow_no_spin=True)
    rows, findings = magnetic_analysis.compare(
        {"NM": nm, "FM": fm}, totals(tmp_path, "nm", "fm"))
    assert [(r["calculation"], r["moment_per_fu"]) for r in rows] == [("FM", 1.0), ("NM", 0.0)]
    assert rows[1]["relative_mev_per_fu"] == pytest.approx(100)
    assert rows[1]["pattern"].startswith("Non-magnetic") and "NM" in levels(findings, "good")
    # Moments that were calculated but not written stay an error.
    (tmp_path / "nm" / "OUTCAR").write_text(text)
    with pytest.raises(ValueError, match="no atomic moments"):
        magnetic_analysis.read_moments(tmp_path / "nm", allow_no_spin=True)


# Elastic constants ---------------------------------------------------------------------


def cubic(c11, c12, c44):
    c = np.zeros((6, 6))
    c[:3, :3] = c12
    c[range(3), range(3)] = c11
    c[range(3, 6), range(3, 6)] = c44
    return c


def test_pugh_verdict():
    assert "ductile" in elastic.ductility(2.92)
    assert "brittle" in elastic.ductility(1.2) and "not above" in elastic.ductility(1.75)


def test_cubic_moduli():
    values = elastic.moduli(cubic(165.7, 63.9, 79.6))  # silicon, experiment
    assert values["bulk_hill"] == pytest.approx((165.7 + 2 * 63.9) / 3)
    assert values["shear_voigt"] == pytest.approx((165.7 - 63.9 + 3 * 79.6) / 5)
    assert values["shear_reuss"] == pytest.approx(
        5 * (165.7 - 63.9) * 79.6 / (4 * 79.6 + 3 * (165.7 - 63.9)))
    isotropic = elastic.moduli(cubic(200, 100, 50))
    assert isotropic["universal_anisotropy"] == pytest.approx(0, abs=1e-9)
    assert isotropic["poisson_hill"] == pytest.approx(1 / 3)


def test_stability():
    findings, tests = elastic.assess(cubic(165.7, 63.9, 79.6), "cubic")
    assert not levels(findings, "problem") and all(met for _, met in tests)
    findings, tests = elastic.assess(cubic(100, 120, 50), "cubic")
    assert "unstable" in levels(findings, "problem") and not tests[0][1]
    assert elastic.assess(cubic(165.7, 63.9, 79.6), "hexagonal")[1] == []  # wrong form


@pytest.mark.parametrize("system", ["hexagonal", "trigonal", "tetragonal", "orthorhombic"])
def test_conditions_agree_with_eigenvalues(system):
    random = np.random.default_rng(1)
    seen = set()
    for _ in range(400):
        c = np.zeros((6, 6))
        c11, c12, c13, c33, c44, c66 = random.uniform([20, -90, -90, 20, -20, -20], 100)
        c[:3, :3] = [[c11, c12, c13], [c12, c11, c13], [c13, c13, c33]]
        if system in ("hexagonal", "trigonal"):
            c66 = (c11 - c12) / 2
        c[3, 3], c[4, 4], c[5, 5] = c44, c44, c66
        if system == "trigonal":
            c14, c15 = random.uniform(-40, 40, 2)
            for i, j, value in ((0, 3, c14), (1, 3, -c14), (4, 5, c14),
                                (0, 4, c15), (1, 4, -c15), (3, 5, -c15)):
                c[i, j] = c[j, i] = value
        if system == "tetragonal":
            c16 = random.uniform(-40, 40)
            c[0, 5] = c[5, 0] = c16
            c[1, 5] = c[5, 1] = -c16
        if system == "orthorhombic":
            c[1, 1], c[4, 4] = random.uniform(20, 100), random.uniform(-20, 100)
            c[1, 2] = c[2, 1] = random.uniform(-90, 100)
        stable = np.linalg.eigvalsh(c).min() > 0
        assert all(met for _, met in elastic.conditions(c, system)) == stable
        seen.add(bool(stable))
    assert seen == {True, False}


def test_layer_constants_do_not_depend_on_vacuum():
    c = np.diag([200.0, 200, 1, 1, 1, 70])
    c[0, 1] = c[1, 0] = 60
    thin, thick = elastic.layer_constants(c, 20), elastic.layer_constants(c / 2, 40)
    assert thin["C11"] == pytest.approx(400)  # 200 GPa x 20 angstrom
    assert thin["young_x"] == pytest.approx(thick["young_x"]) == pytest.approx(400 - 120**2 / 400)
    assert thin["poisson_xy"] == pytest.approx(0.3)


def test_read_elastic_changes_vasp_order_and_units(tmp_path):
    rows = np.diag([1000.0, 1000, 1000, 100, 200, 300])  # kBar; xy, yz, zx
    (tmp_path / "OUTCAR").write_text(
        "   VRHFIN =C: s2p2\n   ions per type =               1\n"
        "      direct lattice vectors                 reciprocal lattice vectors\n"
        " 3.000000000  0.000000000  0.000000000  0.3 0.0 0.0\n"
        " 0.000000000  3.000000000  0.000000000  0.0 0.3 0.0\n"
        " 0.000000000  0.000000000  3.000000000  0.0 0.0 0.3\n"
        " position of ions in fractional coordinates (direct lattice)\n"
        "  0.00000000  0.00000000  0.00000000\n\n"
        " TOTAL ELASTIC MODULI (kBar)\n Direction    XX\n ------\n"
        + "\n".join("XX " + " ".join(f"{v:.4f}" for v in row) for row in rows) + "\n"
    )
    matrix, structure = elastic.read_elastic(tmp_path)
    assert np.diag(matrix).tolist() == pytest.approx([100, 100, 100, 20, 30, 10])
    assert len(structure) == 1
    with pytest.raises(ValueError, match="symmetric"):
        elastic.parse_matrix("1 9 0 0 0 0\n" + "0 1 0 0 0 0\n" * 5)


# Phonons -------------------------------------------------------------------------------


def band_yaml(path, frequencies):
    head = "nqpoint: 3\nnpath: 1\nsegment_nqpoint:\n- 3\nlabels:\n- [ '$\\Gamma$', 'M' ]\n"
    head += ("reciprocal_lattice:\n- [ 0.3, 0.0, 0.0 ] # a*\n- [ 0.0, 0.3, 0.0 ] # b*\n"
             "- [ 0.0, 0.0, 0.05 ] # c*\nnatom: 1\n\nphonon:\n")
    for i, row in enumerate(frequencies):
        head += f"- q-position: [ {i / 4:.7f}, 0.0000000, 0.0000000 ]\n  distance: {i / 10}\n  band:\n"
        head += "".join(f"  - # {j + 1}\n    frequency: {f:.10f}\n" for j, f in enumerate(row))
    path.write_text(head)
    return phonon.read_bands(path)


def test_soft_optical_mode_at_gamma_is_a_problem(tmp_path):
    path = tmp_path / "band.yaml"
    soft = band_yaml(path, [[-0.9, -0.01, 0, 0.01], [1, 2, 3, 4], [2, 3, 4, 5]])
    assert "optical branch" in levels(phonon.assess({"bands": soft, "dos": None}), "problem")
    # Acoustic branches that miss zero by a little stay a warning.
    noisy = band_yaml(path, [[-0.12, -0.1, 0.1, 4], [1, 2, 3, 4], [2, 3, 4, 5]])
    found = phonon.assess({"bands": noisy, "dos": None})
    assert not levels(found, "problem") and "often numerical" in levels(found, "warning")


def test_phonon_stability(tmp_path):
    path = tmp_path / "band.yaml"
    stable = band_yaml(path, [[-0.01, 0, 0], [1, 2, 3], [2, 3, 4]])
    assert stable.ticks == [(0.0, "Γ"), (0.2, "M")]
    assert "No imaginary" in levels(phonon.assess({"bands": stable, "dos": None}), "good")
    unstable = band_yaml(path, [[0, 0, 0], [1, 2, 3], [-2, 3, 4]])
    assert (unstable.lowest, unstable.lowest_q) == (-2, [0.5, 0, 0])
    assert "unstable" in levels(phonon.assess({"bands": unstable, "dos": None}), "problem")
    noisy = band_yaml(path, [[-0.3, 0, 0], [1, 2, 3], [2, 3, 4]])
    findings = phonon.assess({"bands": noisy, "dos": None})
    assert "close to Γ" in levels(findings, "warning") and not levels(findings, "problem")
    path.write_text("hello")
    with pytest.raises(ValueError):
        phonon.read_bands(path)


# Optics --------------------------------------------------------------------------------


def test_optical_functions():
    # eps = (2 + 1i)^2 = 3 + 4i, so n = 2 and k = 1
    values = optical.spectra(np.array([1.0]), np.array([3.0]), np.array([4.0]))
    assert values["refractive_index"][0] == pytest.approx(2)
    assert values["extinction"][0] == pytest.approx(1)
    assert values["reflectivity"][0] == pytest.approx(2 / 10)
    assert values["absorption"][0] == pytest.approx(1.01354e5, rel=1e-4)  # 4 pi k / wavelength
    assert values["energy_loss"][0] == pytest.approx(4 / 25)


def test_graphene_absorbance_is_pi_alpha():
    # Exact result for Dirac electrons: sigma = e^2 / 4 hbar, absorbance = pi / 137
    height, energy = 20.0, np.array([1.0, 2.0])
    imaginary = np.pi / 137.036 * optical.HBAR_C / (energy * height * 1e-8)
    # The sheet formula with s = pi / 137 gives s / (1 + s / 2)^2.
    exact = [0.022925 / (1 + 0.022925 / 2) ** 2] * 2
    one = np.ones(2)
    assert optical.absorbance(energy, one, imaginary, height) == pytest.approx(exact, rel=1e-3)
    assert optical.absorbance(energy, one, imaginary / 2, 40.0) == pytest.approx(exact, rel=1e-3)


def test_absorbance_of_a_strong_absorber_stays_below_half():
    energy, one = np.array([3.0]), np.ones(1)
    unit = optical.HBAR_C / (3.0 * 20.0 * 1e-8)  # eps2 that gives s = 1
    assert optical.absorbance(energy, one, 0.2 * unit * one, 20.0) == pytest.approx([0.2 / 1.21])
    assert optical.absorbance(energy, one, 2 * unit * one, 20.0) == pytest.approx([0.5])
    assert optical.absorbance(energy, one, 9 * unit * one, 20.0) < 0.5
    # A real part away from 1 reflects light and lowers the absorbance.
    assert optical.absorbance(energy, one + unit, unit * one, 20.0) == pytest.approx([0.4])


def test_dos_beside_a_gap_is_not_called_a_metal():
    grid = np.linspace(-5, 5, 2001)

    def report(density, **options):
        level = float(np.interp(0, grid, density))
        return dos_analysis.assess(dos_analysis.Dos(
            grid, 1.0, {"all": density}, {}, {"all": level}, {"SIGMA (eV)": 0.05}, **options))

    # Valence band up to 0 and conduction band from 1.5 eV, both smeared
    semiconductor = 1 / (1 + np.exp(grid / 0.05)) + 1 / (1 + np.exp((1.5 - grid) / 0.05))
    assert "semiconductor" in levels(report(semiconductor), "warning")
    assert "as in a metal" not in levels(report(semiconductor), "good")
    assert "as in a metal" in levels(report(np.ones_like(grid)), "good")
    # The energy range usually starts below all bands; this empty part is no gap.
    assert "as in a metal" in levels(report(np.where(grid > -0.2, 1.0, 0.0)), "good")
    assert "lie on lines" in levels(report(np.ones_like(grid), on_path=True), "warning")


# Transport -----------------------------------------------------------------------------


def test_boltztrap_versions(tmp_path):
    row = "{mu} {t} 40 1 1E-4 1E19 0 {kappa} 0 0\n"
    text = "".join(row.format(mu=mu, t=t, kappa=1e14) for mu in (0.0, 0.1) for t in (300, 600))
    old, new = tmp_path / "old.trace", tmp_path / "new.trace"
    old.write_text("#  Ef[Ry] T [K] N DOS(Ef) S s/t R_H kappa0 c chi\n" + text)
    new.write_text("#  Ef[Ry] T[K] N DOS S[V/K] sigma/tau0[1/(ohm*m*s)] RH kappae/tau0 cv chi\n"
                   + text)
    first, second = transport.read_transport(old), transport.read_transport(new)
    assert first.temperatures.tolist() == [300, 600]
    assert first.chemical_potential[1] == pytest.approx(1.3605693)
    # kappa_e = kappa_0 - T sigma S^2 = 1e14 - 300 * 1e19 * 1e-8
    assert first.thermal["average"][0, 0] == pytest.approx(1e14 - 3e13)
    assert second.thermal["average"][0, 0] == pytest.approx(1e14)
    curves = transport.coefficients(second, "average", 0, 1e-14)
    assert curves["seebeck"][0] == pytest.approx(100)
    assert curves["conductivity"][0] == pytest.approx(1e5)
    assert curves["power_factor"][0] == pytest.approx(1.0)  # mW/(m K^2)
    new.write_text(new.read_text().rsplit("\n", 2)[0])
    with pytest.raises(ValueError):
        transport.read_transport(new)


def test_mobility_of_mos2():
    # Cai, Zhang and Zhang, J. Am. Chem. Soc. 136, 6269 (2014): about 72 cm2/(V s), factor 2/3
    value = transport.mobility_2d(127.44, 0.46, 0.46, 10.88, 300)
    assert value * 2 / 3 == pytest.approx(72.16, rel=0.01)
    with pytest.raises(ValueError):
        transport.mobility_2d(100, 0.5, 0.5, 0, 300)


# Input files ---------------------------------------------------------------------------


def test_band_path_of_layer_and_bulk():
    text = vasp_inputs.make_band_kpoints(LAYER)
    assert bands.read_labels(text)[3] == ([0.33333333, 0.33333333, 0.0], "K")
    with pytest.raises(ValueError, match="primitive"):
        vasp_inputs.make_band_kpoints(SILICON)
    from tools.structure_analyzer import transform

    assert "! X" in vasp_inputs.make_band_kpoints(transform(SILICON, "primitive"))


def test_new_input_kinds():
    band = vasp_inputs.make_incar(LAYER, "Band structure", 520, True, True, False)
    assert "ICHARG = 11" in band and "ISMEAR = 0" in band
    strain = vasp_inputs.make_incar(LAYER, "Elastic constants", 700, False, True, False)
    assert "IBRION = 6" in strain and "ISIF   = 3" in strain and "1E-7" in strain
    assert "LOPTICS" in vasp_inputs.make_incar(LAYER, "Optical properties", 520, False, False, False)
