"""Complete input packages for VASP and Quantum ESPRESSO: every step, and one run.sh.

Nothing is started here. The user copies the package to a computer with the program, checks it and
starts run.sh. VASP potentials are licensed: run.sh joins the user's own files, and stops without them.
"""

import io
import math
import re
import zipfile
from dataclasses import dataclass, field, replace
from pathlib import Path

from tools.energies import _grid
from tools.qe_reader import _centre_shift, cell_vectors
from tools.structure_analyzer import StructureError, kpoint_grid, open_axes, read_structure, to_poscar
from tools.vasp_inputs import _read_incar, band_path, make_band_kpoints, mixing

VASP_STEPS = {
    "lattice": "Lattice scan of a layer, atoms relaxed at each size",
    "relax": "Relaxation",
    "static": "Static run (charge density)",
    "dos": "Density of states",
    "bands": "Band structure",
    "optics": "Optical properties",
}
QE_STEPS = {
    "converge": "Convergence tests (cut-off and k-points)",
    "relax": "Relaxation of cell and atoms (vacuum kept)",
    "scf": "Static run (charge density)",
    "bands": "Band structure",
    "dos": "Density of states",
}
SCHEDULERS = ("None", "SLURM", "PBS")
# Tags that describe the physics, not one step or one computer
_KEPT = (
    "PREC", "LREAL", "ADDGRID", "LASPH", "ISYM", "ALGO", "NELM", "GGA", "METAGGA", "IVDW", "LUSE_VDW",
    "AGGAC", "ZAB_VDW", "LHFCALC", "HFSCREEN", "AEXX", "LSORBIT", "LNONCOLLINEAR", "SAXIS",
    "LDIPOL", "IDIPOL", "DIPOL", "NELECT", "NUPDOWN", "LMAXMIX", "PARAM1", "PARAM2", "BPARAM",
    "CPARAM",
)
_SMEARING = {True: ("1", "0.1"), False: ("0", "0.05")}


@dataclass
class Setup:
    structure: object  # pymatgen Structure; its order of atoms is used everywhere
    cutoff: float  # eV for VASP, Ry for Quantum ESPRESSO
    grid: tuple[int, int, int]
    metal: bool = True
    moments: list[float] | None = None  # starting moment of each atom; None means no spin
    hubbard: dict[str, float] = field(default_factory=dict)  # element -> U in eV
    potentials: dict[str, str] = field(default_factory=dict)  # element -> folder or file name
    other: dict[str, str] = field(default_factory=dict)  # further INCAR tags
    lattice: list[float] = field(default_factory=list)  # values of a for the scan, angstrom
    cores: int = 8
    scheduler: str = "None"
    hours: int = 24

    @property
    def elements(self) -> list[str]:
        return list(dict.fromkeys(site.specie.symbol for site in self.structure))

    @property
    def kind(self) -> str:
        """Return crystal, layer (vacuum along c), turned layer (along a or b), wire or molecule."""
        empty = open_axes(self.structure)
        if sum(empty) == 1:
            return "layer" if empty[2] else "turned layer"
        return ("crystal", "", "wire", "molecule")[sum(empty)]

    @property
    def slab(self) -> bool:
        return self.kind == "layer"


def from_folder(folder: Path) -> tuple[Setup, list[str]]:
    """Take structure and settings from a VASP calculation. Returns notes about what was not found."""
    notes: list[str] = []
    path = next((p for p in (folder / "CONTCAR", folder / "POSCAR")
                 if p.is_file() and p.stat().st_size), None)
    if path is None:
        raise ValueError("The folder has no POSCAR or CONTCAR.")
    try:
        structure = read_structure(path.name, _text(path))
    except StructureError as error:
        raise ValueError(f"{path.name}: {error}") from error
    tags = (_read_incar(_text(folder / "INCAR"), []) or {}) if (folder / "INCAR").is_file() else {}
    if not tags:
        notes.append("No INCAR was found, so the usual starting values are used.")
    if (grid := _grid(folder)) is None:
        grid = kpoint_grid(structure, 0.2)
        notes.append("No k-point grid was found, so a spacing of 0.2 1/Å is used.")
    setup = Setup(structure, _first(tags.get("ENCUT")) or 520, tuple(grid))
    if "ENCUT" not in tags:
        notes.append("ENCUT was not found: 520 eV is only a starting value.")
    setup.metal = (_first(tags.get("ISMEAR")) or 0) > 0
    if tags.get("ISPIN", "1").strip() == "2":
        moments = expand(tags.get("MAGMOM", ""))
        if len(moments) != len(structure):
            moments = [1.0] * len(structure)
            notes.append("MAGMOM did not fit this structure, so every atom starts with 1 μB.")
        setup.moments = moments
    if tags.get("LDAU", "F").strip(".").upper().startswith("T"):
        values = expand(tags.get("LDAUU", ""))
        if len(values) == len(setup.elements):
            setup.hubbard = {e: u for e, u in zip(setup.elements, values, strict=True) if u}
        else:
            notes.append("LDAUU does not have one value for each element, so U was not taken over. Enter it here.")
        if any(expand(tags.get("LDAUJ", ""))) or tags.get("LDAUTYPE", "2").strip() != "2":
            raise ValueError("Only DFT + U with LDAUTYPE = 2 and J = 0 is supported here.")
    setup.other = {name: tags[name] for name in _KEPT if name in tags}
    if _noncollinear(setup):
        # Each atom has a moment along x, y and z here, and ISPIN has no effect.
        vectors = expand(tags.get("MAGMOM", ""))
        if len(vectors) == 3 * len(structure):
            setup.moments, setup.other["MAGMOM"] = None, tags["MAGMOM"]
            notes = [note for note in notes if not note.startswith("MAGMOM")]
            notes.append("This run has moments along x, y and z. They are copied as they are; moments "
                         "entered here would replace them and point along z.")
        else:
            notes.append("This run has spin-orbit coupling or non-collinear moments, but MAGMOM does not "
                         "have three values for each atom. Check the starting moments.")
    if (folder / "OUTCAR").is_file():
        with (folder / "OUTCAR").open(encoding="utf-8", errors="replace") as lines:
            for line in lines:
                if line.lstrip().startswith("TITEL"):
                    label = (line.split("=")[1].split() + ["", ""])[1]
                    setup.potentials.setdefault(label.split("_")[0], label)
                elif "Iteration" in line:
                    break
    return setup, notes


