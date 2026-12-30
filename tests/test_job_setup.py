"""Complete packages. run.sh is started with small stand-in programs, never with VASP or QE."""

import io
import os
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest
from pymatgen.core import Lattice, Structure
from streamlit.testing.v1 import AppTest

from core import workflows
from tools import band_analysis, convergence_analysis, dos_analysis, job_setup, qe_files, qe_guide
from tools.calculation_summary import collect
from tools.vasp_inputs import check_inputs

POSCAR = """Sc2 N
1.0
3.2 0 0
-1.6 2.7712812921 0
0 0 20
N Sc
1 2
direct
0 0 0.5
0.3333333333 0.6666666667 0.56
0.6666666667 0.3333333333 0.44
"""
INCAR = """ENCUT = 540
ISMEAR = 1
ISPIN = 2
MAGMOM = 0 1.0 -1.0
LDAU = .TRUE.
LDAUTYPE = 2
LDAUL = -1 2
LDAUU = 0.0 5.0
LDAUJ = 0.0 0.0
ISYM = 0
NCORE = 2
"""


def _bash():
    if os.name != "nt":
        return shutil.which("bash")
    # Windows has its own bash.exe, which needs WSL; use the one of Git.
    git = shutil.which("git")
    for parent in Path(git).parents if git else ():
        if (parent / "usr/bin/bash.exe").is_file():
            return str(parent / "usr/bin/bash.exe")
    return None


QE_RUN = ["relax", "scf", "bands", "dos"]
BASH = _bash()
needs_bash = pytest.mark.skipif(BASH is None, reason="needs bash (Git for Windows)")


@pytest.fixture
def source(tmp_path):
    folder = tmp_path / "source"
    folder.mkdir()
    (folder / "POSCAR").write_text(POSCAR)
    (folder / "INCAR").write_text(INCAR)
    (folder / "KPOINTS").write_text("mesh\n0\nGamma\n12 12 1\n0 0 0\n")
    (folder / "OUTCAR").write_text("   TITEL  = PAW_PBE N 08Apr2002\n   TITEL  = PAW_PBE Sc_sv 07Sep2000\n")
    return folder


@pytest.fixture
def setup(source):
    setup, notes = job_setup.from_folder(source)
    assert not notes
    setup.lattice = [3.1, 3.15, 3.2, 3.25, 3.3]
    return setup


def _write(folder, files):
    for path, text in files.items():
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        (folder / path).write_text(text, encoding="utf-8", newline="\n")
    return folder


def _run(folder, **extra):
    env = os.environ | extra
    env["PATH"] = str(Path(BASH).parent) + os.pathsep + env["PATH"]
    done = subprocess.run([BASH, "run.sh"], cwd=folder, env=env, capture_output=True, text=True,
                          timeout=120)
    return done.returncode, done.stdout + done.stderr


# Settings and files ----------------------------------------------------------------------


def test_settings_come_from_the_calculation(setup):
    assert (setup.cutoff, setup.grid, setup.metal) == (540, (12, 12, 1), True)
    assert setup.moments == [0, 1, -1] and setup.hubbard == {"Sc": 5}
    assert setup.potentials == {"N": "N", "Sc": "Sc_sv"} and setup.other == {"ISYM": "0"}


def test_only_a_structure_gives_notes(tmp_path):
    (tmp_path / "POSCAR").write_text(POSCAR)
    setup, notes = job_setup.from_folder(tmp_path)
    assert setup.moments is None and len(notes) == 3
    assert "ISPIN = 1" in job_setup.vasp_package(setup, ["static"])["01_static/INCAR"]


