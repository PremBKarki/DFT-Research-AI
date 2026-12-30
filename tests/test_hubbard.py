"""Hubbard U. The numbers of NiO are those of the VASP wiki; programs are small stand-ins."""

import json

import pytest

from tests.test_dft_pages import _open, _press
from tests.test_job_setup import _run, _write, needs_bash
from tools import hubbard, job_setup
from tools.structure_analyzer import layer, read_structure
from tools.vasp_inputs import check_inputs

# NiO with two antiferromagnetic Ni atoms
NIO = """NiO
4.17
1.0 0.5 0.5
0.5 1.0 0.5
0.5 0.5 1.0
Ni O
2 2
direct
0 0 0
0.5 0.5 0.5
0.25 0.25 0.25
0.75 0.75 0.75
"""


def outcar(alpha=None, charge=2, d=8.438, tail=True, up=None, kind=3, first=1, end=True):
    ldau = "" if alpha is None else (
        f" LDA+U is selected, type is set to LDAUTYPE =  {kind}\n"
        "   angular momentum for each species LDAUL =     2   -1   -1\n"
        f"   U (eV)           for each species LDAUU =   {alpha if up is None else up:.3f}  0.0  0.0\n"
        f"   J (eV)           for each species LDAUJ =   {alpha:.3f}  0.0  0.0\n")
    atoms = first + 2
    table = "".join(f"{i:5d}        0.342   0.490   {value:.3f}   9.270\n"
                    for i, value in enumerate([d] + [8.438] * (first - 1) + [8.438, 0.0], 1))
    return (f"   NKPTS =      4\n   ions per type =   {first}   1   1\n   ICHARG = {charge:6d}    charge: x\n"
            f"   ENCUT  =  520.0 eV  38.22 Ry\n{ldau}--- Iteration      1(  9)  ---\n"
            + ("--- aborting loop because EDIFF is reached ---\n" if end else "")
            + "\n total charge\n\n# of ion       s       p       d       tot\n" + "-" * 40 + f"\n{table}"
            + "-" * 40 + f"\ntot  {atoms}.0 1.0 1.0 1.0\n\n magnetization (x)\n\n"
            "# of ion       s       p       d       tot\n    1        0.0   0.0   1.1   1.1\n"
            + (" General timing and accounting informations for this job:\n" if tail else ""))


def read(**options):
    return hubbard.read_run(outcar(**options).splitlines())


@pytest.fixture
def setup():
    return job_setup.Setup(read_structure("POSCAR", NIO), 520, (6, 6, 6), False, [2, -2, 0, 0],
                           potentials={"Ni": "Ni_pv", "O": "O"})


# U from the responses ---------------------------------------------------------------------


def test_u_of_the_vasp_wiki():
    result = hubbard.from_text("0 8.438\n0.1 8.488 8.452")
    assert result.u == pytest.approx(1 / 0.14 - 1 / 0.50)
    alphas = hubbard.ALPHAS
    fixed = [(a, round(8.438 + 0.492333 * a, 3)) for a in alphas]
    relaxed = [(a, round(8.438 + 0.131333 * a, 3)) for a in alphas]
    result = hubbard.fit(fixed, relaxed, 8.438, 10)
    assert result.u == pytest.approx(5.58, abs=0.05) and 0 < result.error < 0.1
    assert [f.level for f in result.findings] == ["good", "warning"]
    # pw.x raises the energy of the shell instead, so both responses are negative.
    other = hubbard.fit([(-a, n) for a, n in fixed], [(-a, n) for a, n in relaxed], 8.438)
    assert other.u == pytest.approx(result.u)