def kind_notes(setup: Setup) -> list[str]:
    """Say what is different when the cell cannot be relaxed because of its vacuum."""
    if setup.kind == "molecule":
        return ["There is vacuum on all sides, so this is treated as a molecule: only the atoms are relaxed, "
                "and the cell is kept. One k-point is enough."]
    if setup.kind == "wire":
        return ["There is vacuum in two directions, so this is treated as a wire: only the atoms are relaxed. "
                "The length of the cell is kept. Find it with several runs of different length."]
    if setup.kind == "turned layer":
        return ["The vacuum of this layer is along a or b, so only the atoms are relaxed and the cell is kept. "
                "To find the lattice constant, turn the cell so that the vacuum is along c."]
    return []


def group(setup: Setup) -> Setup:
    """Put atoms of one element together, as POSCAR needs, and keep each moment with its atom."""
    places = sorted(range(len(setup.structure)),
                    key=lambda i: setup.elements.index(setup.structure[i].specie.symbol))
    if places == list(range(len(places))):
        return setup
    if "MAGMOM" in setup.other:
        raise ValueError("Atoms of the same element must stand together in POSCAR.")
    structure = type(setup.structure).from_sites([setup.structure[i] for i in places])
    return replace(setup, structure=structure,
                   moments=None if setup.moments is None else [setup.moments[i] for i in places])


def _noncollinear(setup: Setup) -> bool:
    return any(setup.other.get(tag, "F").strip(". ").upper().startswith("T")
               for tag in ("LSORBIT", "LNONCOLLINEAR"))


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _first(text: str | None) -> float | None:
    try:
        return float((text or "").split()[0])
    except (IndexError, ValueError):
        return None


def expand(text: str) -> list[float]:
    """Read values where 3*0.5 means three values."""
    values: list[float] = []
    for word in re.sub(r"\s*\*\s*", "*", text).split():
        count, _, value = word.rpartition("*")
        try:
            values += [float(value)] * int(count or 1)
        except ValueError:
            return []
    return values


def shell(element: str) -> tuple[int, str]:
    """Return l and name of the shell for U, e.g. (2, "3d")."""
    from pymatgen.core import Element

    data = Element(element)
    if data.block == "f":
        return 3, f"{data.row - 2}f"
    if data.block == "d":
        return 2, f"{data.row - 1}d"
    if data.block == "p":
        return 1, f"{data.row}p"
    raise ValueError(f"No usual U shell is known for {element}.")


def _check(setup: Setup, steps: list[str], known: dict) -> None:
    if not steps or any(step not in known for step in steps):
        raise ValueError("Choose at least one step.")
    base = "static" if "static" in known else "scf"
    if base not in steps and {"dos", "bands", "optics"} & set(steps):
        raise ValueError("DOS, bands and optics need the static run.")
    if setup.moments is not None and len(setup.moments) != len(setup.structure):
        raise ValueError(f"{len(setup.structure)} starting moments are needed, one for each atom.")
    if setup.scheduler not in SCHEDULERS:
        raise ValueError("Unknown job system.")
    # These names go into a shell script, so only plain file names are allowed.
    for name in setup.potentials.values():
        if not re.fullmatch(r"\w[\w.+-]*", name, re.ASCII):
            raise ValueError(f"'{name}' is not a plain potential name.")


# VASP ----------------------------------------------------------------------------------


def vasp_package(setup: Setup, steps: list[str]) -> dict[str, str]:
    """Return path -> text for all files. POTCAR is not included."""
    steps = [step for step in VASP_STEPS if step in steps]
    _check(setup, steps, VASP_STEPS)
    # POSCAR lists each element once, so atoms of one element must stand together.
    setup = group(setup)
    if "lattice" in steps:
        if not setup.slab:
            raise ValueError("The lattice scan is for layers with vacuum along c. The relaxation also changes a "
                             "bulk cell.")
        if len(setup.lattice) < 5 or sorted(set(setup.lattice)) != list(setup.lattice):
            raise ValueError("The lattice scan needs at least five rising values of a.")
    hybrid = setup.other.get("LHFCALC", "F").strip(". ").upper().startswith("T")
    if (hybrid or setup.other.get("METAGGA")) and {"dos", "bands"} & set(steps):
        raise ValueError("With a hybrid or meta-GGA functional, VASP cannot use a fixed charge "
                         "density for DOS and bands. Prepare these runs yourself.")
    files = {"POSCAR": to_poscar(setup.structure)}
    names = {step: f"{number:02d}_{step}" for number, step in enumerate(steps, 1)}
    for step, folder in names.items():
        files[f"{folder}/INCAR"] = _incar(setup, step)
        files[f"{folder}/KPOINTS"] = (
            make_band_kpoints(setup.structure) if step == "bands"
            else _kpoints(setup, 2 if step in ("dos", "optics") else 1)
        )
    files["run.sh"] = _vasp_script(setup, names)
    files["README.txt"] = _vasp_readme(setup, names)
    return files


