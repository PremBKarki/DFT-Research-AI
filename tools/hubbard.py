"""Hubbard U from linear response, and DFT + U in the form of Dudarev.

VASP: a small potential alpha acts on the d (or f) shell of one atom of a supercell. The change of its
electrons gives U (Cococcioni and de Gironcoli, PRB 71, 035105, 2005), as in the VASP wiki page
"Calculate U for LSDA+U". Quantum ESPRESSO: hp.x does the same with perturbation theory.
"""

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, replace

import numpy as np

from tools import job_setup
from tools.findings import Finding, good, problem, warning
from tools.job_setup import Setup, shell
from tools.structure_analyzer import layer

ALPHAS = (-0.2, -0.15, -0.1, -0.05, 0.05, 0.1, 0.15, 0.2)  # eV, the values of the VASP wiki
START_U = 1e-4  # eV; hp.x needs the HUBBARD card, so its examples start from almost zero
IMAGE = 9.0  # angstrom; the NiO example of the VASP wiki has 9.9 between copies of the atom
ROUNDING = 0.001 / math.sqrt(12)  # OUTCAR prints the electrons with three decimals
SAME_U = 0.1  # eV; smaller changes of U count as converged
# Fitted to reaction energies by the Materials Project, only for oxides and fluorides (MPRelaxSet)
MATERIALS_PROJECT = {"Co": 3.32, "Cr": 3.7, "Fe": 5.3, "Mn": 3.9, "Mo": 4.38, "Ni": 6.2, "V": 3.25,
                     "W": 6.2}


# Response in VASP ------------------------------------------------------------------------


@dataclass(frozen=True)
class Run:
    """One VASP run of the response calculation."""

    kind: str  # "ground", "fixed" (charge density kept) or "relaxed" (charge density free)
    alpha: float  # eV
    electrons: tuple[float, ...]  # s, p, d (and f) electrons of the first atom of each species
    species: int | None  # which species has the potential
    orbital: int | None  # l of its shell
    settings: tuple  # must be the same in all runs


@dataclass
class Response:
    alphas: dict[str, list[float]]  # "fixed" and "relaxed" -> eV
    electrons: dict[str, list[float]]
    slopes: dict[str, float]  # electrons per eV
    offsets: dict[str, float]
    u: float  # eV
    error: float  # eV, from the fit and the rounding of the printed numbers
    findings: list[Finding]