def test_spin_orbit_run_keeps_its_moments(tmp_path):
    (tmp_path / "POSCAR").write_text(POSCAR)
    incar = "ENCUT = 500\nLSORBIT = .TRUE.\nMAGMOM = 0 0 0  0 0 1  0 0 -1\nPARAM1 = 0.1833\nNUPDOWN = 2\n"
    (tmp_path / "INCAR").write_text(incar)
    setup, notes = job_setup.from_folder(tmp_path)
    assert setup.moments is None and any("along x, y and z" in note for note in notes)
    text = job_setup.vasp_package(setup, ["static"])["01_static/INCAR"]
    assert "MAGMOM = 0 0 0  0 0 1  0 0 -1" in text and "ISPIN" not in text
    assert "PARAM1 = 0.1833" in text and "NUPDOWN = 2" in text and "LMAXMIX = 4" in text
    setup.moments = [0, 2, -2]
    text = job_setup.vasp_package(setup, ["static"])["01_static/INCAR"]
    assert text.count("MAGMOM") == 1 and "MAGMOM = 0 0 0  0 0 2  0 0 -2" in text


def test_moments_are_expanded():
    assert job_setup.expand("3*0.0 1 2 * -1") == [0, 0, 0, 1, -1, -1]
    assert job_setup.expand("1 x") == []


def test_vasp_files_are_consistent(setup):
    files = job_setup.vasp_package(setup, list(job_setup.VASP_STEPS))
    assert "POTCAR" not in files
    for path in files:
        if path.endswith("INCAR"):
            text = files[path]
            assert "LDAUU = 0 5" in text and "MAGMOM = 0 1 -1" in text and "LMAXMIX = 4" in text
            found = check_inputs(text, files[path.replace("INCAR", "KPOINTS")], setup.structure, [])
            assert [f.level for f in found] == ["good"], (path, found)
    assert "ICHARG = 11" in files["05_bands/INCAR"] and "24 24 1" in files["04_dos/KPOINTS"]
    assert "ISIF = 2" in files["02_relax/INCAR"]


def test_what_cannot_be_prepared_is_refused(setup):
    with pytest.raises(ValueError, match="static run"):
        job_setup.vasp_package(setup, ["bands"])
    for name in ("$(rm x)", "a b", "../N", ""):
        setup.potentials["N"] = name
        with pytest.raises(ValueError, match="plain potential name"):
            job_setup.vasp_package(setup, ["static"])
    setup.potentials["N"] = "N"
    setup.other["LHFCALC"] = ".TRUE."
    with pytest.raises(ValueError, match="hybrid"):
        job_setup.vasp_package(setup, ["static", "bands"])
    setup.other = {"LSORBIT": ".TRUE."}
    with pytest.raises(ValueError, match="Spin-orbit"):
        job_setup.qe_package(setup, ["scf"])
    setup.moments = [1]
    with pytest.raises(ValueError, match="starting moments"):
        job_setup.vasp_package(setup, ["static"])


def test_qe_input_has_one_species_for_each_spin(setup):
    files = job_setup.qe_package(setup, QE_RUN)
    text = files["01_relax/pw.in"]
    assert "ntyp = 3" in text and "cell_dofree = '2Dxy'" in text and "assume_isolated = '2D'" in text
    assert re.search(r"starting_magnetization\(2\) = 0.2 .*Sc1", text)
    assert "HUBBARD {ortho-atomic}\n  U Sc1-3d 5\n  U Sc2-3d 5\n" in text
    # The layer is centred at z = 0, which the 2D cut-off of QE needs.
    heights = [float(line.split()[3]) for line in text.split("crystal\n")[-1].splitlines()]
    assert heights == pytest.approx([0, 0.06, -0.06])
    assert "crystal_b" in files["03_bands/pw.in"] and "tetrahedra" in files["04_dos/pw.in"]


def test_qe_package_names_the_settings_it_does_not_copy(setup):
    assert job_setup.qe_notes(setup) == []
    setup.other = {"IVDW": "12", "GGA": "PE", "LHFCALC": ".FALSE.", "NUPDOWN": "-1"}
    assert job_setup.qe_notes(setup) == []
    text = job_setup.qe_package(setup, ["scf"])["01_scf/pw.in"]
    # VASP has no three-body terms; Quantum ESPRESSO adds them unless told otherwise.
    assert "dftd3_version = 4" in text and "dftd3_threebody = .false." in text
    setup.other = {"IVDW": "20", "GGA": "PS", "LHFCALC": ".TRUE.", "METAGGA": "R2SCAN",
                   "LUSE_VDW": ".TRUE.", "NELECT": "31", "NUPDOWN": "2"}
    setup.moments = [0, 0, 0]
    notes = " ".join(job_setup.qe_notes(setup))
    for part in ("IVDW = 20", "GGA = PS", "hybrid", "R2SCAN", "vdW-DF", "NELECT = 31", "NUPDOWN = 2",
                 "no magnetism"):
        assert part in notes
    files = job_setup.qe_package(setup, ["scf"])
    assert "vdw_corr" not in files["01_scf/pw.in"] and "NOTE: NELECT = 31" in files["README.txt"]