def _kpoints(setup: Setup, factor: int) -> str:
    grid = " ".join(str(n * factor if n > 1 else n) for n in setup.grid)
    return f"Confirm with a convergence test\n0\nGamma\n{grid}\n0 0 0\n"


def _incar(setup: Setup, step: str) -> str:
    smearing, sigma = _SMEARING[setup.metal]
    moving = step in ("lattice", "relax")
    lines = [
        f"SYSTEM = {setup.structure.composition.reduced_formula} {step}",
        "",
        "# The same in all steps",
        f"ENCUT = {setup.cutoff:g}",
    ]
    other = {"PREC": "Accurate", "LREAL": ".FALSE.", "LASPH": ".TRUE.", **setup.other}
    # DFT + U and runs with a fixed charge need the d and f parts of the charge density.
    other["LMAXMIX"] = str(max(int(_first(other.get("LMAXMIX")) or 2), mixing(setup.structure)))
    vectors = other.pop("MAGMOM", None)
    lines += [f"{name} = {value}" for name, value in other.items()]
    if _noncollinear(setup):
        if setup.moments is not None:
            vectors = "  ".join(f"0 0 {m:g}" for m in setup.moments)
        lines += [f"MAGMOM = {vectors}"] if vectors else []
    elif setup.moments is None:
        lines.append("ISPIN = 1")
    else:
        lines += ["ISPIN = 2", "MAGMOM = " + " ".join(f"{m:g}" for m in setup.moments)]
    if setup.hubbard:
        shells = [shell(e)[0] if setup.hubbard.get(e) else -1 for e in setup.elements]
        lines += [
            f"# DFT + U, order: {' '.join(setup.elements)}", "LDAU = .TRUE.", "LDAUTYPE = 2",
            "LDAUL = " + " ".join(map(str, shells)),
            "LDAUU = " + " ".join(f"{setup.hubbard.get(e, 0.0):g}" for e in setup.elements),
            "LDAUJ = " + " ".join("0" for _ in shells),
        ]
    lines += ["", f"# This step: {VASP_STEPS[step]}", f"EDIFF = {'1E-6' if step == 'lattice' else '1E-7'}"]
    if step == "dos":
        # Tetrahedra need k-points in two or three directions.
        lines += [*(["ISMEAR = 0", "SIGMA = 0.05"] if setup.kind in ("wire", "molecule") else ["ISMEAR = -5"]),
                  "NEDOS = 3001"]
    elif step in ("bands", "optics"):
        lines += ["ISMEAR = 0", "SIGMA = 0.05"]
    else:
        lines += [f"ISMEAR = {smearing}", f"SIGMA = {sigma}"]
    if moving:
        lines += ["IBRION = 2", "NSW = 100", f"EDIFFG = {'-0.01' if step == 'lattice' else '-0.005'}",
                  "ISIF = 3" if setup.kind == "crystal" else "ISIF = 2"]
    else:
        lines += ["IBRION = -1", "NSW = 0", "LORBIT = 11"]
    if step in ("dos", "bands", "optics"):
        lines.append("ICHARG = 11")
    if step == "optics":
        lines += ["LOPTICS = .TRUE.", "CSHIFT = 0.1", "NEDOS = 3001",
                  "# run.sh adds NBANDS: three times the value of the static run"]
    lines += ["LWAVE = .FALSE.", f"LCHARG = {'.TRUE.' if step == 'static' else '.FALSE.'}"]
    return "\n".join(lines) + "\n"


def _header(setup: Setup, name: str) -> str:
    if setup.scheduler == "SLURM":
        extra = (f"#SBATCH --job-name={name}\n#SBATCH --nodes=1\n#SBATCH --ntasks={setup.cores}\n"
                 f"#SBATCH --time={setup.hours}:00:00\n#SBATCH --output=job.%j.log\n")
    elif setup.scheduler == "PBS":
        extra = (f"#PBS -N {name}\n#PBS -l nodes=1:ppn={setup.cores}\n"
                 f"#PBS -l walltime={setup.hours}:00:00\n#PBS -j oe\n")
    else:
        extra = ""
    return f"#!/bin/bash\n{extra}"


_COMMON = r'''
set -euo pipefail
export LC_ALL=C
stop() { echo "STOPPED: $*" >&2; exit 1; }
cd "$(dirname "${BASH_SOURCE[0]}")"
# A job system runs a copy of this script elsewhere, so go back to the folder of the package.
[ -f run.sh ] || cd "${SLURM_SUBMIT_DIR:-${PBS_O_WORKDIR:-.}}"
[ -f run.sh ] || stop "Start the job in the folder that has run.sh."
'''