def read_run(lines: Iterable[str], name: str = "OUTCAR") -> Run:
    """Read the potential and the electrons of the first atom of each species from OUTCAR."""
    counts: list[int] = []
    tags: dict[str, list[float]] = {}
    table: list[list[float]] = []
    header: list[str] = []
    ldau = None
    charge = 0
    cutoff = kpoints = None
    finished = converged = False
    state = ""
    for line in lines:
        if state:  # inside the table "total charge"
            words = line.split()
            if line.lstrip().startswith("# of ion"):
                header, state = words[3:-1], "rows"
            elif state == "rows" and words and words[0].isdecimal():
                try:
                    table.append([float(word) for word in words[1:-1]])
                except ValueError:
                    raise ValueError(f"{name}: the table of electrons is damaged.") from None
            elif state == "rows" and table:
                state = ""
            continue
        if line.strip() == "total charge":
            table, state = [], "head"
        elif "ions per type =" in line and not counts:
            counts = [int(word) for word in line.split("=")[1].split()]
        elif match := re.search(r"LDAUTYPE\s*=\s*(\d)", line):
            ldau = int(match[1])
        elif match := re.search(r"\b(LDAU[LUJ])\s*=(.*)", line):
            # VASP 6 also repeats INCAR, with comments; the later lines have only numbers.
            tags[match[1]] = [float(w) for w in match[2].split() if re.fullmatch(r"[-+]?[\d.]+", w)]
        elif match := re.match(r"\s*ICHARG\s*=\s*(\d+)", line):
            charge = int(match[1])
        elif match := re.match(r"\s*ENCUT\s*=\s*([\d.]+)", line):
            cutoff = float(match[1])
        elif "NKPTS =" in line and kpoints is None:
            kpoints = int(line.split("NKPTS =")[1].split()[0])
        elif " Iteration " in line:
            converged = False
        elif "aborting loop because EDIFF is reached" in line:
            converged = True
        elif "General timing and accounting" in line:
            finished = True
    if not finished:
        raise ValueError(f"{name}: the run is not finished.")
    if not converged:
        raise ValueError(f"{name}: the electronic loop did not converge.")
    if not counts or len(table) != sum(counts) or not header:
        raise ValueError(f"{name}: the table of electrons per atom is missing. Set LORBIT = 11.")
    starts = [sum(counts[:i]) for i in range(len(counts))]
    electrons = tuple(value for start in starts for value in table[start])
    settings = (tuple(counts), tuple(header), cutoff, kpoints)
    if ldau is None:
        return Run("ground", 0.0, electrons, None, None, settings)
    if ldau != 3:
        raise ValueError(f"{name}: LDAUTYPE = {ldau}. The response needs LDAUTYPE = 3.")
    chosen = [i for i, l in enumerate(tags.get("LDAUL", [])) if l >= 0]
    if len(chosen) != 1 or not len(tags["LDAUL"]) == len(counts) == len(tags.get("LDAUU", [])) \
            == len(tags.get("LDAUJ", [])):
        raise ValueError(f"{name}: the potential must act on exactly one species.")
    place = chosen[0]
    if counts[place] != 1:
        raise ValueError(f"{name}: the potential acts on {counts[place]} atoms. Make the atom a species "
                         "of its own.")
    up, down = tags["LDAUU"][place], tags["LDAUJ"][place]
    if abs(up - down) > 1e-6:
        raise ValueError(f"{name}: LDAUU and LDAUJ differ, so the two spins have different potentials. "
                         "For U they must be equal.")
    return Run("fixed" if charge >= 10 else "relaxed", up, electrons, place,
               int(tags["LDAUL"][place]), settings)


def from_runs(runs: list[Run]) -> Response:
    """Sort the runs by what OUTCAR says, not by the names of the folders, and calculate U."""
    ground = [run for run in runs if run.kind == "ground" or not run.alpha]
    moved = [run for run in runs if run not in ground]
    if len(ground) != 1:
        raise ValueError(f"One run without the potential is needed, but {len(ground)} were found.")
    if not moved:
        raise ValueError("No runs with a potential (LDAUTYPE = 3) were found.")
    if len({run.settings for run in runs}) > 1:
        raise ValueError("The runs have different atoms, ENCUT or k-points. All must be the same.")
    if len({(run.species, run.orbital) for run in moved}) > 1:
        raise ValueError("The potential acts on different atoms or shells.")
    counts, header, *_ = runs[0].settings
    orbital = moved[0].orbital
    if orbital >= len(header):
        raise ValueError("OUTCAR has no column for this shell.")
    place = moved[0].species * len(header) + orbital
    points = {kind: [(run.alpha, run.electrons[place]) for run in moved if run.kind == kind]
              for kind in ("fixed", "relaxed")}
    return fit(points["fixed"], points["relaxed"], ground[0].electrons[place], 4 * orbital + 2)


def from_text(text: str) -> Response:
    """Read lines: alpha, electrons with fixed charge density, electrons with free charge density."""
    fixed, relaxed, ground = [], [], None
    for line in text.strip().splitlines():
        try:
            values = [float(word) for word in line.replace(",", " ").split()]
        except ValueError:
            values = []
        if len(values) == 2 and not values[0]:
            values.append(values[1])
        if len(values) != 3 or not all(map(math.isfinite, values)):
            raise ValueError(f'"{line.strip()}": write alpha and both numbers of electrons, e.g. '
                             "0.1 8.488 8.452")
        alpha, first, second = values
        if alpha:
            fixed.append((alpha, first))
            relaxed.append((alpha, second))
        elif first != second or ground is not None:
            raise ValueError("Write alpha = 0 once. Without a potential, both numbers are the same.")
        else:
            ground = first
    return fit(fixed, relaxed, ground)