def test_unusable_responses():
    with pytest.raises(ValueError, match="hardly change"):
        hubbard.from_text("0 8.438\n0.1 8.488 8.438")
    with pytest.raises(ValueError, match="different signs"):
        hubbard.from_text("0 8.438\n0.1 8.488 8.420")
    with pytest.raises(ValueError, match="write alpha"):
        hubbard.from_text("0.1 8.488")
    with pytest.raises(ValueError, match="once"):
        hubbard.from_text("0 8.4\n0 8.4\n0.1 8.5 8.45")
    text = {f.text: f.level for f in hubbard.from_text("0 8.0\n0.1 8.02 8.05").findings}
    assert any("not positive" in t and level == "problem" for t, level in text.items())
    fixed = [(a, 8.50 + 0.5 * a) for a in hubbard.ALPHAS]
    relaxed = [(a, 8.438 + 0.13 * a) for a in hubbard.ALPHAS]
    assert any("LMAXMIX" in f.text for f in hubbard.fit(fixed, relaxed, 8.438).findings)
    bent = [(a, 8.438 + 0.13 * a + (0.02 if a > 0.18 else 0)) for a in hubbard.ALPHAS]
    assert any("straight line well" in f.text for f in hubbard.fit(fixed, bent).findings)
    full = [(a, 9.9 + 0.13 * a) for a in hubbard.ALPHAS]
    assert any("nearly full" in f.text
               for f in hubbard.fit([(a, 9.9 + 0.5 * a) for a in hubbard.ALPHAS], full, 9.9, 10).findings)


def test_outcar_decides_what_a_run_is():
    ground, fixed, relaxed = read(), read(alpha=0.1, charge=11, d=8.488), read(alpha=0.1, d=8.452)
    assert [run.kind for run in (ground, fixed, relaxed)] == ["ground", "fixed", "relaxed"]
    assert hubbard.from_runs([relaxed, ground, fixed]).u == pytest.approx(1 / 0.14 - 1 / 0.5)
    with pytest.raises(ValueError, match="0 were found"):
        hubbard.from_runs([fixed, relaxed])
    other = hubbard.read_run(outcar().replace("520.0", "400.0").splitlines())
    with pytest.raises(ValueError, match="must be the same"):
        hubbard.from_runs([other, fixed, relaxed])


@pytest.mark.parametrize(("options", "message"), [
    ({"tail": False}, "not finished"), ({"end": False}, "did not converge"),
    ({"alpha": 0.1, "kind": 2}, "needs LDAUTYPE = 3"), ({"alpha": 0.1, "up": 0.2}, "differ"),
    ({"alpha": 0.1, "first": 2}, "acts on 2 atoms"),
])
def test_wrong_runs_are_refused(options, message):
    with pytest.raises(ValueError, match=message):
        read(**options)


def test_repeated_incar_with_comments_is_read():
    text = "   LDAUU = 0.100 0 0 # potential, 1 atom\n" + outcar(alpha=0.1)
    assert hubbard.read_run(text.splitlines()).alpha == 0.1


# Files for VASP ---------------------------------------------------------------------------


def test_vasp_supercell_has_one_special_atom(setup):
    files = hubbard.vasp_package(setup, 1, (2, 2, 2), [-0.1, 0.1])
    lines = files["POSCAR"].splitlines()
    assert lines[5:7] == ["Ni Ni O", "1 15 16"]
    structure = read_structure("POSCAR", files["POSCAR"])
    assert structure.composition.reduced_formula == "NiO" and structure.is_valid()
    # The second Ni atom points down, so the first moment of the supercell is negative.
    moments = job_setup.expand(next(
        line for line in files["ground/INCAR"].splitlines() if line.startswith("MAGMOM")).split("=")[1])
    assert moments[0] == -2 and sum(moments) == 0 and moments[16:] == [0] * 16
    large = hubbard.isolate(setup, 1, (2, 2, 2))
    for site, moment in zip(large.structure, large.moments, strict=True):
        near = min(setup.structure, key=lambda s: s.distance_and_image_from_frac_coords(
            setup.structure.lattice.get_fractional_coords(site.coords))[0])
        assert setup.moments[setup.structure.index(near)] == moment
    assert files["ground/KPOINTS"].splitlines()[3] == "3 3 3"
    ground, fixed, relaxed = (files[f"{n}/INCAR"] for n in ("ground", "fixed_m0.100", "relaxed_m0.100"))
    assert "LDAU" not in ground and "LMAXMIX = 4" in ground and "LORBIT = 11" in ground
    assert "LWAVE = .TRUE." in ground and "LCHARG = .TRUE." in ground
    assert "LDAUTYPE = 3\nLDAUL = 2 -1 -1\nLDAUU = -0.1 0 0\nLDAUJ = -0.1 0 0" in fixed
    assert fixed == relaxed + "ICHARG = 11\n"
    assert "POTENTIALS=(Ni_pv Ni_pv O)" in files["run.sh"]