def test_zip_is_ready_for_linux():
    data = job_setup.to_zip("Sc2N_vasp", {"run.sh": "a\r\nb\n", "POSCAR": "x"})
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        script = archive.getinfo("Sc2N_vasp/run.sh")
        assert archive.read(script) == b"a\nb\n" and script.external_attr >> 16 & 0o111
        assert not archive.getinfo("Sc2N_vasp/POSCAR").external_attr >> 16 & 0o111


# run.sh ------------------------------------------------------------------------------------

# Energy is a parabola with its minimum at a = 3.23
VASP = r'''
[ "$(cat POTCAR | grep -c TITEL)" = 2 ] || exit 3
grep -q "ICHARG = 11" INCAR && { [ -s CHGCAR ] || exit 4; }
echo run >> "$LOG"
e=$(awk 'NR==3 { a = sqrt($1*$1+$2*$2+$3*$3); printf "%.8f", 20*(a-3.23)^2 - 30 }' POSCAR)
{
echo "   k-points           NKPTS =     19   number of bands    NBANDS=     35"
echo "--------- Iteration      1(  10)  ---------"
[ -n "${BAD:-}" ] || echo "------------------------ aborting loop because EDIFF is reached -------"
echo "  in kB      -1.0  -1.0  0.0  0.0  0.0  0.0"
echo "  energy  without entropy=      $e  energy(sigma->0) =      $e"
echo " reached required accuracy - stopping structural energy minimisation"
echo " General timing and accounting informations for this job:"
} > OUTCAR
cp POSCAR CONTCAR
echo charge > CHGCAR
'''


@pytest.fixture
def vasp(tmp_path, setup):
    library = tmp_path / "library"
    for name in ("N", "Sc_sv"):
        (library / name).mkdir(parents=True)
        (library / name / "POTCAR").write_text(f"   TITEL  = PAW_PBE {name} 01Jan2000\n", newline="\n")
    (tmp_path / "vasp.sh").write_text(VASP, newline="\n")
    folder = _write(tmp_path / "job", job_setup.vasp_package(setup, list(job_setup.VASP_STEPS)))
    log = tmp_path / "log"
    return folder, log, {"VASP": f"bash {(tmp_path / 'vasp.sh').as_posix()}", "LOG": log.as_posix(),
                         "POTCAR_DIR": library.as_posix()}


@needs_bash
def test_vasp_script_runs_all_steps_once(vasp):
    folder, log, env = vasp
    code, output = _run(folder, **env)
    assert code == 0, output
    assert log.read_text().count("run") == 10  # 5 sizes and 5 further steps
    assert float(re.search(r"a = ([\d.]+)", (folder / "01_lattice/result.txt").read_text())[1]) \
        == pytest.approx(3.23, abs=2e-5)
    rows = (folder / "05_bands/POSCAR").read_text().splitlines()
    assert float(rows[2].split()[0]) == pytest.approx(3.23, abs=2e-5)
    assert float(rows[3].split()[1]) == pytest.approx(3.23 * 3**0.5 / 2, abs=2e-5)
    assert float(rows[4].split()[2]) == 20
    assert (folder / "06_optics/INCAR").read_text().count("NBANDS = 105") == 1
    code, output = _run(folder, **env)
    assert code == 0 and log.read_text().count("run") == 10, output


