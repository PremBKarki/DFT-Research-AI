"""Bands and DOS without vasprun.xml, and the stress left in a layer."""

import pytest

from tools import band_analysis, dos_analysis
from tools.calculation_summary import collect
from tools.structure_analyzer import read_structure
from tools.vasp_reader import check_folder, layer_stress, read_outcar

POSCAR = "ScN\n1.0\n3 0 0\n0 3 0\n0 0 20\nSc N\n1 1\nDirect\n0 0 0.45\n0.5 0.5 0.55\n"
OUTCAR = """ vasp.6.4.2 20Jul23 complex
   VRHFIN =Sc: 3p4s3d
   VRHFIN =N: s2p3
   ions per type =               1   1
   k-points           NKPTS =      4   k-points in BZ     NKDIM =      4   number of bands    NBANDS=      3
   LNONCOLLINEAR =      {soc} non collinear calculations
   LSORBIT =      {soc}    spin-orbit coupling
   ISPIN  =      {spin}    spin polarized calculation?
   number of dos      NEDOS =      5   number of ions     NIONS =      2
   ENCUT  =  520.0 eV
   ISMEAR =     0;   SIGMA  =   0.05
   NELECT =       {electrons}    total number of electrons
   GGA     =    PE    GGA type
   LEXCH   =     8    internal setting for exchange type
--------------------- Iteration      1(   1)  ---------------------
------------------------ aborting loop because EDIFF is reached ------
 E-fermi :   1.0000     XC(G=0):  -1.0     alpha+bet : -1.0
  energy  without entropy=      -10.0  energy(sigma->0) =      -10.0
  in kB     {stress}
  external pressure =      -10.00 kB  Pullay stress =        0.00 kB
 General timing and accounting informations for this job:
"""
LINE = "path\n 4\nLine-mode\nReciprocal\n0 0 0 GAMMA\n0.5 0 0 M\n"
GRID = "grid\n0\nGamma\n4 1 1\n"


def folder(path, spin=1, electrons=2.0, soc="F", kpoints=LINE, stress="-20 -20 0 0 0 0"):
    (path / "OUTCAR").write_text(
        OUTCAR.format(spin=spin, electrons=electrons, soc=soc, stress=stress))
    (path / "POSCAR").write_text(POSCAR)
    (path / "CONTCAR").write_text("")  # as in a run without ionic steps yet
    (path / "KPOINTS").write_text(kpoints)
    lines = [f"2 2 1 {spin}", "1", "1", "CAR", "ScN", f"{electrons:.0f} 4 3"]
    for k in range(4):
        lines += ["", f"{k / 6:.6f} 0.0 0.0 0.25"]
        for band, energy in enumerate((0.1 * k, 2.0 - 0.1 * k, 5.0), 1):
            up = [energy] if spin == 1 else [energy, energy + 0.05]
            lines.append(" ".join(map(str, [band, *up, *(0.0 for _ in up)])))
    (path / "EIGENVAL").write_text("\n".join(lines) + "\n")
    return path


def doscar(path, columns, spin=1, ions=2):
    head = "3.00000000    -1.00000000    5      1.00000000      1.00000000"
    lines = ["2 2 1 0", "1", "1", "CAR", "ScN", head]
    for i in range(5):
        lines.append(" ".join(map(str, [i - 1.0, *[i + s for s in range(spin)], *[0.0] * spin])))
    for ion in range(ions):
        lines.append(head)
        for i in range(5):
            # Column number + 10 for the second atom; one value with a short exponent
            lines.append(f"{i - 1.0} " + " ".join(str(c + 10 * ion) for c in range(1, columns))
                         + " 1.0-100")
    (path / "DOSCAR").write_text("\n".join(lines) + "\n")
    return path


def test_gap_from_eigenval(tmp_path):
    bands = band_analysis.read_bands(folder(tmp_path))
    assert bands.source == "EIGENVAL and OUTCAR" and bands.is_path
    assert bands.gap.kind == "gap"
    assert bands.gap.gap == pytest.approx(1.7 - 0.3)
    assert bands.fermi == 1.0 and bands.ticks[0][1] == "Γ"
    assert bands.settings["functional"] == "PBE" and bands.settings["ENCUT (eV)"] == 520


def test_spin_columns_and_odd_electrons(tmp_path):
    bands = band_analysis.read_bands(folder(tmp_path, spin=2, electrons=3.0))
    assert set(bands.energies) == {"up", "down"}
    assert bands.energies["down"][0, 0] == pytest.approx(0.05)
    # Three electrons fill both spins of band 1 and spin up of band 2.
    assert bands.gap.kind == "metal"


def test_spin_orbit_coupling_puts_one_electron_in_each_state(tmp_path):
    bands = band_analysis.read_bands(folder(tmp_path, soc="T"))
    assert bands.gap.gap == pytest.approx(3.0)