def test_single_atom_needs_no_second_species(setup):
    setup.structure.remove_sites([1])
    setup.moments = [2, 0, 0]
    files = hubbard.vasp_package(setup, 0, (1, 1, 1), [-0.1, 0.1])
    assert files["POSCAR"].splitlines()[5:7] == ["Ni O", "1 2"]
    assert "LDAUL = 2 -1\n" in files["fixed_p0.100/INCAR"]


def test_vasp_settings_that_cannot_work(setup):
    def package(alphas=(-0.1, 0.1), **other):
        setup.other = other
        return hubbard.vasp_package(setup, 0, (1, 1, 1), alphas)

    for other in ({"LHFCALC": ".TRUE."}, {"METAGGA": "SCAN"}, {"LSORBIT": ".TRUE."}, {"NELECT": "40"},
                  {"NUPDOWN": "2"}):
        with pytest.raises(ValueError):
            package(**other)
    for alphas in ((0.1,), (0, 0.1), (0.1, 3)):
        with pytest.raises(ValueError, match="potentials"):
            package(alphas)
    with pytest.raises(ValueError, match="1000"):
        hubbard.isolate(setup, 0, (9, 9, 9))


def test_distance_between_copies(setup):
    assert hubbard.suggest_supercell(setup.structure) == (2, 2, 2)
    assert hubbard.image_distance(setup.structure) == pytest.approx(4.17 * 0.5**0.5)
    slab = read_structure("POSCAR", "x\n1\n3 0 0\n0 3 0\n0 0 20\nNi\n1\ndirect\n0 0 0\n")
    assert layer(slab)[1] and hubbard.suggest_supercell(slab) == (3, 3, 1)


VASP = r'''
[ "$(grep -c TITEL POTCAR)" = 3 ] || exit 3
alpha=$(awk '/^LDAUU/ { print $3 }' INCAR)
slope=0.131333; charge=2
if grep -q "ICHARG = 11" INCAR; then [ -s CHGCAR ] || exit 4; slope=0.492333; charge=11; fi
[ -z "$alpha" ] || [ -s WAVECAR ] || exit 5
echo run >> "$LOG"
{
echo "   NKPTS =  4"; echo "   ions per type =   1  15  16"; echo "   ICHARG =   $charge   charge:"
echo "   ENCUT  =  520.0 eV"
if [ -n "$alpha" ]; then
    echo " type is set to LDAUTYPE =  3"; echo " species LDAUL = 2 -1 -1"
    echo " species LDAUU = $alpha 0.0 0.0"; echo " species LDAUJ = $alpha 0.0 0.0"
fi
echo "--- Iteration 1( 1) ---"; echo " aborting loop because EDIFF is reached"
echo " total charge"; echo; echo "# of ion  s  p  d  tot"; echo "-----"
awk -v a="${alpha:-0}" -v s="$slope" 'BEGIN { for (i = 1; i <= 32; i++)
    printf "%d 0.342 0.490 %.3f 9.270\n", i, i == 1 ? 8.438 + s * a : 8.438 }'
echo "-----"; echo " General timing and accounting informations"
} > OUTCAR
[ -n "$alpha" ] || { echo x > CHGCAR; echo x > WAVECAR; }
'''