@needs_bash
def test_vasp_script_stops_at_problems(vasp):
    folder, log, env = vasp
    code, output = _run(folder, **env | {"POTCAR_DIR": "/nowhere"})
    assert code == 1 and "Set POTCAR_DIR" in output and not log.exists()
    (folder / "POTCAR").write_text("TITEL = PAW_PBE Sc_sv x\nTITEL = PAW_PBE N x\n", newline="\n")
    code, output = _run(folder, **env)
    assert code == 1 and "this package needs: N Sc_sv" in output and not log.exists()
    (folder / "POTCAR").unlink()
    code, output = _run(folder, **env, BAD="1")
    assert code == 1 and "did not converge" in output and log.read_text().count("run") == 1
    unfinished = folder / "01_lattice/a_3.100/OUTCAR"
    unfinished.write_text("half")
    code, output = _run(folder, **env)
    assert code == 1 and "unfinished" in output and unfinished.read_text() == "half"


@needs_bash
@pytest.mark.parametrize("sizes", [[3.2, 3.24, 3.28, 3.32, 3.36], [3.1, 3.14, 3.18, 3.22, 3.26]])
def test_minimum_next_to_the_edge(tmp_path, setup, vasp, sizes):
    """The lowest energy is the second or the last but one point."""
    _, _, env = vasp
    setup.lattice = sizes
    folder = _write(tmp_path / "near", job_setup.vasp_package(setup, ["lattice"]))
    code, output = _run(folder, **env)
    assert code == 0, output
    assert "a = 3.23000 A" in (folder / "01_lattice/result.txt").read_text()


@needs_bash
def test_minimum_at_the_edge_stops_the_script(tmp_path, setup, vasp):
    _, _, env = vasp
    setup.lattice = [2.95, 3.0, 3.05, 3.1, 3.15]
    folder = _write(tmp_path / "edge", job_setup.vasp_package(setup, ["lattice", "relax"]))
    code, output = _run(folder, **env)
    assert code == 1 and "edge of the scan" in output and not (folder / "02_relax/OUTCAR").exists()


QE = r'''
program=$1; input=$3
mkdir -p ../tmp/Sc2N.save
echo "$program $input" >> "$LOG"
[ "$program" = pw.x ] && cp "$input" ../tmp/Sc2N.save/data-file-schema.xml
echo "     number of Kohn-Sham states=           20"
if grep -q vc-relax "$input"; then
    [ -n "${BAD:-}" ] || echo "     bfgs converged in   3 scf cycles and   2 bfgs steps"
    echo "     End of BFGS Geometry Optimization"
    echo "Begin final coordinates"
    echo "     new unit-cell volume =   1.0 a.u.^3"
    echo "CELL_PARAMETERS (angstrom)"
    printf "   3.30 0.0 0.0\n  -1.65 2.857883832 0.0\n   0.0 0.0 20.0\n\n"
    echo "ATOMIC_POSITIONS (crystal)"
    printf "N 0 0 0\nSc1 0.3333333333 0.6666666667 0.07\nSc2 0.6666666667 0.3333333333 -0.07\n"
    echo "End final coordinates"
fi
echo "   JOB DONE."
'''


# Energies of silicon in Ry: "Computational Materials Science", Tri-Chandra Community (2026), chapter 17
PW = r'''
echo "$3" >> "$LOG"
cut=$(awk '/ecutwfc/ { print $3 }' "$3"); k=$(awk '/K_POINTS/ { getline; print $1 }' "$3")
case $cut in 20) c=0.00067;; 30) c=0.00008;; 40) c=0.00001;; *) c=0;; esac
case $k in 4) d=0.01346;; 5) d=0.00600;; 6) d=0.00165;; 8) d=0.00022;; *) d=0;; esac
e=$(awk -v c=$c -v d=$d 'BEGIN { printf "%.8f", -15.74133 + c + d }')
grep -q "'../../tmp'" "$3" && t=../../tmp || t=../tmp
mkdir -p $t/Si.save; echo xml > $t/Si.save/data-file-schema.xml
echo "!    total energy              =     $e Ry"
echo "   JOB DONE."
'''