_VASP_FUNCTIONS = r'''
# Your potentials are joined in the order of POSCAR. A POTCAR that is already here is only checked.
if [ ! -s POTCAR ]; then
    parts=()
    for name in "${POTENTIALS[@]}"; do
        [ -s "$POTCAR_DIR/$name/POTCAR" ] || stop "$POTCAR_DIR/$name/POTCAR was not found. Set POTCAR_DIR."
        parts+=("$POTCAR_DIR/$name/POTCAR")
    done
    cat "${parts[@]}" > POTCAR
fi
found="$(awk '$1 == "TITEL" { printf "%s ", $4 }' POTCAR)"
[ "$found" = "${POTENTIALS[*]} " ] || stop "POTCAR has: $found but this package needs: ${POTENTIALS[*]}"

finished() { grep -qs "General timing and accounting" "$1/OUTCAR"; }

run_vasp() {  # folder with INCAR and KPOINTS, POSCAR to use
    if finished "$1"; then
        echo "$1: already finished, not repeated"
    else
        # Nothing is overwritten.
        [ ! -e "$1/OUTCAR" ] || stop "$1/OUTCAR is unfinished. Look at it, then move or rename it."
        cp "$2" "$1/POSCAR"
        cp POTCAR "$1/POTCAR"
        echo "$1: started $(date)"
        (cd "$1" && $VASP > vasp.out 2>&1) || stop "VASP failed in $1. Read $1/vasp.out."
        finished "$1" || stop "VASP did not finish in $1. Read $1/vasp.out."
    fi
    # The last electronic loop must have converged.
    awk '/ Iteration / { ok = 0 } /aborting loop because EDIFF is reached/ { ok = 1 } END { exit !ok }' \
        "$1/OUTCAR" || stop "The electronic loop did not converge in $1."
    if grep -Eq "^ *IBRION *= *2" "$1/INCAR"; then
        grep -q "reached required accuracy" "$1/OUTCAR" || stop "The relaxation did not converge in $1."
    fi
    echo "$1: converged"
}

energy() { awk '/energy  without entropy=/ { e = $NF } END { print e }' "$1/OUTCAR"; }
structure=POSCAR  # the newest structure
'''


def vasp_start(setup: Setup, job: str, title: str, labels: str) -> str:
    """Return the first part of run.sh: settings to check, POTCAR and the function run_vasp."""
    return _header(setup, job) + f'''
# {setup.structure.composition.reduced_formula}: {title}. Start: bash run.sh{_submit(setup)}

# ---- Check these lines for your computer ------------------------------------
# module load vasp
VASP="${{VASP:-mpirun -np {setup.cores} {"vasp_ncl" if _noncollinear(setup) else "vasp_std"}}}"
POTCAR_DIR="${{POTCAR_DIR:-$HOME/potpaw_PBE}}"  # has one folder for each potential
POTENTIALS=({labels})
# -----------------------------------------------------------------------------
''' + _COMMON + _VASP_FUNCTIONS


def _vasp_script(setup: Setup, names: dict[str, str]) -> str:
    formula = setup.structure.composition.reduced_formula
    labels = " ".join(setup.potentials.get(e, e) for e in setup.elements)
    text = vasp_start(setup, f"{formula}_vasp", ", ".join(names), labels)
    if "lattice" in names:
        folder = names["lattice"]
        text += rf'''
# Lattice scan ------------------------------------------------------------------
scaled() {{  # POSCAR, new a: changes a and b, keeps c
    awk -v new="$2" '
        NR == 2 {{ scale = $1 }}
        NR == 3 {{ old = scale * sqrt($1 * $1 + $2 * $2 + $3 * $3); f = new / old }}
        NR == 3 || NR == 4 {{ printf "%20.14f %20.14f %20.14f\n", $1 * f, $2 * f, $3 * f; next }}
        {{ print }}' "$1"
}}
table={folder}/lattice.dat
echo "# a (A)  energy (eV)  in-plane stress (kB)" > "$table"
for a in {" ".join(f"{a:.3f}" for a in setup.lattice)}; do
    run="{folder}/a_$a"
    mkdir -p "$run"
    [ -e "$run/INCAR" ] || cp {folder}/INCAR {folder}/KPOINTS "$run/"
    scaled POSCAR "$a" > {folder}/start.vasp
    run_vasp "$run" {folder}/start.vasp
    echo "$a $(energy "$run") $(awk '/^  in kB / {{ s = $3 }} END {{ print s }}' "$run/OUTCAR")" >> "$table"
done
cat "$table"
# Minimum of the parabola through the lowest point and its two neighbours
best="$(awk 'BEGIN {{ n = 0 }}
    !/^#/ {{ x[n] = $1; y[n] = $2; if (n == 0 || $2 < y[m]) m = n; n++ }}
    END {{
        if (m == 0 || m == n - 1) exit 1
        p = x[m] - x[m-1]; q = x[m] - x[m+1]; r = y[m] - y[m+1]; s = y[m] - y[m-1]
        printf "%.5f %.3f", x[m] - 0.5 * (p * p * r - q * q * s) / (p * r - q * s), x[m]
    }}' "$table")" || stop "The lowest energy is at the edge of the scan. Add smaller or larger values of a."
read -r a0 nearest <<< "$best"
echo "Equilibrium lattice constant: a = $a0 A" | tee {folder}/result.txt
scaled "{folder}/a_$nearest/CONTCAR" "$a0" > {folder}/equilibrium.vasp
structure={folder}/equilibrium.vasp
'''
    if "relax" in names:
        text += f'\nrun_vasp {names["relax"]} "$structure"\nstructure={names["relax"]}/CONTCAR\n'
    if "static" in names:
        text += f'\nrun_vasp {names["static"]} "$structure"\n'
    for step in ("dos", "bands", "optics"):
        if step not in names:
            continue
        folder, static = names[step], names["static"]
        text += f"\n# {VASP_STEPS[step]}: uses the charge density of the static run\n"
        if step == "optics":
            text += (f'bands="$(awk \'/NBANDS=/ {{ print $NF; exit }}\' {static}/OUTCAR)"\n'
                     f'grep -q "^NBANDS" {folder}/INCAR || echo "NBANDS = $((3 * bands))" >> {folder}/INCAR\n')
        text += (f"finished {folder} || cp {static}/CHGCAR {folder}/CHGCAR\n"
                 f'run_vasp {folder} "$structure"\n')
    return text + '\necho "All steps finished. Copy this folder into data/calculations of the app."\n'