@needs_bash
def test_vasp_script_and_page(database, tmp_path, setup):
    for name in ("Ni_pv", "O"):
        (tmp_path / "library" / name).mkdir(parents=True)
        (tmp_path / "library" / name / "POTCAR").write_text(f"   TITEL  = PAW_PBE {name} x\n", newline="\n")
    (tmp_path / "vasp.sh").write_text(VASP, newline="\n")
    log = tmp_path / "log"
    env = {"VASP": f"bash {(tmp_path / 'vasp.sh').as_posix()}", "LOG": log.as_posix(),
           "POTCAR_DIR": (tmp_path / "library").as_posix()}
    folder = _write(database.parent / "calculations" / "NiO_U",
                    hubbard.vasp_package(setup, 0, (2, 2, 2)))
    code, output = _run(folder, **env)
    assert code == 0, output
    assert log.read_text().count("run") == 17
    assert (folder / "ground/WAVECAR").is_file() and not (folder / "fixed_p0.100/WAVECAR").exists()
    assert _run(folder, **env)[0] == 0 and log.read_text().count("run") == 17

    app = _open("hubbard")
    assert not app.exception
    values = next(t.value for t in app.dataframe if "Quantity" in t.value).set_index("Quantity")["Value"]
    assert float(values["U (effective, for Dudarev)"]) == pytest.approx(5.58, abs=0.05)


# Quantum ESPRESSO ---------------------------------------------------------------------------


HP = """
  =-------------------------------------------------------------------=

                           Hubbard U parameters:

       site n.  type  label  spin  new_type  new_label  Hubbard U (eV)
         1        1    Ni1     1      1         Ni1        7.9401
         2        2    Ni2    -1      1         Ni1        7.9401

  =-------------------------------------------------------------------=

          chi0 matrix :
   -0.437590    0.001934
"""


def test_hp_results_of_old_and_new_versions():
    sites = hubbard.read_hp(HP, "HUBBARD {ortho-atomic}\n  U Ni1-3d 0.0001\n  U Ni2-3d 0.0001\n")
    assert [(s.label, s.shell, s.u, s.start) for s in sites] == [
        ("Ni1", None, 7.9401, 0.0001), ("Ni2", None, 7.9401, 0.0001)]
    assert any("first step" in f.text for f in hubbard.assess_hp(sites))
    new = HP.replace("new_label  Hub", "new_label  manifold  Hub").replace("Ni1        7", "Ni1       3d     7")
    sites = hubbard.read_hp(new, "U Ni1-3d 7.9\nU Ni2-3d 7.95\n")
    assert sites[0].shell == "3d" and hubbard.assess_hp(sites)[0].level == "good"
    different = hubbard.read_hp(HP.replace("Ni1        7.9401\n\n", "Ni1        6.9401\n\n"))
    assert any("different labels" in f.text for f in hubbard.assess_hp(different))
    for text in ("x", HP.replace("7.9401", "*******")):
        with pytest.raises(ValueError):
            hubbard.read_hp(text)
    assert [hubbard.element_of(n) for n in ("Ni1", "O", "V2", "Co")] == ["Ni", "O", "V", "Co"]