def fit(fixed: list, relaxed: list, ground: float | None = None, full: int | None = None) -> Response:
    """Calculate U = 1/|chi| - 1/|chi0| from pairs of (alpha, electrons)."""
    found: list[Finding] = []
    alphas, electrons, slopes, offsets, errors = {}, {}, {}, {}, {}
    if {alpha for alpha, _ in fixed} != {alpha for alpha, _ in relaxed}:
        found.append(warning("The runs with fixed and with free charge density do not have the same "
                             "potentials. Some runs are missing."))
    for kind, points in (("fixed", fixed), ("relaxed", relaxed)):
        label = f"{kind if kind == 'fixed' else 'free'} charge density"
        if len({alpha for alpha, _ in points}) < len(points):
            raise ValueError(f"Two runs with {label} have the same potential.")
        every = sorted([*points, *([(0.0, ground)] if ground is not None else [])])
        if len(every) < 2:
            raise ValueError(f"At least two runs with {label} are needed.")
        x, y = map(np.array, zip(*every, strict=True))
        slope, offset = np.polyfit(x, y, 1)
        rest = y - slope * x - offset
        scatter = math.sqrt(float(rest @ rest) / (len(x) - 2)) if len(x) > 2 else 0.0
        spread = math.sqrt(float(((x - x.mean()) ** 2).sum()))
        alphas[kind], electrons[kind] = x.tolist(), y.tolist()
        slopes[kind], offsets[kind] = float(slope), float(offset)
        errors[kind] = max(scatter, ROUNDING) / spread
        if len(x) < 4:
            found.append(warning(f"Only {len(x)} points with {label}. Use at least four to see whether "
                                 "the line is straight."))
        elif abs(rest).max() > max(0.0015, 0.05 * float(np.ptp(y))):
            found.append(warning(f"The points with {label} do not follow a straight line well. Use smaller "
                                 "potentials, and check that all runs have the same magnetic state."))
    chi0, chi = slopes["fixed"], slopes["relaxed"]
    if abs(chi) < 2 * errors["relaxed"] or abs(chi0) < 2 * errors["fixed"]:
        raise ValueError("The electrons hardly change with the potential, so U cannot be calculated. "
                         "Use larger potentials, or check that the potential acts on this shell.")
    if chi * chi0 < 0:
        raise ValueError("The two responses have different signs. Check the runs.")
    u = 1 / abs(chi) - 1 / abs(chi0)
    error = math.hypot(errors["relaxed"] / chi**2, errors["fixed"] / chi0**2)
    if ground is not None and len(fixed) > 1:
        x, y = map(np.array, zip(*fixed, strict=True))
        # With a fixed charge density the line must still pass through the ground state.
        if abs(np.polyval(np.polyfit(x, y, 1), 0.0) - ground) > max(0.003, 0.1 * float(np.ptp(y))):
            found.append(problem("The runs with fixed charge density do not meet the ground state at "
                                 "alpha = 0. Check that LMAXMIX is 4 for d and 6 for f electrons in all "
                                 "runs, and that CHGCAR of the ground state was used."))
    if u <= 0:
        found.append(problem("U is not positive. Do not use it. Check the runs; the method also fails for "
                             "shells that are nearly full or empty."))
    elif error > 0.1 * u:
        found.append(warning(f"The uncertainty of the fit is ±{error:.2f} eV. Use more or larger "
                             "potentials."))
    else:
        found.append(good(f"Both responses are clear. The fit alone is uncertain by ±{error:.2f} eV."))
    level = offsets["fixed"]
    if full and (level > 0.93 * full or level < 0.05 * full):
        found.append(warning(f"The shell has {level:.2f} of {full} electrons. Linear response is not "
                             "reliable for a shell that is nearly full or empty."))
    found.append(warning("Repeat this with a larger supercell. Only a U that no longer changes is a "
                         "result: copies of the atom that are too close change it."))
    return Response(alphas, electrons, slopes, offsets, u, error, found)