def test_grid_is_not_drawn_as_a_path(tmp_path):
    assert not band_analysis.read_bands(folder(tmp_path, kpoints=GRID)).is_path


def test_files_of_different_runs_or_unfinished_files_are_refused(tmp_path):
    folder(tmp_path)
    path = tmp_path / "EIGENVAL"
    text = path.read_text()
    path.write_text(text.replace("2 4 3", "2 5 3"))
    with pytest.raises(ValueError, match="different runs"):
        band_analysis.read_bands(tmp_path)
    path.write_text("\n".join(text.splitlines()[:-1]))
    with pytest.raises(ValueError, match="incomplete"):
        band_analysis.read_bands(tmp_path)
    path.write_text(text.replace("5.0", "****"))
    with pytest.raises(ValueError, match="not made of numbers"):
        band_analysis.read_bands(tmp_path)
    path.write_text("")
    with pytest.raises(ValueError, match="missing or empty"):
        band_analysis.read_bands(tmp_path)
    (tmp_path / "OUTCAR").unlink()
    path.write_text(text)
    with pytest.raises(ValueError, match="OUTCAR of the same run"):
        band_analysis.read_bands(tmp_path)


def test_dos_from_doscar(tmp_path):
    dos = dos_analysis.read_dos(doscar(folder(tmp_path, spin=2), 18, spin=2))
    assert dos.source == "DOSCAR and OUTCAR"
    assert dos.energies.tolist() == pytest.approx([-2, -1, 0, 1, 2])
    assert dos.at_fermi == {"up": 2.0, "down": 3.0}
    assert list(dos.projected) == ["Sc", "N"]
    # s has columns 1 (up) and 2 (down); p has 3, 5, 7 (up); the second atom adds 10 to each.
    assert dos.projected["Sc"]["s"]["down"][0] == 2
    assert dos.projected["Sc"]["p"]["up"][0] == 3 + 5 + 7
    assert dos.projected["N"]["p"]["up"][0] == 13 + 15 + 17
    assert dos.projected["Sc"]["d"]["down"][0] == pytest.approx(10 + 12 + 14 + 16)


def test_noncollinear_dos_uses_only_the_total_of_each_orbital(tmp_path):
    dos = dos_analysis.read_dos(doscar(folder(tmp_path, soc="T"), 16))
    assert list(dos.projected["Sc"]) == ["s", "p", "d", "f"]
    assert dos.projected["Sc"]["p"]["all"][0] == 5


def test_dos_without_projection_and_wrong_files(tmp_path):
    doscar(folder(tmp_path), 9, ions=0)
    assert not dos_analysis.read_dos(tmp_path).projected
    doscar(tmp_path, 9, ions=1)
    with pytest.raises(ValueError, match="incomplete"):
        dos_analysis.read_dos(tmp_path)
    text = (tmp_path / "DOSCAR").read_text().replace("1.00000000      1.0", "2.00000000      1.0")
    (tmp_path / "DOSCAR").write_text(text)
    with pytest.raises(ValueError, match="different runs"):
        dos_analysis.read_dos(tmp_path)


def test_comparison_uses_the_text_files(tmp_path):
    doscar(folder(tmp_path, spin=2, electrons=3.0, kpoints=GRID), 18, spin=2)
    values = collect(tmp_path).values
    assert values["Electronic type"] == "Metal"
    assert values["DOS at the Fermi energy"] == pytest.approx(5.0)


def test_stress_left_in_a_layer(tmp_path):
    findings = check_folder(folder(tmp_path))["findings"]
    text = next(f.text for f in findings if "in-plane stress" in f.text)
    assert "-20.0 kB (-4.0 N/m" in text and "shrink" in text


def test_stress_per_length_does_not_depend_on_vacuum():
    # Twice the cell height halves the stress in kB.
    small, large = (read_structure("POSCAR", POSCAR.replace("0 0 20", f"0 0 {c}")) for c in (20, 40))
    first, second = layer_stress([20, 20, 0, 0, 0, 0], small), layer_stress([10, 10, 0, 0, 0, 0], large)
    assert "4.0 N/m" in first[0].text and "4.0 N/m" in second[0].text and "expand" in first[0].text


def test_no_stress_warning_when_relaxed_bulk_or_unknown(tmp_path):
    layer = read_structure("POSCAR", POSCAR)
    assert not layer_stress([-2, -2, 0, 0, 0, 0], layer)
    bulk = read_structure("POSCAR", POSCAR.replace("0 0 20", "0 0 4"))
    assert not layer_stress([-20, -20, 0, 0, 0, 0], bulk)
    assert read_outcar(folder(tmp_path, stress="*** 1 1 1 1 1") / "OUTCAR").stress is None