def test_qe_input_avoids_what_hp_refuses(setup):
    files = hubbard.qe_package(setup, ["Ni"], (2, 2, 2))
    first, second = files["01_smearing/pw.in"], files["02_fixed/pw.in"]
    assert "smearing = 'gauss'" in first and "degauss = 0.001" in first and "starting_magnetization(2)" in first
    assert "occupations = 'fixed'" in second and "smearing" not in second and "conv_thr = 1.0d-15" in second
    assert "startingpot = 'file'" in second and "starting_magnetization" not in second and "nspin = 2" in second
    assert "U Ni1-3d 0.0001" in second and "U Ni2-3d 0.0001" in second and "U O" not in second
    assert "nq3 = 2" in files["03_hp/hp.in"]
    setup.metal = True
    metal = hubbard.qe_package(setup, ["Ni"], (2, 2, 2), {"Ni": 7.94})
    assert "02_hp/hp.in" in metal and "smearing = 'cold'" in metal["01_scf/pw.in"]
    assert "U Ni1-3d 7.94" in metal["01_scf/pw.in"]
    slab = read_structure("POSCAR", "x\n1\n3 0 0\n0 3 0\n0 0 20\nNi\n1\ndirect\n0 0 0\n")
    text = hubbard.qe_package(job_setup.Setup(slab, 60, (6, 6, 1)), ["Ni"], (2, 2, 1))["01_scf/pw.in"]
    assert "assume_isolated" not in text and text.count("conv_thr") == 1
    with pytest.raises(ValueError, match="Choose"):
        hubbard.qe_package(setup, [], (2, 2, 2))


QE = r'''
program=$1; input=$3
echo "$program" >> "$LOG"
mkdir -p ../tmp/NiO.save; echo x > ../tmp/NiO.save/data-file-schema.xml
echo "     number of Kohn-Sham states=           20"
echo "     total magnetization       =    ${MOMENT:-0.00} Bohr mag/cell"
[ "$program" = pw.x ] || printf "%s" "$HP" > NiO.Hubbard_parameters.dat
echo "   JOB DONE."
'''


@needs_bash
def test_qe_script_and_page(database, tmp_path, setup):
    setup.potentials = {}
    files = hubbard.qe_package(setup, ["Ni"], (2, 2, 2))
    (tmp_path / "qe.sh").write_text(QE, newline="\n")
    log = tmp_path / "log"
    env = {"MPI": f"bash {(tmp_path / 'qe.sh').as_posix()}", "LOG": log.as_posix(), "HP": HP}
    pseudo = {"pseudo/Ni.UPF": "x", "pseudo/O.UPF": "x"}
    folder = _write(database.parent / "calculations" / "NiO_hp", files | pseudo)
    code, output = _run(folder, **env, MOMENT="-0.01")
    assert code == 0, output
    assert log.read_text().split() == ["pw.x", "pw.x", "hp.x"]
    text = (folder / "02_fixed/pw.run.in").read_text()
    assert "tot_magnetization = 0\n" in text and "nbnd = 20\n" in text and "ATOMIC_POSITIONS" in text
    code, output = _run(_write(tmp_path / "metal", files | pseudo), **env, MOMENT="1.40")
    assert code == 1 and "Choose Metal" in output

    app = _open("hubbard")
    app.radio(key="hubbard_read").set_value("Quantum ESPRESSO").run()
    app = _press(app, "Read U")
    assert not app.exception
    table = next(t.value for t in app.dataframe if "Label" in t.value)
    assert table["U (eV)"].tolist() == ["7.9401"] * 2 and table["U before (eV)"].tolist() == ["0.0001"] * 2


# Dudarev ------------------------------------------------------------------------------------


def test_dudarev_energy_and_shifts():
    assert hubbard.effective(8, 0.95) == pytest.approx(7.05)
    energy, shifts = hubbard.dudarev(4, [1, 0, 0.5])
    assert energy == pytest.approx(4 / 2 * 0.25) and shifts == [-2, 2, 0]
    # The shift is the derivative of the energy.
    step = 1e-6
    slope = (hubbard.dudarev(4, [0.3 + step])[0] - hubbard.dudarev(4, [0.3])[0]) / step
    assert slope == pytest.approx(hubbard.dudarev(4, [0.3])[1][0], abs=1e-4)
    for wrong in (lambda: hubbard.effective(1, 2), lambda: hubbard.dudarev(4, [1.5])):
        with pytest.raises(ValueError):
            wrong()