def _noncollinear(setup: Setup) -> bool:
    return any(setup.other.get(tag, "F").strip(". ").upper().startswith("T")
               for tag in ("LSORBIT", "LNONCOLLINEAR"))


def _submit(setup: Setup) -> str:
    return {"SLURM": "   or: sbatch run.sh", "PBS": "   or: qsub run.sh"}.get(setup.scheduler, "")


def _vasp_readme(setup: Setup, names: dict[str, str]) -> str:
    potentials = ", ".join(setup.potentials.get(e, e) for e in setup.elements)
    steps = "\n".join(f"  {folder}: {VASP_STEPS[step]}" for step, folder in names.items())
    notes = "".join(f"\nNOTE: {note}\n" for note in kind_notes(setup))
    return f"""VASP package for {setup.structure.composition.reduced_formula}

Steps
{steps}

1. Copy this folder to the computer that has VASP and your licence.
2. Open run.sh and check VASP, POTCAR_DIR and the lines for your job system.
3. Read every INCAR. Test the convergence of ENCUT and the k-point grid.
4. Start: bash run.sh{_submit(setup)}

POTCAR is licensed by VASP, so it is not included. run.sh joins your own files in the order of
POSCAR: {potentials}. Or put your own POTCAR next to run.sh. Do not share the folder with POTCAR files.
{notes}
run.sh stops at the first step that fails or does not converge. Start it again to continue: finished
steps are not repeated and no OUTCAR is overwritten.

When it has finished, copy the folder (without POTCAR and CHGCAR) into data/calculations of the app.
"""


# Quantum ESPRESSO ----------------------------------------------------------------------


def qe_package(setup: Setup, steps: list[str]) -> dict[str, str]:
    """Return path -> text for all files. Pseudopotentials are not included."""
    steps = [step for step in QE_STEPS if step in steps]
    _check(setup, steps, QE_STEPS)
    if _noncollinear(setup):
        raise ValueError("Spin-orbit coupling and non-collinear spins are not supported here for QE.")
    # The tests are number 00, so the other folders keep their numbers.
    names = {step: f"{number:02d}_{step}" for number, step in enumerate(steps, "converge" not in steps)}
    prefix = setup.structure.composition.reduced_formula
    files = {f"{folder}/pw.in": _pw_input(setup, step) for step, folder in names.items() if step != "converge"}
    if "converge" in names:
        for folder, cutoff, grid in {run[1:] for runs in _tests(setup).values() for run in runs}:
            text = _pw_input(replace(setup, cutoff=cutoff, grid=grid), "scf")
            files[f"{names['converge']}/{folder}/pw.in"] = text.replace("'../", "'../../")
    if "dos" in names:
        shared = f"  prefix = '{prefix}'\n  outdir = '../tmp'\n"
        files[f"{names['dos']}/dos.in"] = f"&DOS\n{shared}  fildos = '{prefix}.dos'\n  DeltaE = 0.01\n/\n"
        files[f"{names['dos']}/projwfc.in"] = (
            f"&PROJWFC\n{shared}  filpdos = '{prefix}'\n  DeltaE = 0.01\n/\n")
    files["run.sh"] = _qe_script(setup, names, prefix)
    files["README.txt"] = _qe_readme(setup, names)
    return files


def _tests(setup: Setup) -> dict[str, list[tuple[float, str, float, tuple]]]:
    """Return table name -> value, folder, cut-off and grid of each test. One setting changes at a time."""
    def folder(cutoff: float, grid: tuple) -> str:
        return f"ecut_{cutoff:g}_k_{'x'.join(map(str, grid))}"

    cutoffs = [c for c in (setup.cutoff + add for add in (-20, -10, 0, 10, 20, 30)) if c >= 15]
    tests = {"cutoff": [(c, folder(c, setup.grid), c, setup.grid) for c in cutoffs]}
    grids = {tuple(max(2, round(n * factor)) if n > 1 else 1 for n in setup.grid)
             for factor in (0.5, 0.75, 1, 1.25, 1.5)}
    if len(grids) > 2:
        tests["kpoints"] = [(math.prod(g), folder(setup.cutoff, g), setup.cutoff, g)
                            for g in sorted(grids, key=math.prod)]
    return tests