def image_distance(structure) -> float:
    """Return the shortest distance between copies of one atom, angstrom. Vacuum does not count."""
    slab = layer(structure)[1] is not None
    steps = [(i, j, k) for i in (-1, 0, 1) for j in (-1, 0, 1) for k in ((0,) if slab else (-1, 0, 1))]
    return min(float(np.linalg.norm(np.array(s) @ structure.lattice.matrix)) for s in steps if any(s))


def suggest_supercell(structure) -> tuple[int, int, int]:
    """Return the smallest repeats that keep copies of an atom about IMAGE apart."""
    repeats = [max(1, math.ceil(IMAGE / length - 1e-9)) for length in structure.lattice.abc]
    if layer(structure)[1] is not None:
        repeats[2] = 1
    return tuple(repeats)


def isolate(setup: Setup, atom: int, repeats: tuple[int, int, int]) -> Setup:
    """Make the supercell, with the chosen atom first and the rest of its element after it."""
    if not 0 <= atom < len(setup.structure):
        raise ValueError(f"The structure has {len(setup.structure)} atoms.")
    if min(repeats) < 1 or math.prod(repeats) * len(setup.structure) > 1000:
        raise ValueError("The supercell must have at most 1000 atoms.")
    moments = setup.moments or [0.0] * len(setup.structure)
    cell = setup.structure.copy(site_properties={"moment": moments, "atom": list(range(len(moments)))})
    cell.make_supercell(repeats)
    first = next(i for i, site in enumerate(cell) if site.properties["atom"] == atom)
    element = cell[first].specie.symbol
    order = [element, *(e for e in setup.elements if e != element)]
    places = sorted(range(len(cell)),
                    key=lambda i: (i != first, order.index(cell[i].specie.symbol)))
    sites = [cell[i] for i in places]
    ordered = type(cell).from_sites(sites)
    return replace(
        setup, structure=ordered, hubbard={},
        moments=[site.properties["moment"] for site in sites] if setup.moments is not None else None,
        grid=tuple(math.ceil(n / m) for n, m in zip(setup.grid, repeats, strict=True)),
    )


def _on(value: str | None) -> bool:
    return (value or "").strip(". ").upper().startswith("T")


