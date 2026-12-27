"""Readers and templates for ABINIT, GPAW, CP2K and WIEN2k.

The short texts follow the layout of real outputs. The readers were also compared with public
outputs of ABINIT 7 to 10, CP2K 2.6 to 2023.1 and WIEN2k 12 to 21, which are not copied here.
"""

import ast
import json

import pytest
from streamlit.testing.v1 import AppTest

from tools import abinit_reader, cp2k_reader, gpaw_reader, wien2k_reader
from tools.code_run import BOHR, HARTREE, RYDBERG, assess
from tools.structure_analyzer import read_structure

LAYER = """Sc2N layer
1.0
3.2 0.0 0.0
-1.6 2.7712812921 0.0
0.0 0.0 20.0
Sc N
2 1
Direct
0.333333 0.666667 0.44
0.666667 0.333333 0.56
0.0 0.0 0.5
"""

ABINIT = """
.Version 10.2.7 of ABINIT, released Dec 2025.
 DATASET    1 : space group Fd -3 m (#227)
     natom =       2  nloc_mem =       1
 DATASET    2 : space group Fd -3 m (#227)
     natom =       4  nloc_mem =       1
== DATASET  1 ==================================================================
 ETOT  1  -8.8000000000    -8.825E+00 1.477E-04 2.108E+00
  nstep=    1 was not enough SCF cycles to converge;
== DATASET  2 ==================================================================
 ETOT  1  -16.900000000    -8.825E+00 1.477E-04 2.108E+00
 ETOT  2  -17.000000000    -1.0E-01 1.477E-04 2.108E+00
 At SCF step    2, etot is converged :
 ETOT  1  -17.500000000    -8.825E+00 1.477E-04 2.108E+00
 At SCF step    1       vres2   =  2.43E-11 < tolvrs=  1.00E-10 =>converged.
 At Broyd/MD step   2, gradients are converged :
 frms,max,avg= 4.7E-04 6.0E-04   0.000E+00  0.000E+00  0.000E+00 h/b
 frms,max,avg= 2.4E-02 3.1E-02   0.000E+00  0.000E+00  0.000E+00 e/A
 Fermi (or HOMO) energy (hartree) =   0.20000   Average Vxc (hartree)=  -0.35324
 Magnetization (spin up - spin down) [el/Bohr^3]
,     Maximum=    3.2795E-01  at reduced coord.    0.0000    0.8333    0.8333
,  Integrated=    1.9674E+00
 Relative magnetization (=zeta, between -1 and 1)
,     Maximum=    5.7306E-01  at reduced coord.    0.0000    0.8889    0.8889
-Cartesian components of stress tensor (GPa)         [Pressure= -3.5000E+00 GPa]
== END DATASET(S) ==============================================================
           etotal1    -8.8000000000E+00
 Calculation completed.
"""

CP2K = """
 CP2K| version string:                                       CP2K version 2023.1
 GLOBAL| Run type                                                        GEO_OPT
                             - Atoms:                                          8
  *** SCF run NOT converged ***
 ENERGY| Total FORCE_EVAL ( QS ) energy [a.u.]:              -31.200000000000000
  *** SCF run converged in    10 steps ***
 # Total charge and spin        5.000000     3.000000     0.000000     2.000000
  Fermi energy:                                                 0.20000000000000
 ENERGY| Total FORCE_EVAL ( QS ) energy [a.u.]:              -31.300000000000000
  Max. gradient              =         0.0010000000
 ***                    GEOMETRY OPTIMIZATION COMPLETED                      ***
  **** **** ******  **  PROGRAM ENDED AT                 2026-02-08 22:11:17.875
"""
ABORT = """
 CP2K| version string:                                       CP2K version 2022.1
 *******************************************************************************
 *   ___                                                                       *
 *  /   \\                                                                      *
 * [ABORT] The specified OLD file <BASIS_MOLOPT> cannot be opened. It does not *
 *  \\___/                       exist.                                         *
 *    |                                                                        *
 *  O/|                                                                        *
 * /| |                                                                        *
 * / \\                                                         cp_files.F:492 *
 *******************************************************************************
"""

GPAW = """
  ___ ___ ___ _ _ _
 |   |   |_  | | | |
 | | | | | . | | | |
 |__ |  _|___|_____|  {version}
 |___|_|

Positions:
   0 Sc     0.000000    0.000000    0.000000    ( 0.0000,  0.0000,  0.0000)
   1 N      0.000000    0.000000    2.000000    ( 0.0000,  0.0000,  0.0000)

{loop}
Energy contributions relative to reference atoms: (reference = -26313.685229)

Free energy:    -10.229926
Extrapolated:   -10.038965

{moment}

Fermi level: 5.123

{gap}

Forces in eV/Ang:
  0 Sc    0.00000    0.03000   -0.04000
  1 N     0.00000   -0.01000    0.01000
"""
OLD = GPAW.format(version="21.1.0", loop="iter:   1 12:00:00\nConverged after 1 iterations.",
                  moment="Total magnetic moment: 1.500000", gap="No gap")