def qe_notes(setup: Setup) -> list[str]:
    """Say which settings of the VASP run are not in the files for Quantum ESPRESSO."""
    def value(tag: str) -> str:
        return setup.other.get(tag, "").strip(". ").upper()

    notes = []
    if value("LHFCALC").startswith("T"):
        notes.append("The VASP run uses a hybrid functional. These files do not.")
    if value("METAGGA") not in ("", "NONE", "--"):
        notes.append(f"The VASP run uses the meta-GGA {value('METAGGA')}. These files do not set it.")
    if value("LUSE_VDW").startswith("T"):
        notes.append("The VASP run uses a vdW-DF functional. These files do not.")
    if value("GGA") not in ("", "PE", "--"):
        notes.append(f"The VASP run has GGA = {value('GGA')}. In Quantum ESPRESSO the pseudopotentials "
                     "decide the functional: choose files made for the same one.")
    if value("IVDW") not in ("", "0", "11", "12"):
        notes.append(f"The van der Waals correction IVDW = {value('IVDW')} is not copied. "
                     "Only 11 and 12 (DFT-D3) are.")
    if value("NELECT"):
        notes.append(f"NELECT = {value('NELECT')} is not copied: the cell is neutral here. For a charged "
                     "cell, set tot_charge in every pw.in.")
    if value("NUPDOWN") not in ("", "-1"):
        notes.append(f"NUPDOWN = {value('NUPDOWN')} is not copied. To fix the moment, replace "
                     "starting_magnetization by tot_magnetization in every pw.in.")
    if setup.moments is not None and not any(setup.moments):
        notes.append("All starting moments are zero, so Quantum ESPRESSO will find no magnetism.")
    return notes


def _species(setup: Setup) -> tuple[list[str], dict[str, tuple[str, float]]]:
    """Name one species for each element and starting moment, e.g. Sc1 (up) and Sc2 (down)."""
    moments = setup.moments or [0.0] * len(setup.structure)
    kinds = list(dict.fromkeys(
        (site.specie.symbol, m) for site, m in zip(setup.structure, moments, strict=True)))
    count = {e: sum(kind[0] == e for kind in kinds) for e in setup.elements}
    names, used = {}, dict.fromkeys(setup.elements, 0)
    for element, moment in kinds:
        used[element] += 1
        # QE allows three characters, e.g. Sc1.
        names[element, moment] = f"{element}{used[element]}" if count[element] > 1 else element
    if max(used.values()) > 9:
        raise ValueError("At most nine different starting moments per element are possible.")
    atoms = [names[s.specie.symbol, m] for s, m in zip(setup.structure, moments, strict=True)]
    return atoms, {name: kind for kind, name in names.items()}


def _pw_input(setup: Setup, step: str) -> str:
    from pymatgen.core import Element

    structure, slab = setup.structure, setup.slab
    atoms, species = _species(setup)
    # Vacuum would be closed if the cell could change freely. Only a layer along c has its own setting.
    cell = setup.kind in ("crystal", "layer")
    calculation = {"relax": "vc-relax" if cell else "relax", "dos": "nscf"}.get(step, step)
    lines = [
        "&CONTROL", f"  calculation = '{calculation}'",
        f"  prefix = '{structure.composition.reduced_formula}'", "  outdir = '../tmp'",
        "  pseudo_dir = '../pseudo'",
    ]
    if step in ("relax", "scf"):
        lines += ["  tprnfor = .true.", "  tstress = .true."]
    if step == "relax":
        lines += ["  nstep = 100", "  etot_conv_thr = 1.0d-5", "  forc_conv_thr = 1.0d-4  ! Ry/bohr"]
    lines += [
        "/", "&SYSTEM", "  ibrav = 0", f"  nat = {len(structure)}", f"  ntyp = {len(species)}",
        f"  ecutwfc = {setup.cutoff:g}  ! Ry; use the value advised for your pseudopotentials",
        f"  ecutrho = {setup.cutoff * 8:g}  ! 8x for ultrasoft or PAW; 4x for norm-conserving",
    ]
    if step == "dos" and setup.kind not in ("wire", "molecule"):
        lines.append("  occupations = 'tetrahedra_opt'")
    else:
        # Smearing also gives the empty bands that a gap needs.
        lines += ["  occupations = 'smearing'", f"  smearing = '{'cold' if setup.metal else 'gauss'}'",
                  f"  degauss = {'0.01' if setup.metal else '0.002'}  ! Ry"]
    if setup.moments is not None:
        lines.append("  nspin = 2")
        for number, (name, (_, moment)) in enumerate(species.items(), 1):
            start = max(-0.8, min(0.8, 0.2 * moment))
            lines.append(f"  starting_magnetization({number}) = {start:g}  ! {name}; a first guess")
    if slab:
        lines.append("  assume_isolated = '2D'")
    if setup.other.get("IVDW", "0").strip() in ("11", "12"):
        lines += ["  vdw_corr = 'dft-d3'", f"  dftd3_version = {3 if setup.other['IVDW'].strip() == '11' else 4}",
                  "  dftd3_threebody = .false.  ! VASP has only the pair terms"]
    lines += ["/", "&ELECTRONS", "  conv_thr = 1.0d-9", "  mixing_beta = 0.3", "  electron_maxstep = 200", "/"]
    if step == "relax":
        lines += ["&IONS", "/"]
        if cell:
            lines += ["&CELL", "  press_conv_thr = 0.1",
                      *(["  cell_dofree = '2Dxy'  ! keeps the vacuum"] if slab else []), "/"]
    lines.append("ATOMIC_SPECIES")
    for name, (element, _) in species.items():
        file = setup.potentials.get(element, f"{element}.UPF")
        lines.append(f"  {name}  {float(Element(element).atomic_mass):.4f}  {file}")
    if setup.hubbard:
        lines.append("HUBBARD {ortho-atomic}")
        lines += [f"  U {name}-{shell(element)[1]} {setup.hubbard[element]:g}"
                  for name, (element, _) in species.items() if setup.hubbard.get(element)]
    if step == "bands":
        points = [(name, point, 40 if i < len(part) - 1 else 1)
                  for part in band_path(structure) for i, (name, point) in enumerate(part)]
        lines += ["K_POINTS crystal_b", f"  {len(points)}"]
        lines += [f"  {x:.8f} {y:.8f} {z:.8f} {n}  ! {name}"
                  for name, (x, y, z), n in points]
    else:
        factor = 2 if step == "dos" else 1
        lines += ["K_POINTS automatic",
                  "  " + " ".join(str(n * factor if n > 1 else n) for n in setup.grid) + " 0 0 0"]
    # The structure stays last: run.sh replaces it by the relaxed one.
    lines.append("CELL_PARAMETERS angstrom")
    lines += ["  " + " ".join(f"{x:.10f}" for x in row) for row in cell_vectors(structure)]
    lines.append("ATOMIC_POSITIONS crystal")
    shift = _centre_shift(structure) if slab else 0.0
    for site, name in zip(structure, atoms, strict=True):
        x, y, z = site.frac_coords
        z = (z + shift + 0.5) % 1.0 - 0.5 if slab else z
        lines.append(f"  {name}  {x:.10f} {y:.10f} {z:.10f}")
    return "\n".join(lines) + "\n"