def _silicon(n, steps):
    a = 5.431 / 2
    structure = Structure(Lattice([[0, a, a], [a, 0, a], [a, a, 0]]), ["Si", "Si"], [[0] * 3, [0.25] * 3])
    setup = job_setup.Setup(structure, 40, (n, n, n), False, potentials={"Si": "Si.UPF"})
    return job_setup.qe_package(setup, steps)


@needs_bash
@pytest.mark.parametrize("n, finished", [(10, True), (8, False)])
def test_qe_convergence_tests_decide(tmp_path, n, finished):
    """8 x 8 x 8 is 1.5 meV/atom off for silicon, so the later steps must not start."""
    folder = _write(tmp_path / "si", _silicon(n, ["converge", "scf"]))
    (folder / "pseudo").mkdir()
    (folder / "pseudo/Si.UPF").write_text("x")
    (tmp_path / "pw.sh").write_text(PW, newline="\n")
    log = tmp_path / "log"
    env = {"MPI": f"bash {(tmp_path / 'pw.sh').as_posix()}", "LOG": log.as_posix()}
    code, output = _run(folder, **env)
    table = folder / "00_converge/kpoints.dat"
    series = convergence_analysis.from_text(table.read_text(), "k-points in the full grid", 2)
    assert series.values[-1] == round(1.5 * n) ** 3
    assert (folder / "00_converge/cutoff.dat").read_text().count("\n") == 7
    if finished:
        assert code == 0, output
        assert "kpoints: converged from 1000, this package uses 1000" in output
        assert (folder / "01_scf/pw.out").exists()
        assert len(log.read_text().splitlines()) == 11  # 10 tests and the scf run
        code, _ = _run(folder, **env)
        assert code == 0 and len(log.read_text().splitlines()) == 11
    else:
        assert code == 1 and "not converged: kpoints" in output
        assert not (folder / "01_scf/pw.out").exists()
        # A looser limit is the user's own decision.
        code, output = _run(folder, **env, LIMIT="2")
        assert code == 0, output


def test_qe_convergence_changes_one_setting(setup):
    setup.cutoff = 60
    files = job_setup.qe_package(setup, ["converge"])
    inputs = {path: text for path, text in files.items() if path.endswith("pw.in")}
    assert len(inputs) == 10  # 6 cut-offs, 5 grids, one is in both
    for path, text in inputs.items():
        cutoff = float(re.search(r"ecutwfc = (\S+)", text)[1])
        assert f"ecutrho = {8 * cutoff:g} " in text and "outdir = '../../tmp'" in text
        assert cutoff == 60 or "12 12 1 0 0 0" in text, path
        assert re.search(r"K_POINTS automatic\n  \d+ \d+ 1 0 0 0", text)
    assert "Convergence tests" in files["README.txt"]


def test_qe_guide_page(database):
    def show():
        from ui.pages import quantum_espresso

        quantum_espresso.render()

    app = AppTest.from_function(show, default_timeout=60).run()
    assert not app.exception
    titles = [s.value for s in app.subheader]
    assert "3. Solve it self-consistently" in titles and "Practice: silicon" in titles
    files = qe_guide.silicon_package()
    assert "Si.pbe-rrkj.UPF" in files["02_scf/pw.in"] and "5.476" in files["README.txt"]
    assert "nspin" not in files["02_scf/pw.in"] and "smearing = 'gauss'" in files["02_scf/pw.in"]


def test_error_messages_have_a_remedy():
    message = "electrons (1): charge is wrong: smearing is needed"
    assert qe_guide.remedy(message).startswith("For a metal") and qe_guide.remedy("something else") == ""