def vasp_package(setup: Setup, atom: int, repeats: tuple[int, int, int],
                 alphas: Iterable[float] = ALPHAS) -> dict[str, str]:
    """Return path -> text for the ground state and two runs for each potential."""
    alphas = sorted(set(alphas))
    if len(alphas) < 2 or 0 in alphas or max(map(abs, alphas)) > 0.5:
        raise ValueError("Give at least two potentials between -0.5 and 0.5 eV, without zero.")
    if len({f"{a:.3f}" for a in alphas}) < len(alphas):
        raise ValueError("The potentials need at most three decimals.")
    other = setup.other
    if _on(other.get("LHFCALC")) or other.get("METAGGA", "").strip(". ").upper() not in ("", "NONE", "--"):
        raise ValueError("With a hybrid or meta-GGA functional, VASP cannot use a fixed charge density, "
                         "which this method needs.")
    if job_setup._noncollinear(setup):
        raise ValueError("Spin-orbit coupling and non-collinear spins are not supported here. Calculate U "
                         "without them.")
    if "NELECT" in other or other.get("NUPDOWN", "-1").strip() != "-1":
        raise ValueError("NELECT and NUPDOWN belong to the small cell and are wrong for the supercell. "
                         "Remove them from INCAR.")
    element = setup.structure[atom].specie.symbol if 0 <= atom < len(setup.structure) else ""
    large = isolate(setup, atom, repeats)
    orbital = shell(element)[0]
    rest = [e for e in large.elements if e != element]
    same = sum(site.specie.symbol == element for site in large.structure) - 1
    rest_species = [element, *rest] if same else rest
    species = [element, *rest_species]
    counts = [1] + [same if i == 0 and same else
                    sum(site.specie.symbol == e for site in large.structure)
                    for i, e in enumerate(rest_species)]
    job_setup._check(large, ["static"], job_setup.VASP_STEPS)
    ground = job_setup._incar(large, "static").replace("LWAVE = .FALSE.", "LWAVE = .TRUE.")
    base = ground.replace("LWAVE = .TRUE.", "LWAVE = .FALSE.").replace("LCHARG = .TRUE.",
                                                                       "LCHARG = .FALSE.")
    kpoints = job_setup._kpoints(large, 1)
    files = {"POSCAR": _poscar(large.structure, species, counts), "ground/INCAR": ground,
             "ground/KPOINTS": kpoints}
    names = []
    for alpha in alphas:
        name = f"{'m' if alpha < 0 else 'p'}{abs(alpha):.3f}"
        names.append(name)
        zeros = " 0" * len(rest_species)
        block = (f"\n# Potential of {alpha:g} eV on the {shell(element)[1]} shell of atom 1. This is not U.\n"
                 f"LDAU = .TRUE.\nLDAUTYPE = 3\nLDAUL = {orbital}{' -1' * len(rest_species)}\n"
                 f"LDAUU = {alpha:g}{zeros}\nLDAUJ = {alpha:g}{zeros}\n")
        files[f"fixed_{name}/INCAR"] = base + block + "ICHARG = 11\n"
        files[f"relaxed_{name}/INCAR"] = base + block
        files[f"fixed_{name}/KPOINTS"] = files[f"relaxed_{name}/KPOINTS"] = kpoints
    labels = " ".join(setup.potentials.get(e, e) for e in species)
    formula = setup.structure.composition.reduced_formula
    files["run.sh"] = job_setup.vasp_start(
        large, f"{formula}_U", "linear response for U", labels) + f'''
run_vasp ground "$structure"
for alpha in {" ".join(names)}; do
    for kind in fixed relaxed; do
        run="${{kind}}_$alpha"
        if ! finished "$run"; then
            cp ground/WAVECAR "$run/"
            [ "$kind" = relaxed ] || cp ground/CHGCAR "$run/"
        fi
        run_vasp "$run" "$structure"
        rm -f "$run/WAVECAR" "$run/CHGCAR"  # only the copies made above
    done
done
echo "All runs finished. Copy this folder into data/calculations of the app and open Hubbard U."
'''
    files["README.txt"] = f"""Linear response for U of {element} {shell(element)[1]} in {formula} with VASP

POSCAR is a supercell of {" x ".join(map(str, repeats))} with {len(large.structure)} atoms. Atom 1 is a \
species of its own, so POTCAR
needs its potential twice: {labels}. run.sh joins your own licensed files in this order.

  ground:     run without U and without potential
  fixed_*:    potential alpha on atom 1, charge density kept (ICHARG = 11)
  relaxed_*:  the same potential, charge density free

1. Copy this folder to the computer that has VASP and your licence.
2. Check VASP, POTCAR_DIR and the lines for your job system in run.sh.
3. Start: bash run.sh{job_setup._submit(setup)}   ({2 * len(alphas) + 1} runs; start it again to continue)
4. Check the magnetic moments in ground/OUTCAR. A wrong magnetic state gives a wrong U.
5. Copy the folder (without POTCAR, CHGCAR and WAVECAR) into data/calculations and open Hubbard U.
6. Repeat with a larger supercell until U no longer changes.

In the names, m means minus and p means plus. The structure must be relaxed before this calculation.
"""
    return files


def _poscar(structure, species: list[str], counts: list[int]) -> str:
    # pymatgen would join the two groups of the same element.
    lines = [f"{structure.composition.reduced_formula}: atom 1 has the potential", "1.0"]
    lines += [" ".join(f"{x:.10f}" for x in row) for row in structure.lattice.matrix]
    lines += [" ".join(species), " ".join(map(str, counts)), "direct"]
    lines += [" ".join(f"{x:.10f}" for x in site.frac_coords) for site in structure]
    return "\n".join(lines) + "\n"


