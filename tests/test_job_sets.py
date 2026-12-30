"""Packages with many runs, for different kinds of compounds. Programs are small stand-ins, never VASP."""

import os
import re
import subprocess
import zipfile
from io import BytesIO

import pytest
from pymatgen.core import Lattice, Structure
from streamlit.testing.v1 import AppTest

from tests.test_job_setup import BASH, needs_bash
from tools import job_sets, job_setup
from tools.structure_analyzer import kpoint_grid, to_poscar
from tools.vasp_inputs import check_inputs


def crystal(group, lattice, species, places, primitive=False):
    structure = Structure.from_spacegroup(group, lattice, species, places)
    return structure.get_primitive_structure() if primitive else structure


NIO = crystal("Fm-3m", Lattice.cubic(4.17), ["Ni", "O"], [[0, 0, 0], [0.5] * 3], True)
CR = crystal("Im-3m", Lattice.cubic(2.88), ["Cr"], [[0, 0, 0]])
LAMNO3 = crystal("Pm-3m", Lattice.cubic(3.9), ["La", "Mn", "O"], [[0, 0, 0], [0.5] * 3, [0.5, 0.5, 0]])
SPINEL = crystal("Fd-3m:2", Lattice.cubic(8.39), ["Fe", "Fe", "O"], [[0.125] * 3, [0.5] * 3, [0.255] * 3], True)
SI = crystal("Fd-3m", Lattice.cubic(5.43), ["Si"], [[0, 0, 0]], True)
LAYER = Structure(Lattice.hexagonal(3.2, 20), ["N", "Sc", "Sc"],
                  [[0, 0, 0.5], [1 / 3, 2 / 3, 0.56], [2 / 3, 1 / 3, 0.44]])


def setup(structure, **more):
    return job_setup.Setup(structure, 500, kpoint_grid(structure, 0.3), **more)


def orders(structure, repeats, most=40):
    sizes = job_sets.start_moments(list(dict.fromkeys(s.specie.symbol for s in structure)))
    cell = job_sets.supercell(setup(structure), repeats)
    return cell, *job_sets.find_orders(cell.structure, sizes, most)


def signs(cell, order):
    return [1 if m > 0 else -1 if m < 0 else 0 for m, s in zip(order.moments, cell.structure, strict=True)
            if s.specie.symbol not in ("O", "N", "La")]


def test_orders_of_nickel_oxide_contain_the_measured_one():
    cell, found, left_out = orders(NIO, (2, 2, 2))
    assert [o.name for o in found[:2]] == ["NM", "FM"] and left_out == 0
    # Type II: planes along [111] alternate, half of the 12 neighbours are opposite and the 6 next ones all are.
    nickel = [i for i, s in enumerate(cell.structure) if s.specie.symbol == "Ni"]
    def second(order):
        pairs = [order.moments[i] * order.moments[n.index] for i in nickel
                 for n in cell.structure.get_neighbors(cell.structure[i], 4.3)
                 if n.specie.symbol == "Ni" and n.nn_distance > 4.0]
        return len(pairs) == 48 and max(pairs) < 0
    assert {o.opposite for o in found if any(o.moments) and second(o)} == {0.5}
    # Type I: planes along [001] alternate, 8 of 12 neighbours are opposite.
    assert any(o.opposite == pytest.approx(2 / 3) for o in found)


def test_orders_of_metal_layer_and_perovskite():
    cell, found, _ = orders(CR, (1, 1, 1))
    assert [(o.name, o.opposite) for o in found] == [("NM", None), ("FM", 0), ("AFM1", 1)]
    cell, found, _ = orders(LAYER, (2, 1, 1))
    assert [signs(cell, o) for o in found[1:]] == [[1] * 4, [1, 1, -1, -1], [1, -1, -1, 1], [1, -1, 1, -1]]
    # G, A and C type; La is not magnetic beside Mn.
    cell, found, _ = orders(LAMNO3, (2, 2, 2))
    assert job_sets.start_moments(["La", "Mn", "O"]) == {"La": 0, "Mn": 5, "O": 0}
    assert {round(o.opposite, 3) for o in found[2:]} >= {1, 0.333, 0.667}