def test_input_blocks():
    incar, card = hubbard.input_blocks(["Ni", "O"], {"Ni": 5.58})
    assert "LDAUTYPE = 2\nLDAUL = 2 -1\nLDAUU = 5.58 0" in incar and "LMAXMIX = 4" in incar
    assert card == "HUBBARD {ortho-atomic}\nU Ni-3d 5.58\n"
    assert "LMAXMIX = 6" in hubbard.input_blocks(["Ce", "O"], {"Ce": 4})[0]
    found = check_inputs(incar + "ENCUT = 520\n", None, read_structure("POSCAR", NIO), [])
    assert not [f for f in found if "LDAU" in f.text or "LMAXMIX" in f.text]


def test_incar_with_wrong_u_tags():
    structure = read_structure("POSCAR", NIO)

    def texts(incar):
        return " ".join(f.text for f in check_inputs(incar, None, structure, []))

    wrong = texts("LDAU = .TRUE.\nLDAUL = 2 -1 -1\nLDAUU = 5 0\n")
    assert "LDAUL has 3 values, but POSCAR has 2 species" in wrong
    assert "LDAUJ is missing" in wrong and "LMAXMIX should be 4" in wrong
    assert "uses no U" in texts("LDAUU = 5 0\n")
    assert "not a run with U" in texts("LDAU = T\nLDAUTYPE = 3\nLDAUL = 2 -1 -1\nLDAUU = 1 0 0\nLDAUJ = 1 0 0\n")


# Page ---------------------------------------------------------------------------------------


@pytest.fixture
def source(database):
    folder = database.parent / "calculations" / "NiO"
    folder.mkdir(parents=True)
    (folder / "POSCAR").write_text(NIO)
    (folder / "INCAR").write_text("ENCUT = 520\nISMEAR = 0\nISPIN = 2\nMAGMOM = 2 -2 2*0\n")


def test_page_prepares_both_packages(source):
    app = _press(_open("hubbard"), "Read settings")
    assert not app.exception and not app.error
    assert any("32 atoms, 17 runs" in c.value for c in app.caption)
    next(t for t in app.text_input if t.label == "Supercell").set_value("1 1 1").run()
    assert any("larger supercell" in w.value for w in app.warning)
    next(t for t in app.text_input if t.label == "Supercell").set_value("1 1").run()
    assert any("three whole numbers" in e.value for e in app.error)
    app.radio(key="hubbard_program").set_value("Quantum ESPRESSO").run()
    assert not app.exception and not app.error
    assert "03_hp/hp.in" in next(s for s in app.selectbox if s.label == "Show").options


def test_page_with_typed_values_and_agent(claude):
    app = _open("hubbard")
    app.radio(key="hubbard_source").set_value("Typed values").run()
    app.text_area(key="hubbard_text").set_value("0 8.438\n0.1 8.488 8.452").run()
    assert not app.exception
    app = _press(app, "Ask")
    content = claude.requests[0]["body"]["messages"][0]["content"]
    facts = json.loads(content.split("<facts>\n")[1].split("\n</facts>")[0])
    assert facts["U_effective_eV"] == pytest.approx(5.143, abs=1e-3)


def test_dudarev_tab():
    app = _open("hubbard")
    app.text_input(key="dudarev_elements").set_value("Ni O").run()
    assert any("above zero" in i.value for i in app.info)
    app.number_input(key="dudarev_u_Ni").set_value(6.0).run()
    app.number_input(key="dudarev_j_Ni").set_value(1.0).run()
    assert not app.exception
    assert any("LDAUU = 5 0" in c.value for c in app.code) and any("U Ni-3d 5" in c.value for c in app.code)
    app.text_input(key="dudarev_occupations").set_value("1 0.5 0").run()
    table = next(t.value for t in app.dataframe if "Orbital" in t.value)
    assert table["Shift (eV)"].tolist() == ["-2.500", "+0.000", "+2.500"]
    app.text_input(key="dudarev_elements").set_value("Xx").run()
    assert any("not an element" in i.value for i in app.info)