# hp.x of Quantum ESPRESSO ------------------------------------------------------------------


@dataclass(frozen=True)
class Site:
    number: int
    label: str  # e.g. Ni1
    shell: str | None  # e.g. 3d; older versions do not print it
    u: float  # eV
    start: float | None = None  # U of the pw.x run, eV


def _edit(text: str, remove: tuple[str, ...], system: tuple[str, ...], electrons: tuple[str, ...]) -> str:
    """Remove settings of a pw.x input and add others to two of its sections."""
    lines = []
    for line in text.splitlines():
        if line.strip().startswith(remove):
            continue
        lines.append(line)
        if line == "&SYSTEM":
            lines += [f"  {new}" for new in system]
        elif line == "&ELECTRONS":
            lines += [f"  {new}" for new in electrons]
    return "\n".join(lines) + "\n"


def qe_package(setup: Setup, elements: list[str], qgrid: tuple[int, int, int],
               start: dict[str, float] | None = None) -> dict[str, str]:
    """Return path -> text for pw.x and hp.x."""
    if not elements or any(e not in setup.elements for e in elements):
        raise ValueError("Choose the elements that get a U.")
    if min(qgrid) < 1:
        raise ValueError("The q-point grid needs three whole numbers.")
    if job_setup._noncollinear(setup):
        raise ValueError("Spin-orbit coupling and non-collinear spins are not supported here.")
    if _on(setup.other.get("LHFCALC")):
        raise ValueError("hp.x does not work with hybrid functionals.")
    start = start or {}
    setup = replace(setup, hubbard={e: start.get(e) or START_U for e in elements})
    job_setup._check(setup, ["scf"], job_setup.QE_STEPS)
    prefix = setup.structure.composition.reduced_formula
    text = job_setup._pw_input(setup, "scf")
    # hp.x refuses the 2D cutoff. Forces are not needed.
    always = ("tprnfor", "tstress", "conv_thr", "assume_isolated")
    smearing = ("occupations", "smearing", "degauss")
    magnetic = setup.moments is not None and any(setup.moments)
    files, names = {}, {}
    if setup.metal:
        names["scf"] = "01_scf"
        files["01_scf/pw.in"] = _edit(text, always, (), ("conv_thr = 1.0d-15",))
    elif magnetic:
        names |= {"start": "01_smearing", "scf": "02_fixed"}
        files["01_smearing/pw.in"] = _edit(
            text, (*always, "degauss"), ("degauss = 0.001  ! Ry",), ("conv_thr = 1.0d-10",))
        files["02_fixed/pw.in"] = _edit(
            text, (*always, *smearing, "starting_magnetization"),
            ("occupations = 'fixed'  ! run.sh adds nbnd and tot_magnetization of step 1",),
            ("conv_thr = 1.0d-15", "startingpot = 'file'", "startingwfc = 'file'"))
    else:
        names["scf"] = "01_scf"
        files["01_scf/pw.in"] = _edit(text, (*always, *smearing), ("occupations = 'fixed'",),
                                      ("conv_thr = 1.0d-15",))
    folder = f"{len(names) + 1:02d}_hp"
    files[f"{folder}/hp.in"] = (
        f"&INPUTHP\n  prefix = '{prefix}'\n  outdir = '../tmp'\n"
        + "".join(f"  nq{i} = {n}\n" for i, n in enumerate(qgrid, 1))
        + "  conv_thr_chi = 1.0d-8\n  iverbosity = 2\n/\n")
    script = job_setup.qe_start(setup, f"{prefix}_hp", "Hubbard U with hp.x")
    last = names["scf"]
    if "start" in names:
        first = names["start"]
        script += rf'''
prepare {first}
run {first} pw.run.in pw.out pw.x
converged {first}
# hp.x needs fixed occupations for an insulator, and these need the bands and the moment of step 1.
bands="$(awk '/number of Kohn-Sham states=/ {{ n = $NF }} END {{ print n }}' {first}/pw.out)"
moment="$(awk '/total magnetization/ {{ m = $4 }} END {{ printf "%.4f", m }}' {first}/pw.out)"
whole="$(awk -v m="$moment" 'BEGIN {{ r = (m < 0) ? int(m - 0.5) : int(m + 0.5); d = m - r
    if (d < -0.05 || d > 0.05) exit 1; print r }}')" \
    || stop "The moment is $moment, not a whole number, so this is not an insulator. Choose Metal."
prepare {last} "$bands"
awk -v m="$whole" '{{ print }} /^&SYSTEM/ {{ print "  tot_magnetization = " m }}' {last}/pw.run.in > {last}/pw.new
mv {last}/pw.new {last}/pw.run.in
run {last} pw.run.in pw.out pw.x
converged {last}
'''
    else:
        script += f"\nprepare {last}\nrun {last} pw.run.in pw.out pw.x\nconverged {last}\n"
    script += f'''
cp {last}/pw.run.in {folder}/scf.in  # the app reads the first U from it
run {folder} hp.in hp.out hp.x
[ -s {folder}/$PREFIX.Hubbard_parameters.dat ] || stop "hp.x wrote no U. Read {folder}/hp.out."
cat {folder}/$PREFIX.Hubbard_parameters.dat | head -20
echo "Finished. Copy this folder into data/calculations of the app and open Hubbard U."
'''
    files["run.sh"] = script
    potentials = ", ".join(setup.potentials.get(e, f"{e}.UPF") for e in setup.elements)
    files["README.txt"] = f"""Hubbard U of {", ".join(elements)} in {prefix} with hp.x (Quantum ESPRESSO 7.1 or newer)

1. Copy this folder to the computer that has Quantum ESPRESSO.
2. Make a folder pseudo next to run.sh with your pseudopotentials: {potentials}
   U belongs to these files. Use the same ones in all later runs.
3. Set ecutwfc and ecutrho in every pw.in to the values advised for them.
4. Check MPI in run.sh and start: bash run.sh{job_setup._submit(setup)}
5. Copy the folder (without tmp and pseudo) into data/calculations and open Hubbard U.
6. Test the q-point grid in hp.in and the k-point grid: repeat with larger ones until U stays the same.
7. For a self-consistent U, make a new package with the calculated U as start, relax the structure with
   this U, and repeat until U changes by less than {SAME_U:g} eV.

hp.x does not work directly after vc-relax: relax first, then use this package with the relaxed structure.
It also refuses tetrahedra, the 2D cutoff of pw.x, hybrid and meta-GGA functionals.
"""
    return files