@needs_bash
def test_qe_script_uses_the_relaxed_structure(tmp_path, setup):
    folder = _write(tmp_path / "qe", job_setup.qe_package(setup, QE_RUN))
    (tmp_path / "qe.sh").write_text(QE, newline="\n")
    log = tmp_path / "log"
    env = {"MPI": f"bash {(tmp_path / 'qe.sh').as_posix()}", "LOG": log.as_posix()}
    code, output = _run(folder, **env)
    assert code == 1 and "pseudo/N was not found" in output
    _write(folder, {"pseudo/N": "x", "pseudo/Sc_sv": "x"})
    code, output = _run(folder, **env)
    assert code == 0, output
    assert [line.split()[0] for line in log.read_text().splitlines()] == [
        "pw.x", "pw.x", "pw.x", "pw.x", "dos.x", "projwfc.x"]
    text = (folder / "03_bands/pw.run.in").read_text()
    assert "nbnd = 30" in text and "Sc1 0.3333333333 0.6666666667 0.07" in text
    assert text.count("CELL_PARAMETERS") == text.count("ATOMIC_POSITIONS") == 1
    assert "nbnd" not in (folder / "02_scf/pw.run.in").read_text()
    assert (folder / "04_dos/data-file-schema.xml").is_file()
    assert _run(folder, **env)[0] == 0 and len(log.read_text().splitlines()) == 6

    broken = _write(tmp_path / "broken", job_setup.qe_package(setup, ["relax", "scf"]))
    _write(broken, {"pseudo/N": "x", "pseudo/Sc_sv": "x"})
    code, output = _run(broken, **env, BAD="1")
    assert code == 1 and "relaxation did not converge" in output


# Results of Quantum ESPRESSO ---------------------------------------------------------------


def _xml(folder, calculation="bands", spin=False, moment="0.0"):
    """A square lattice with a = 10 bohr and alat = 5: k = 0.25 2pi/alat is the X point."""
    ev = 1 / qe_files.HARTREE
    points = [("0 0 0", [-1, 2]), ("0.25 0 0", [0, 1])]
    levels = "".join(
        f'<ks_energies><k_point weight="1.0">{k}</k_point>'
        f'<eigenvalues size="2">{" ".join(str(e * ev) for e in (es + [x + 0.5 for x in es] if spin else es))}'
        "</eigenvalues></ks_energies>" for k, es in points)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / qe_files.XML).write_text(f"""<?xml version="1.0"?>
<qes:espresso xmlns:qes="http://www.quantum-espresso.org/ns/qes/qes-1.0">
<general_info><creator NAME="PWSCF" VERSION="7.3">x</creator></general_info>
<input><control_variables><calculation>{calculation}</calculation></control_variables></input>
<output><atomic_structure nat="1" alat="5.0"><atomic_positions>
<atom name="Sc1" index="1">0 0 0</atom></atomic_positions>
<cell><a1>10 0 0</a1><a2>0 10 0</a2><a3>0 0 40</a3></cell></atomic_structure>
<basis_set><ecutwfc>30</ecutwfc></basis_set><dft><functional>PBE</functional></dft>
<magnetization><total>{moment}</total></magnetization>
<band_structure><lsda>{str(spin).lower()}</lsda><noncolin>false</noncolin><spinorbit>false</spinorbit>
{"<nbnd_up>2</nbnd_up><nbnd_dw>2</nbnd_dw>" if spin else "<nbnd>2</nbnd>"}
<nelec>2.0</nelec><fermi_energy>{0.5 * ev}</fermi_energy>{levels}</band_structure></output>
</qes:espresso>""")
    return folder


def _pdos(folder, spin=False):
    names, row = ("dosup(E) dosdw(E)", "1.0 0.5") if spin else ("dos(E)", "1.5")
    (folder / "Sc.dos").write_text(f"#  E (eV)   {names}  Int dos(E) EFermi =    0.500 eV\n" + "".join(
        f"{e:.3f} {row} 0\n" for e in (-1, 0, 1, 2)))
    for atom, orbital in (("1(Sc1)", "1(s)"), ("1(Sc1)", "2(d)"), ("2(Sc2)", "2(d)")):
        head = "# E (eV) ldosup(E) ldosdw(E) pdosup" if spin else "# E (eV) ldos(E) pdos(E)"
        (folder / f"Sc.pdos_atm#{atom}_wfc#{orbital}").write_text(head + "\n" + "".join(
            f"{e:.3f} 0.2 0.1 9\n" for e in (-1, 0, 1, 2)))