NEW = GPAW.format(version="26.1.0", loop="|iter:   1| 12:00:00 |  -10.038c|\nSCF steps: 1",
                  moment="Total magnetic moment: (0.000000, 0.000000, 1.500000)",
                  gap="Gap: 1.800 eV\nDirect gap: 2.100 eV")


def wien2k(energies, option="-ec 0.0001", extra="", charge="0.0001000", electrons="63.99999"):
    parts = [f":LABEL3: using WIEN2k_23.2 (Release 9/3/2023) in /home/x\n"
             f":LABEL4: using the command: runsp_lapw {option}\n"]
    for i, energy in enumerate(energies, start=1):
        parts.append(f""":ITE{i:03}: {i:2}. ITERATION
:NATO :    2 INDEPENDENT AND    6 TOTAL ATOMS IN UNITCELL
:RKM  : MATRIX SIZE   533LOs:  46  RKM= 6.98  WEIGHT= 8.00  PGR:
:FER  : F E R M I - ENERGY(TETRAH.M.)=   0.5000000000
:NEC01: NUCLEAR AND ELECTRONIC CHARGE     64.00000    {electrons}
:DIS  :  CHARGE DISTANCE       ( 0.0731691 for atom    1 spin 2)      {charge}
:MMTOT:  SPIN MAGNETIC MOMENT IN CELL     =    4.01851
:ENE  : ********** TOTAL ENERGY IN Ry =        {energy:.8f}
{extra}""")
    return "\n".join(parts)


def test_abinit_data_sets_are_kept_apart():
    run = abinit_reader.read_output(ABINIT)
    assert (run.version, run.finished, run.atoms) == ("10.2.7", True, 4)
    assert run.energies == pytest.approx([-17.0 * HARTREE, -17.5 * HARTREE])
    assert run.scf_converged and run.relaxed
    assert run.fermi == pytest.approx(0.2 * HARTREE)
    assert (run.pressure, run.max_force, run.magnetization) == (-3.5, 0.031, 1.9674)
    assert [step["SCF converged"] for step in run.steps] == [False, True]
    texts = [f.text for f in assess(run)]
    assert any("Not converged in data set 1" in text for text in texts)


def test_abinit_missing_values_stay_missing():
    run = abinit_reader.read_output(ABINIT.split("== DATASET  2")[0])
    assert run.finished is False and run.scf_converged is False
    assert run.fermi is run.pressure is run.magnetization is run.relaxed is None


def test_cp2k_units_and_last_values():
    run = cp2k_reader.read_output(CP2K)
    assert (run.version, run.finished, run.atoms, run.relaxed) == ("2023.1", True, 8, True)
    assert run.energies[-1] == pytest.approx(-31.3 * HARTREE)
    assert run.scf_converged and run.magnetization == 2
    assert run.fermi == pytest.approx(0.2 * HARTREE)
    assert run.max_force == pytest.approx(0.001 * HARTREE / BOHR)
    assert any("1 earlier scf loops" in f.text for f in assess(run))


def test_cp2k_abort_unfinished_and_repeated_runs():
    run = cp2k_reader.read_output(ABORT)
    assert run.error.startswith("The specified OLD file <BASIS_MOLOPT> cannot be opened. It does")
    assert "exist." in run.error and "|" not in run.error
    assert not run.energies and run.finished is False
    both = cp2k_reader.read_output(ABORT + CP2K)
    assert both.error is None and both.finished
    assert any("contains 2 runs" in f.text for f in assess(both))
    stopped = cp2k_reader.read_output(CP2K.replace("GEOMETRY OPTIMIZATION COMPLETED", ""))
    assert stopped.relaxed is False


def test_cp2k_outer_loop_decides_and_infinite_stress_is_reported():
    text = CP2K.replace("SCF run converged in    10", "SCF run NOT converged\n *** outer SCF loop "
                        "converged in 2") + " STRESS| 1/3 Trace                  Infinity\n"
    run = cp2k_reader.read_output(text)
    assert run.scf_converged
    assert any(f.level == "problem" and "infinite" in f.text for f in assess(run))


@pytest.mark.parametrize(("text", "gap", "metal"), [(OLD, None, True), (NEW, 1.8, False)])
def test_gpaw_old_and_new_layout(text, gap, metal):
    run = gpaw_reader.read_output(text)
    assert run.energies == [-10.038965]
    assert (run.atoms, run.fermi, run.magnetization) == (2, 5.123, 1.5)
    assert (run.gap, run.metal) == (gap, metal)
    assert run.max_force == pytest.approx(0.05)
    assert run.scf_converged and run.finished is None


def test_gpaw_open_and_failed_loops():
    run = gpaw_reader.read_output(NEW + "|iter:   1| 12:10:00 |\n")
    assert run.finished is False and run.scf_converged is None
    failed = gpaw_reader.read_output(OLD + "iter: 333 12:10:00\nDid not converge!\n")
    assert failed.scf_converged is False