_SITE = re.compile(r"^\s*(\d+)\s+(\d+)\s+(\S+)\s+(-?\d+)\s+(\d+)\s+(\S+)\s+(?:(\d[spdf])\s+)?"
                   r"(-?\d+\.\d+)\s*$")


def read_hp(text: str, scf: str = "") -> list[Site]:
    """Read *.Hubbard_parameters.dat of hp.x, and the first U from the input of pw.x."""
    head, _, rest = text.partition("Hubbard U (eV)")
    if "Hubbard U parameters" not in head:
        raise ValueError("This is not a *.Hubbard_parameters.dat file of hp.x.")
    starts = {label: float(value.lower().replace("d", "e")) for label, value in re.findall(
        r"^\s*U\s+(\w+)-\w+\s+([-+.\deEdD]+)", scf, re.M)}
    sites = []
    for line in rest.splitlines():
        if "=---" in line:
            break
        if match := _SITE.match(line):
            sites.append(Site(int(match[1]), match[3], match[7], float(match[8]), starts.get(match[3])))
        elif line.strip():
            raise ValueError(f"This line could not be read: {line.strip()}")
    if not sites:
        raise ValueError("The file has no values of U.")
    return sites


def element_of(label: str) -> str:
    """Return the element of a label of Quantum ESPRESSO such as Ni1."""
    from pymatgen.core import Element

    word = re.match(r"[A-Za-z]{1,2}", label)
    for size in (2, 1):
        name = (word[0] if word else "")[:size].capitalize()
        if len(name) == size and Element.is_valid_symbol(name):
            return name
    raise ValueError(f"The element of {label} is not known.")