def test_bands_from_qe(tmp_path):
    folder = _xml(tmp_path / "bands")
    (folder / "pw.in").write_text("K_POINTS crystal_b\n 2\n 0 0 0 40 ! Gamma\n 0.5 0 0 1 ! X\nCELL_PARAMETERS\n")
    bands = band_analysis.read_bands(folder)
    assert bands.is_path and bands.kpoints[1] == pytest.approx([0.5, 0, 0])
    assert bands.gap.gap == pytest.approx(1.0) and bands.gap.direct_gap == pytest.approx(1.0)
    assert bands.fermi == pytest.approx(0.5) and "Quantum ESPRESSO" in bands.source
    assert [name for _, name in qe_files.read_labels(folder)] == ["Γ", "X"]
    assert bands.settings["ecutwfc (Ry)"] == 60 and bands.settings["formula"] == "Sc"


def test_spin_bands_from_qe(tmp_path):
    run = qe_files.read_run(_xml(tmp_path / "bands", spin=True))
    assert run["energies"]["down"][1] == pytest.approx([0.5, 1.5])


@pytest.mark.parametrize("spin", [False, True])
def test_dos_from_qe(tmp_path, spin):
    folder = _xml(tmp_path / "dos", "nscf", spin)
    _pdos(folder, spin)
    dos = dos_analysis.read_dos(folder)
    # Sc1 and Sc2 are the same element
    key = "up" if spin else "all"
    assert dos.projected["Sc"]["d"][key] == pytest.approx(0.4)
    assert sum(dos.at_fermi.values()) == pytest.approx(1.5) if isinstance(dos.at_fermi, dict) \
        else dos.at_fermi == pytest.approx(1.5)


def test_damaged_qe_files_are_refused(tmp_path):
    folder = _xml(tmp_path / "x")
    text = (folder / qe_files.XML).read_text()
    (folder / qe_files.XML).write_text(text[:900])
    with pytest.raises(ValueError, match="damaged"):
        band_analysis.read_bands(folder)
    (folder / qe_files.XML).write_text(text.replace("<nelec>2.0</nelec>", ""))
    with pytest.raises(ValueError, match="incomplete"):
        band_analysis.read_bands(folder)


def test_workflow_uses_qe_results(tmp_path):
    summary = collect(_xml(tmp_path / "scf", "scf", True, "1.25"))
    assert summary.formula == "Sc" and summary.method == "PBE (Quantum ESPRESSO)"
    assert summary.values["Magnetic moment"] == pytest.approx(1.25) and summary.total is None
    agents = workflows.calculation_agents([summary])
    assert "quantum_espresso_agent" in agents and "electronic_agent" in agents
    assert "vasp_agent" not in agents


# Pages -------------------------------------------------------------------------------------


@pytest.mark.parametrize(("page", "key", "script"), [("vasp", "vasp", "run_vasp"),
                                                   ("quantum_espresso", "qe", "projwfc.x")])
def test_complete_setup_page(database, source, page, key, script):
    shutil.copytree(source, database.parent / "calculations" / "Sc2N")

    def show(name):
        from importlib import import_module

        import_module(f"ui.pages.{name}").render()

    app = AppTest.from_function(show, args=(page,), default_timeout=60).run()
    next(b for b in app.button if b.key == f"job_{key}_run").click()
    app.run()
    assert not app.exception and not app.error
    choice = next(s for s in app.selectbox if s.label == "Show")
    assert "run.sh" in choice.options
    choice.select("run.sh").run()
    assert any(script in code.value for code in app.code)
    next(t for t in app.text_input if t.label == "K-point grid").input("12 x").run()
    assert not app.exception and "three whole numbers" in app.error[0].value


def test_electronic_page_reads_qe(database):
    folder = _xml(database.parent / "calculations" / "qe_dos", "nscf")
    _pdos(folder)

    def show():
        from ui.pages import electronic

        electronic.render()

    app = AppTest.from_function(show, default_timeout=60).run()
    for key in ("bands_run", "dos_run"):
        next(b for b in app.button if b.key == key).click()
        app.run()
    assert not app.exception and not app.error
    assert any("dos.x" in c.value for c in app.caption)