def test_two_groups_of_iron_give_the_ferrimagnet():
    cell, found, left_out = orders(SPINEL, (1, 1, 1), 6)
    assert len(found) == 6 and left_out > 0
    ferri = next(o for o in found if o.name == "FiM1")
    assert sorted(signs(cell, ferri)) in ([-1, -1, 1, 1, 1, 1], [-1, -1, -1, -1, 1, 1])


def test_orders_are_different_by_symmetry():
    from pymatgen.analysis.structure_matcher import StructureMatcher
    for structure, repeats in ((NIO, (2, 1, 1)), (NIO, (2, 2, 1)), (LAYER, (2, 2, 1))):
        cell, found, _ = orders(structure, repeats)
        marked = []
        for order in found[1:]:
            # Other elements stand for the two directions. Turning all moments round is the same order.
            names = ["H" if m > 0 else "He" if m < 0 else s.specie.symbol
                     for m, s in zip(order.moments, cell.structure, strict=True)]
            swapped = [{"H": "He", "He": "H"}.get(n, n) for n in names]
            marked.append([Structure(cell.structure.lattice, n, cell.structure.frac_coords)
                           for n in (names, swapped)])
        match = StructureMatcher(primitive_cell=False, scale=False, ltol=0.01, stol=0.02, angle_tol=0.5)
        for n, (one, _) in enumerate(marked):
            assert not any(match.fit(one, other) for pair in marked[:n] for other in pair)