def test_wien2k_convergence_is_checked_against_the_command():
    energies = [-4799.0, -4799.72812, -4799.72811, -4799.72819]
    run = wien2k_reader.read_output(wien2k(energies))
    assert (run.version, run.atoms, run.magnetization) == ("23.2", 6, 4.01851)
    assert run.energies == pytest.approx([-4799.72819 * RYDBERG])
    assert run.scf_converged and run.gap is None
    assert wien2k_reader.read_output(wien2k(energies, "-ec 0.00001")).scf_converged is False
    assert wien2k_reader.read_output(wien2k(energies[:2])).scf_converged is None


def test_wien2k_problems():
    gap = ":GAP (global)   :  0.118076 Ry =     1.607 eV (accurate value if proper k-mesh)\n"
    run = wien2k_reader.read_output(wien2k([-1.0] * 3, extra=gap, charge="0.1179747",
                                           electrons="63.90000"))
    assert (run.gap, run.metal) == (1.607, False)
    texts = " ".join(f.text for f in assess(run))
    assert "electronic charge is 63.9" in texts and "charge still changes" in texts
    assert run.scf_converged is None  # the energy alone does not show convergence
    metal = ":GAP  : -99999.   Ry = -9999.    eV  ( metallic )\n:WARN :      WARNING: RKmax reduced\n"
    run = wien2k_reader.read_output(wien2k([-1.0, -1.0, 0.0], extra=metal))
    assert run.metal and run.gap is None
    assert run.energies == [] and run.finished is False  # zero means "no energy"
    assert any(f.text == "WIEN2k: RKmax reduced" for f in assess(run))


@pytest.mark.parametrize("reader", [abinit_reader, cp2k_reader, gpaw_reader, wien2k_reader])
def test_other_files_are_refused(reader):
    others = [ABINIT, CP2K, OLD, wien2k([-1.0])]
    accepted = 0
    for text in [*others, "", "hello"]:
        try:
            reader.read_output(text)
            accepted += 1
        except ValueError:
            pass
    assert accepted == 1


def test_templates_keep_the_vacuum_and_the_structure():
    structure = read_structure("POSCAR", LAYER)
    settings = {"cutoff": 40.0, "spacing": 0.2, "spin": True, "metal": True}
    abi = abinit_reader.make_input(structure, "Relax atoms and cell", **settings)
    for line in ("optcell 9 ", "natom 3", "znucl 21 7", "typat 1 1 2", "ngkpt 12 12 1", "nsppol 2"):
        assert line in abi
    cp2k = cp2k_reader.make_input(structure, "Relax atoms and cell", **settings)
    assert "MONKHORST-PACK 13 13 1" in cp2k and "CONSTRAINT Z" in cp2k and "UKS TRUE" in cp2k
    opened = [line.split()[0][1:] for line in cp2k.splitlines() if line.strip().startswith("&")
              and not line.strip().startswith("&END")]
    closed = [line.split()[1] for line in cp2k.splitlines() if line.strip().startswith("&END")]
    assert sorted(opened) == sorted(closed)
    script = gpaw_reader.make_input(structure, "Relax atoms and cell", **settings)
    ast.parse(script)
    assert "mask=[1, 1, 0, 0, 0, 1]" in script and "(12, 12, 1)" in script
    steps = wien2k_reader.make_input(structure, "Relax atoms", **settings)
    assert "runsp_lapw -p -min" in steps and "-numk 144" in steps
    assert "optcell" not in abinit_reader.make_input(structure, "Single point", **settings)


def _page():
    def page():
        from ui.pages import software

        software.render()

    return AppTest.from_function(page, default_timeout=60).run()


def test_page_checks_an_output_and_asks_the_right_agent(claude):
    app = _page()
    app.selectbox(key="check_code").select("CP2K").run()
    app.file_uploader(key="output_CP2K").upload("run.out", CP2K.encode()).run()
    assert not app.exception
    table = next(d.value for d in app.dataframe if "Quantity" in d.value).set_index("Quantity")
    assert table["Value"]["Total energy"] == f"{-31.3 * HARTREE:.6f}"
    assert table["Value"]["Pressure"] == "Not available"
    asks = [b for b in app.button if b.label == "Ask"]
    asks[1].click()
    app.run()
    body = claude.requests[0]["body"]
    assert "CP2K (Quickstep)" in body["system"]
    assert json.loads(body["messages"][0]["content"].split("<facts>\n")[1].split("\n</facts>")[0])[
        "run"]["atoms"] == 8


def test_page_refuses_a_wrong_file_and_prepares_templates():
    app = _page()
    app.file_uploader(key="output_ABINIT").upload("run.out", CP2K.encode()).run()
    assert "not a main output file of ABINIT" in app.error[0].value
    app.file_uploader(key="software_structure").upload("POSCAR", LAYER.encode()).run()
    for name, text in (("ABINIT", "pp_dirpath"), ("GPAW", "from gpaw import"),
                       ("CP2K", "&GLOBAL"), ("WIEN2k", "init_lapw")):
        app.selectbox(key="prepare_code").select(name).run()
        assert not app.exception
        assert text in app.code[0].value