def assess_hp(sites: list[Site]) -> list[Finding]:
    found = []
    groups: dict[str, list[Site]] = {}
    for site in sites:
        groups.setdefault(element_of(site.label), []).append(site)
    for element, members in groups.items():
        values = [site.u for site in members]
        if min(values) <= 0:
            found.append(problem(f"{element}: U is not positive. Do not use it. The method fails for "
                                 "shells that are nearly full or empty."))
        elif max(values) - min(values) > SAME_U:
            found.append(warning(f"{element}: U goes from {min(values):.2f} to {max(values):.2f} eV, so "
                                 "the atoms are different. Give them different labels and their own U."))
    known = [site for site in sites if site.start is not None]
    if known:
        change = max(abs(site.u - site.start) for site in known)
        if change <= SAME_U:
            found.append(good(f"U is self-consistent: it changed by at most {change:.2f} eV."))
        elif max(site.start for site in known) < 0.01:
            found.append(warning("This is the first step, from almost zero U. For a self-consistent U, "
                                 "repeat it with the new U."))
        else:
            found.append(warning(f"U changed by {change:.2f} eV. Repeat it with the new U."))
    found.append(warning("Check that U does not change with more q-points and k-points."))
    return found


# Dudarev -----------------------------------------------------------------------------------


def effective(u: float, j: float) -> float:
    """Return U - J, the only number in the form of Dudarev."""
    if not (math.isfinite(u) and math.isfinite(j)) or j < 0:
        raise ValueError("U and J must be numbers, and J cannot be negative.")
    if u < j:
        raise ValueError("U - J is negative. This would favour partly filled orbitals. Check U and J.")
    return u - j


def dudarev(u_eff: float, occupations: list[float]) -> tuple[float, list[float]]:
    """Return the energy (eV) and the shift of each orbital (eV).

    E = U_eff/2 sum(n - n^2) and V = U_eff (1/2 - n), where n are the eigenvalues of the occupation
    matrix, one for each orbital and spin.
    """
    if not occupations or any(not 0 <= n <= 1 for n in occupations):
        raise ValueError("Occupations of one orbital and one spin are between 0 and 1.")
    return (u_eff / 2 * sum(n - n * n for n in occupations), [u_eff * (0.5 - n) for n in occupations])


def input_blocks(elements: list[str], values: dict[str, float]) -> tuple[str, str]:
    """Return the lines for INCAR (elements in the order of POSCAR) and for pw.x."""
    chosen = {e: values[e] for e in elements if values.get(e)}
    if not chosen:
        raise ValueError("Give at least one element a U above zero.")
    orbitals = [shell(e)[0] if e in chosen else -1 for e in elements]
    mixing = {3: 6, 2: 4}.get(max(orbitals), 2)
    incar = "\n".join([
        f"# DFT + U of Dudarev, order of POSCAR: {' '.join(elements)}", "LDAU = .TRUE.", "LDAUTYPE = 2",
        "LDAUL = " + " ".join(map(str, orbitals)),
        "LDAUU = " + " ".join(f"{chosen.get(e, 0):g}" for e in elements) + "  # U - J",
        "LDAUJ = " + " ".join("0" for _ in elements), "LDAUPRINT = 1  # prints the occupation matrices",
        f"LMAXMIX = {mixing}", "LASPH = .TRUE.",
    ]) + "\n"
    card = "HUBBARD {ortho-atomic}\n" + "".join(
        f"U {e}-{shell(e)[1]} {u:g}\n" for e, u in chosen.items())
    return incar, card