_QE_FUNCTIONS = r'''
for file in "${POTENTIALS[@]}"; do
    [ -s "pseudo/$file" ] || stop "pseudo/$file was not found. Copy your pseudopotentials into pseudo."
done
structure=""  # output file with a relaxed structure

prepare() {  # folder: writes pw.run.in with the newest structure and enough bands
    awk -v final="$structure" -v bands="${2:-}" '
        /^ATOMIC_POSITIONS/ && final != "" { exit }
        /^CELL_PARAMETERS/ && final != "" {
            while ((getline line < final) > 0) {
                if (line ~ /Begin final coordinates/) inside = 1
                if (line ~ /End final coordinates/) inside = 0
                if (inside && line ~ /^CELL_PARAMETERS|^ATOMIC_POSITIONS/) copy = 1
                if (inside && copy) text = text line "\n"
            }
            # Without a change of the cell, the output has only the atoms.
            if (text != "" && text !~ /CELL_PARAMETERS/) {
                print
                for (i = 0; i < 3; i++) { getline; print }
            }
            printf "%s", text
            exit
        }
        { print }
        /^&SYSTEM/ && bands != "" { print "  nbnd = " bands }' "$1/pw.in" > "$1/pw.run.in"
    grep -q "^ATOMIC_POSITIONS" "$1/pw.run.in" || stop "No relaxed structure was found in $structure."
}

run() {  # folder, input, output, program
    if grep -qs "JOB DONE" "$1/$3"; then
        echo "$1/$3: already finished, not repeated"
        return
    fi
    # Nothing is overwritten.
    [ ! -e "$1/$3" ] || stop "$1/$3 is unfinished. Look at it, then move or rename it."
    echo "$1/$3: started $(date)"
    (cd "$1" && $MPI "$4" -in "$2" > "$3" 2>&1) || stop "$4 failed. Read $1/$3."
    grep -q "JOB DONE" "$1/$3" || stop "$4 did not finish. Read $1/$3."
    if [ "$4" = pw.x ]; then
        # The next step replaces this file in tmp, so keep it with its own step.
        cp "tmp/$PREFIX.save/data-file-schema.xml" "$1/"
    fi
}

converged() {
    ! grep -q "convergence NOT achieved" "$1/pw.out" || stop "The scf loop did not converge in $1."
    echo "$1: converged"
}
'''


_TESTS = r'''
# Convergence tests ---------------------------------------------------------------
LIMIT="${LIMIT:-1}"  # meV per atom
failed=""
compare() {  # folder, table, value used in this package, then value:folder of each test
    local folder="$1" table="$2" chosen="$3" pair
    shift 3
    for pair in "$@"; do
        run "$folder/${pair#*:}" pw.in pw.out pw.x
        converged "$folder/${pair#*:}"
    done
    echo "# $table  total energy (eV), ATOMS atoms in the cell" > "$folder/$table.dat"
    for pair in "$@"; do
        awk -v value="${pair%%:*}" '/^!/ { e = $(NF - 1) } END { printf "%s %.8f\n", value, e * 13.605693122994 }' \
            "$folder/${pair#*:}/pw.out" >> "$folder/$table.dat"
    done
    # Converged: this value and all higher ones are within LIMIT of the highest one.
    awk -v limit="$LIMIT" -v chosen="$chosen" -v table="$table" 'BEGIN { n = 0 }
        !/^#/ { x[n] = $1; e[n] = $2; n++ }
        END {
            first = n
            for (i = n - 1; i >= 0; i--) {
                d = 1000 * (e[i] - e[n-1]) / ATOMS
                if ((d < 0 ? -d : d) > limit) break
                first = i
            }
            for (i = 0; i < n; i++)
                printf "%s %s: %.3f meV/atom from the highest\n", table, x[i], 1000 * (e[i] - e[n-1]) / ATOMS
            if (first >= n - 1) { print table ": no tested value is converged"; exit 1 }
            print table ": converged from " x[first] ", this package uses " chosen
            exit !(chosen + 0 >= x[first] + 0)
        }' "$folder/$table.dat" | tee "$folder/$table.txt" || failed="$failed $table"
}
'''