def test_cell_keeps_moments_charge_and_k_points_right():
    mixed = Structure(Lattice.cubic(4), ["O", "Mn", "O", "Mn"], [[0, 0, 0], [0.5] * 3, [0.5, 0, 0], [0, 0.5, 0.5]])
    grouped = job_sets.group(setup(mixed, moments=[0.1, 5, 0.2, -5]))
    assert [s.specie.symbol for s in grouped.structure] == ["O", "O", "Mn", "Mn"]
    assert grouped.moments == [0.1, 0.2, 5, -5]
    cell = job_sets.supercell(replace_other(setup(LAYER), {"NELECT": "27.5", "NUPDOWN": "2"}), (2, 1, 1))
    assert cell.other == {"NELECT": "55"}
    assert cell.grid == (-(-setup(LAYER).grid[0] // 2), setup(LAYER).grid[1], 1)
    assert job_sets.suggest_repeats(LAYER, ["Sc"]) == (2, 2, 1)
    assert job_sets.suggest_repeats(SPINEL, ["Fe"]) == (1, 1, 1)


def replace_other(found, tags):
    found.other = tags
    return found


def test_problems_are_explained():
    with pytest.raises(ValueError, match="starting moment"):
        orders(SI, (1, 1, 1))
    with pytest.raises(ValueError, match="at most 12"):
        orders(SPINEL, (2, 2, 1))
    cell, found, _ = orders(NIO, (1, 1, 1))
    with pytest.raises(ValueError, match="more repeats"):
        job_sets.orders_package(cell, found)
    cell, found, _ = orders(NIO, (2, 1, 1))
    with pytest.raises(ValueError, match="spin-orbit"):
        job_sets.orders_package(replace_other(cell, {"LSORBIT": ".TRUE."}), found)
    with pytest.raises(ValueError, match="at least two"):
        package([NIO])


def package(structures, **more):
    values = {"cutoff": 500, "spacing": 0.3, "metal": False, "spin": True, "hubbard": {"Ni": 5.0},
              "potentials": {"Ni": "Ni_pv"}, "other": {}} | more
    return job_sets.compounds_package([setup(s) for s in structures], **values)


def test_compounds_get_the_same_settings():
    files = package([NIO, SI, LAYER, LAYER, CR])
    names = list(dict.fromkeys(path.split("/")[0] for path in files if "/" in path))
    assert names == ["NiO", "Si", "Sc2N", "Sc2N_2", "Cr"]
    for step in ("relax", "static"):
        texts = {re.sub(r"(SYSTEM|MAGMOM|ISPIN|LMAXMIX|ISIF|LDAU\w*) = .*\n|# DFT.*\n", "", text)
                 for path, text in files.items() if path.endswith(f"_{step}/INCAR")}
        assert len(texts) == 1
    assert "ISIF = 3" in files["NiO/01_relax/INCAR"] and "LDAUU = 5 0" in files["NiO/01_relax/INCAR"]
    assert "ISIF = 2" in files["Sc2N/02_relax/INCAR"] and "Sc2N/01_lattice/INCAR" in files
    assert "MAGMOM = 2 0" in files["NiO/02_static/INCAR"] and "LDAU" not in files["Si/02_static/INCAR"]
    assert "POTENTIALS=(Ni_pv O)" in files["NiO/run.sh"]
    for path, text in files.items():
        if path.endswith("/INCAR"):
            structure = dict(zip(names, [NIO, SI, LAYER, LAYER, CR], strict=True))[path.split("/")[0]]
            bad = [f for f in check_inputs(text, files[path.replace("INCAR", "KPOINTS")], structure, [])
                   if f.level == "problem"]
            assert not bad, (path, bad)


def test_tags_that_differ_are_named():
    runs = [replace_other(setup(NIO), {"IVDW": "11", "GGA": "PS", "NELECT": "20"}),
            replace_other(setup(SI), {"IVDW": "11"})]
    assert job_sets.same_settings(runs) == ({"IVDW": "11"}, ["GGA"])


# Writes what the scripts read. The energy has its minimum at BEST times the first lattice vector.
VASP = r'''#!/bin/bash
awk -v best="$BEST" 'NR == 1 { while ((getline line < "INCAR") > 0) { if (line ~ /^MAGMOM/) split(line, tag, " ") } }
    { print > "CONTCAR" }
    NR == 3 { a = sqrt($1^2 + $2^2 + $3^2) }
    NR == 6 && !/^ *[A-Z]/ { exit 1 }
    NR == 7 { for (i = 1; i <= NF; i++) n += $i }
    END {
        for (i = 1; i <= n; i++) if (tag[i+2] != "") { m[i] = 0.5 * tag[i+2]; spin = 1; if (tag[i+2] < 0) down++ }
        if (KILL && down) m[1] = -m[1]
        e = -10 * n + (best ? (a / best - 1)^2 : 0) - 0.01 * down
        print " Iteration      1(   1)\n aborting loop because EDIFF is reached\n reached required accuracy"
        printf "  energy  without entropy=  %.8f  energy(sigma->0) =  %.8f\n  in kB  -1.0 -1.0 0 0 0 0\n", e, e
        print "  external pressure =       -0.25 kB  Pullay stress =        0.00 kB"
        if (spin) {
            print " number of electron   10.0 magnetization   1.5\n magnetization (x)\n\n# of ion  s  p  d  tot\n---"
            for (i = 1; i <= n; i++) printf "%5d 0.0 0.0 %.3f %.3f\n", i, m[i], m[i]
            print "---\ntot 0 0 0 0"
        }
        print " General timing and accounting"
    }' KILL="$KILL" POSCAR > OUTCAR
'''.replace("' KILL=\"$KILL\" POSCAR", "' POSCAR").replace('-v best="$BEST"', '-v best="$BEST" -v KILL="$KILL"')


def run(folder, files, tmp_path, **more):
    zipfile.ZipFile(BytesIO(job_setup.to_zip(folder, files))).extractall(tmp_path)
    (tmp_path / "vasp.sh").write_text(VASP, newline="\n")
    labels = {name for path, text in files.items() if path.endswith("/run.sh")
              for name in re.search(r"POTENTIALS=\((.*?)\)", text)[1].split()}
    for name in labels:
        (tmp_path / "lib" / name).mkdir(parents=True, exist_ok=True)
        (tmp_path / "lib" / name / "POTCAR").write_text(f"   TITEL  = PAW_PBE {name} x\n", newline="\n")
    env = os.environ | {"VASP": f"bash {(tmp_path / 'vasp.sh').as_posix()}",
                        "POTCAR_DIR": (tmp_path / "lib").as_posix()} | more
    env["PATH"] = os.path.dirname(BASH) + os.pathsep + env["PATH"]
    done = subprocess.run([BASH, "run.sh"], cwd=tmp_path / folder, env=env, capture_output=True, text=True,
                          timeout=120)
    return done.returncode, done.stdout + done.stderr


@needs_bash
def test_compounds_run_to_the_table(tmp_path):
    code, text = run("set", package([NIO, LAYER]), tmp_path, BEST="3.2312")
    assert code == 0, text
    rows = {line.split()[0]: line.split() for line in (tmp_path / "set/summary.txt").read_text().splitlines()[1:]}
    assert rows["Sc2N"][1:4] == ["3.2312", "3.2312", "20.0000"]
    assert [float(v) for v in rows["NiO"][1:5]] == pytest.approx(
        [*NIO.lattice.abc, NIO.volume], abs=1e-3)
    # The energy is for one atom.
    assert float(rows["Sc2N"][5]) == pytest.approx(-10, abs=0.01) and rows["NiO"][6:] == ["1.5", "-0.25"]


@needs_bash
@pytest.mark.parametrize("structure, repeats", [(NIO, (2, 1, 1)), (LAYER, (2, 1, 1))])
def test_orders_run_to_the_table(tmp_path, structure, repeats):
    cell, found, _ = orders(structure, repeats)
    files = job_sets.orders_package(cell, found)
    assert "ISPIN = 1" in files["NM/01_relax/INCAR"] and "ISIF = 2" in files["FM/01_relax/INCAR"]
    if structure is NIO:
        assert "ISIF = 3" in job_sets.orders_package(cell, found, True)["FM/01_relax/INCAR"]
    code, text = run("set", files, tmp_path)
    assert code == 0, text
    rows = {line.split()[0]: line.split() for line in (tmp_path / "set/summary.txt").read_text().splitlines()[1:]}
    assert rows["NM"][3] == "NM" and rows["FM"][3] == rows["AFM1"][3] == "kept"
    # 0.01 eV for each moment that points down, divided by the two formula units
    down = sum(m < 0 for m in found[2].moments)
    assert float(rows["AFM1"][2]) == 0 and float(rows["FM"][2]) == pytest.approx(5 * down)
    assert [float(m) for m in rows["AFM1"][4:]] == [m / 2 for m in found[2].moments if m]


@needs_bash
def test_an_order_that_changed_is_marked(tmp_path):
    cell, found, _ = orders(LAYER, (2, 1, 1), 3)
    # The stand-in turns round the moment of the first atom, which is N, so Sc must stand first.
    cell.structure, moments = cell.structure[::-1], [o.moments[::-1] for o in found]
    cell.structure = Structure.from_sites(cell.structure)
    for order, values in zip(found, moments, strict=True):
        order.moments = values
    code, text = run("set", job_sets.orders_package(cell, found), tmp_path, KILL="1")
    assert code == 0, text
    assert re.search(r"AFM1 .* CHANGED", text) and re.search(r"FM .* kept", text)


def test_pages(tmp_path, monkeypatch):
    from core.config import get_settings

    for name, structure in (("NiO", NIO), ("layer", LAYER), ("Si", SI)):
        folder = get_settings().database_path.parent / "calculations" / name
        folder.mkdir(parents=True)
        (folder / "POSCAR").write_text(to_poscar(structure))
    app = AppTest.from_string("from ui import job_sets\njob_sets.compounds()", default_timeout=60).run()
    assert not app.exception and "at least two" in app.info[0].value
    box = app.multiselect(key="sets_folders")
    box.set_value(box.options and [o for o in _paths()]).run()
    assert not app.exception and not app.error
    assert list(app.dataframe[0].value["Folder"]) == ["Sc2N", "NiO", "Si"]
    app = AppTest.from_string("from ui import job_sets\njob_sets.orders()", default_timeout=60).run()
    for number, words in enumerate(("AFM1", "AFM1", "starting moment")):
        app.selectbox(key="orders_folder").select_index(number).run()
        app.button(key="orders_run").click().run()
        assert not app.exception
        if words == "AFM1":
            assert not app.error and words in list(app.dataframe[0].value["Order"])
        else:
            assert words in app.error[0].value


def _paths():
    from core.config import get_settings
    from tools.vasp_reader import find_folders

    return find_folders(get_settings().database_path.parent / "calculations", ("POSCAR",))