def qe_start(setup: Setup, job: str, title: str) -> str:
    """Return the first part of run.sh: settings to check and the functions prepare and run."""
    prefix = setup.structure.composition.reduced_formula
    files = " ".join(setup.potentials.get(e, f"{e}.UPF") for e in setup.elements)
    return _header(setup, job) + f'''
# {prefix}: {title}. Start: bash run.sh{_submit(setup)}

# ---- Check these lines for your computer ------------------------------------
# module load quantum-espresso
MPI="${{MPI:-mpirun -np {setup.cores}}}"
POTENTIALS=({files})  # files in the folder pseudo
# -----------------------------------------------------------------------------
PREFIX={prefix}
''' + _COMMON + _QE_FUNCTIONS


def _qe_script(setup: Setup, names: dict[str, str], prefix: str) -> str:
    text = qe_start(setup, f"{prefix}_qe", ", ".join(names))
    if "converge" in names:
        text += _TESTS.replace("ATOMS", str(len(setup.structure)))
        chosen = {"cutoff": setup.cutoff, "kpoints": math.prod(setup.grid)}
        for table, runs in _tests(setup).items():
            pairs = " ".join(f"{value:g}:{folder}" for value, folder, *_ in runs)
            text += f"compare {names['converge']} {table} {chosen[table]:g} {pairs}\n"
        if len(names) > 1:
            text += ('[ -z "$failed" ] || stop "The settings of this package are not converged:$failed. '
                     'Make a new package with higher values, or change LIMIT if you need less."\n')
    if "relax" in names:
        folder = names["relax"]
        text += f'''
prepare {folder}
run {folder} pw.run.in pw.out pw.x
converged {folder}
grep -q "bfgs converged" {folder}/pw.out && grep -q "End final coordinates" {folder}/pw.out \\
    || stop "The relaxation did not converge in {folder}."
structure={folder}/pw.out
'''
    if "scf" in names:
        folder = names["scf"]
        text += f'''
prepare {folder}
run {folder} pw.run.in pw.out pw.x
converged {folder}
# More bands than the static run, for the states above the Fermi energy
bands="$(awk '/number of Kohn-Sham states=/ {{ n = $NF }} END {{ print int(1.3 * n) + 4 }}' {folder}/pw.out)"
'''
    for step in ("bands", "dos"):
        if step in names:
            folder = names[step]
            text += f'\nprepare {folder} "$bands"\nrun {folder} pw.run.in pw.out pw.x\n'
            if step == "dos":
                text += f"run {folder} dos.in dos.out dos.x\nrun {folder} projwfc.in projwfc.out projwfc.x\n"
    return text + '\necho "All steps finished. Copy this folder into data/calculations of the app."\n'


def _qe_readme(setup: Setup, names: dict[str, str]) -> str:
    steps = "\n".join(f"  {folder}: {QE_STEPS[step]}" for step, folder in names.items())
    files = ", ".join(setup.potentials.get(e, f"{e}.UPF") for e in setup.elements)
    hubbard = ("""
U: the HUBBARD card needs Quantum ESPRESSO 7.1 or newer. A U value depends on the program, because the
projections differ: the value used in VASP is only a starting point here.
""" if setup.hubbard else "")
    tests = ("""
Convergence tests: 00_converge changes ecutwfc and the k-points one at a time, for the structure of this package.
The cut-off for the density stays 8 times ecutwfc. If your settings are not within 1 meV per atom of the highest
test, run.sh stops before the other steps. Paste cutoff.dat or kpoints.dat into Convergence Analysis > Typed values.
kpoints.dat counts the points of the full grid. The smearing (degauss) is not tested: for a metal, test it too.
""" if "converge" in names else "")
    notes = "".join(f"\nNOTE: {note}" for note in qe_notes(setup) + kind_notes(setup))
    notes = f"{notes}\n" if notes else ""
    return f"""Quantum ESPRESSO package for {setup.structure.composition.reduced_formula}

Steps
{steps}

1. Copy this folder to the computer that has Quantum ESPRESSO.
2. Make a folder pseudo next to run.sh and put your pseudopotentials into it: {files}
   Free, tested sets: https://www.materialscloud.org/sssp and http://www.pseudo-dojo.org
3. Set ecutwfc and ecutrho in every pw.in to the values advised for these files.
4. Check MPI in run.sh and the lines for your job system. Test the convergence.
5. Start: bash run.sh{_submit(setup)}
{hubbard}{tests}{notes}
run.sh stops at the first step that fails or does not converge. Start it again to continue: finished
steps are not repeated and no output is overwritten.

When it has finished, copy the folder (without tmp and pseudo) into data/calculations of the app.
Total energies of VASP and Quantum ESPRESSO cannot be compared with each other.
"""


# ---------------------------------------------------------------------------------------


def to_zip(name: str, files: dict[str, str]) -> bytes:
    """Pack the files in one folder. run.sh is executable and has Linux line ends."""
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, text in files.items():
            info = zipfile.ZipInfo(f"{name}/{path}", (2000, 1, 1, 0, 0, 0))
            info.create_system = 3  # Unix, so that the permission is used
            info.external_attr = (0o100755 if path.endswith(".sh") else 0o100644) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, text.replace("\r\n", "\n"))
    return target.getvalue()


def scan_values(start: float, stop: float, step: float) -> list[float]:
    if step <= 0 or stop <= start:
        raise ValueError("The scan needs a smaller first value and a step above zero.")
    count = math.floor((stop - start) / step + 1e-6) + 1
    if count > 30:
        raise ValueError("The scan has more than 30 values. Use a larger step.")
    return [round(start + i * step, 3) for i in range(count)]
