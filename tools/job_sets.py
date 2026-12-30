"""VASP packages with many runs that belong together, for any compound.

`compounds_package` relaxes several compounds with the same settings. `orders_package` compares magnetic
orders of one compound in one cell. The orders come from the symmetry of the structure, not from a list
of known materials. Nothing is started here.
"""

import itertools
import math
import re
from dataclasses import dataclass, replace

import numpy as np

from tools.job_setup import (
    Setup,
    _header,
    _noncollinear,
    _submit,
    group,
    kind_notes,
    scan_values,
    vasp_package,
)
from tools.structure_analyzer import kpoint_grid, open_axes

MOST_MAGNETIC = 12  # more atoms give too many sign patterns to try them all
MOST_ATOMS = 400
MOST_COMPOUNDS = 30
# Usual high-spin starting moments, a little above the final ones. Everything else starts with 1.
_START = {"V": 3, "Cr": 4, "Mn": 5, "Fe": 4, "Co": 3, "Ni": 2, "Ru": 2, "Os": 2, "Ce": 1, "Pr": 2, "Nd": 3,
          "Pm": 4, "Sm": 5, "Eu": 7, "Gd": 7, "Tb": 6, "Dy": 5, "Ho": 4, "Er": 3, "Tm": 2, "U": 2, "Np": 3,
          "Pu": 5, "Am": 6, "Cm": 7}
_CLOSED = ("Zn", "Cd", "Hg", "Lu", "Yb", "No", "Lr", "Cn")  # full shells
# These describe one compound or its charge, so they cannot be shared.
_OWN = ("NELECT", "NUPDOWN", "LDIPOL", "IDIPOL", "DIPOL", "LMAXMIX", "MAGMOM", "SAXIS")


@dataclass
class Order:
    name: str
    moments: list[float]  # one for each atom of the supercell
    opposite: float | None = None  # share of nearest magnetic neighbours that point the other way


def start_moments(elements: list[str]) -> dict[str, float]:
    """Return a starting moment for each element; 0 for those that usually carry none.

    Elements such as Sc, Ti or La are taken as magnetic only if no stronger one is there.
    """
    from pymatgen.core import Element

    if any(e in _START for e in elements):
        return {e: float(_START.get(e, 0)) for e in elements}
    return {e: 1.0 if Element(e).block in ("d", "f") and e not in _CLOSED else 0.0 for e in elements}


# Magnetic orders -----------------------------------------------------------------------


def suggest_repeats(structure, elements: list[str]) -> tuple[int, int, int]:
    """Return the largest cell of one or two repeats that stays small enough to try all orders."""
    magnetic = sum(site.specie.symbol in elements for site in structure)
    # A copy beyond the vacuum changes nothing.
    choices = [(1,) if empty else (1, 2) for empty in open_axes(structure)]
    best = (1, 1, 1)
    # Short axes are doubled first, because the closest neighbours are there.
    for repeats in itertools.product(*choices):
        size = math.prod(repeats)
        if size * magnetic > 8 or size * len(structure) > 64:
            continue
        length = sum(a for a, n in zip(structure.lattice.abc, repeats, strict=True) if n > 1)
        old = sum(a for a, n in zip(structure.lattice.abc, best, strict=True) if n > 1)
        if (size, -round(length, 3)) > (math.prod(best), -round(old, 3)):
            best = repeats
    return best


def supercell(setup: Setup, repeats: tuple[int, int, int]) -> Setup:
    """Return the repeated cell with matching k-points and electrons. Moments are left out."""
    if min(repeats) < 1 or math.prod(repeats) * len(setup.structure) > MOST_ATOMS:
        raise ValueError(f"The cell must have at most {MOST_ATOMS} atoms.")
    structure = setup.structure.copy()
    structure.make_supercell(repeats)
    other = {name: value for name, value in setup.other.items() if name not in ("NUPDOWN", "MAGMOM")}
    if "NELECT" in other:
        other["NELECT"] = f"{float(other['NELECT'].split()[0]) * math.prod(repeats):g}"
    grid = tuple(math.ceil(n / m) for n, m in zip(setup.grid, repeats, strict=True))
    return group(replace(setup, structure=structure, moments=None, grid=grid, other=other))


def find_orders(structure, sizes: dict[str, float], most: int = 6) -> tuple[list[Order], int]:
    """Return collinear orders that differ by symmetry, simple ones first, and how many were left out.

    `sizes` gives the starting moment of each magnetic element. FM and NM always come first. Among the
    others, an order with few equivalent copies is a simple pattern, such as layers or rows. Groups of
    equivalent atoms may also start at zero, as a middle layer between two opposite ones must.
    """
    from pymatgen.symmetry.analyzer import SpacegroupAnalyzer

    atoms = [i for i, site in enumerate(structure) if sizes.get(site.specie.symbol)]
    if not atoms:
        raise ValueError("Give at least one element a starting moment.")
    if len(atoms) > MOST_MAGNETIC:
        raise ValueError(f"This cell has {len(atoms)} magnetic atoms; at most {MOST_MAGNETIC} are possible. "
                         "Use fewer repeats, the primitive cell, or fewer magnetic elements.")
    size = np.array([abs(sizes[structure[i].specie.symbol]) for i in atoms])
    analyzer = SpacegroupAnalyzer(structure, 0.01)
    data = analyzer.get_symmetry_dataset()
    if data is None:
        raise ValueError("The symmetry of this structure was not found. Check for atoms at the same place.")
    kinds = [int(data.equivalent_atoms[i]) for i in atoms]
    moves = _permutations(structure, atoms, data.rotations, data.translations)
    groups = [[n for n, kind in enumerate(kinds) if kind == k] for k in dict.fromkeys(kinds)]

    found = []
    seen: set[bytes] = set()
    # With many groups, trying every choice of zero groups would take too long.
    zeros = [()] if len(groups) > 3 else [
        z for count in range(len(groups)) for z in itertools.combinations(range(len(groups)), count)]
    for zero in zeros:
        off = {n for g in zero for n in groups[g]}
        free = [n for n in range(len(atoms)) if n not in off]
        for signs in itertools.product((1, -1), repeat=len(free) - 1):
            pattern = np.zeros(len(atoms), dtype=np.int8)
            pattern[free] = (1, *signs)
            if pattern.tobytes() in seen:
                continue
            copies = pattern[moves]
            same = {row.tobytes() for row in np.concatenate([copies, -copies])}
            seen |= same
            net = abs(float(pattern @ size))
            if net < 1e-6:
                kind = "AFM"
            elif len(set(signs)) and min(signs) < 0 and all(len(set(pattern[g])) == 1 for g in groups):
                kind = "FiM"  # whole groups are opposite, and their moments do not cancel
            else:
                continue
            found.append((len(same), len(off), -_opposite(structure, atoms, pattern), kind, pattern))
    found.sort(key=lambda row: (*row[:3], row[3], tuple(-row[4])))
    whole = [0.0] * len(structure)
    up = np.ones(len(atoms), dtype=np.int8)
    orders = [Order("NM", whole), Order("FM", _all(whole, atoms, up * size), 0.0)]
    number = {"AFM": 0, "FiM": 0}
    for _, _, opposite, kind, pattern in found[:max(0, most - 2)]:
        number[kind] += 1
        orders.append(Order(f"{kind}{number[kind]}", _all(whole, atoms, pattern * size), -opposite))
    return orders, max(0, len(found) - max(0, most - 2))


def _all(whole: list[float], atoms: list[int], values) -> list[float]:
    moments = list(whole)
    for atom, value in zip(atoms, values, strict=True):
        moments[atom] = float(value) + 0.0
    return moments


def _permutations(structure, atoms: list[int], rotations, translations) -> np.ndarray:
    """Return, for each symmetry operation, which magnetic atom each one is moved to."""
    places = structure.frac_coords[atoms]
    species = np.array([structure[i].specie.Z for i in atoms])
    rows = set()
    for rotation, shift in zip(rotations, translations, strict=True):
        away = (places @ rotation.T + shift)[:, None, :] - places[None, :, :]
        away -= np.round(away)
        distance = np.linalg.norm(away @ structure.lattice.matrix, axis=2)
        distance[species[:, None] != species[None, :]] = np.inf
        target = distance.argmin(axis=1)
        if distance.min(axis=1).max() < 0.1 and len(set(target)) == len(atoms):
            rows.add(tuple(int(n) for n in target))
    return np.array(sorted(rows))


def _opposite(structure, atoms: list[int], pattern) -> float:
    """Return the share of nearest neighbour pairs with opposite moments."""
    shape = structure.lattice.matrix
    places = structure.frac_coords[atoms]
    steps = np.array(list(itertools.product((-1, 0, 1), repeat=3)))
    away = (places[None, :, None, :] + steps - places[:, None, None, :]) @ shape
    distance = np.linalg.norm(away, axis=3)
    distance[distance < 0.1] = np.inf
    near = (distance < distance.min() + 0.1).sum(axis=2)
    pairs = near[np.outer(pattern, pattern) != 0].sum()
    return float(near[np.outer(pattern, pattern) < 0].sum() / pairs) if pairs else 0.0


def orders_package(setup: Setup, orders: list[Order], change_cell: bool = False) -> dict[str, str]:
    """Return path -> text: one folder for each order, one run.sh and a table. `setup` is the supercell."""
    if _noncollinear(setup):
        raise ValueError("These orders have moments along one axis. Choose a run without spin-orbit coupling "
                         "and non-collinear moments.")
    if len(orders) < 3:
        raise ValueError("Only NM and FM fit into this cell. Use more repeats to compare other orders.")
    files: dict[str, str] = {}
    for order in orders:
        moments = order.moments if any(order.moments) else None
        part = vasp_package(replace(setup, moments=moments), ["relax", "static"])
        relax = part["01_relax/INCAR"]
        if not change_cell:
            relax = relax.replace("ISIF = 3\n", "ISIF = 2\n")
        # Magnetic energies are small, so the electrons are converged further than usual.
        part["01_relax/INCAR"] = relax.replace("EDIFF = 1E-7\n", "EDIFF = 1E-8\n")
        part["02_static/INCAR"] = part["02_static/INCAR"].replace("EDIFF = 1E-7\n", "EDIFF = 1E-8\n")
        del part["README.txt"]
        files |= {f"{order.name}/{path}": text for path, text in part.items()}
    formula, units = setup.structure.composition.get_reduced_formula_and_factor()
    names = [order.name for order in orders]
    files["run.sh"] = _start(setup, f"{formula}_orders", f"{formula}: magnetic orders", names)
    files["summary.sh"] = _ORDERS.replace("@NAMES@", " ".join(names)).replace("@UNITS@", f"{units:g}")
    rows = "\n".join(
        f"  {o.name:6} " + ("no moments" if not any(o.moments) else " ".join(f"{m:g}" for m in o.moments))
        for o in orders)
    files["README.txt"] = f"""Magnetic orders of {formula} (VASP)

Starting moments, in the order of POSCAR ({" ".join(setup.structure.formula.split())}):
{rows}

All orders have the same cell, k-points and settings, so their energies can be compared.
{"Cell and atoms are relaxed" if change_cell else "The atoms are relaxed and the cell is kept"} in each order. \
A static run then gives energy and moments.

1. Start from a structure that is relaxed with the same settings.
2. Check VASP, POTCAR_DIR and the lines of your job system in run.sh.
3. bash run.sh          One order only: bash run.sh {names[1]}
   Start it again to continue. Finished runs are not repeated.
4. Table: bash summary.sh

How to read the table
  dE     energy above the lowest order, in meV for one {formula}
  state  kept     the moments still have the order they started with
         NM       all moments vanished
         CHANGED  another order was reached: do not use this energy for the order in its name
  Moments count as vanished below 0.02. Look at OUTCAR if they are close to that.
  Differences below about 1 meV are not safe. Repeat the closest orders with more k-points in all of them.

Limits
  The orders come from the symmetry of the structure. The simple ones were taken first, but the lowest one can
  still be missing: patterns that need a larger cell, spirals and tilted moments are not included.
  The energies depend on U. Use the U of your other runs.
  If the lowest order is not the one used for the lattice constants, relax the cell again in that order.
"""
    return files


# Several compounds ---------------------------------------------------------------------


def same_settings(setups: list[Setup]) -> tuple[dict[str, str], list[str]]:
    """Return the INCAR tags that all runs share, and the names of tags that differ and are left out."""
    tags = [{k: v for k, v in s.other.items() if k not in _OWN} for s in setups]
    names = sorted({name for each in tags for name in each})
    shared = {n: tags[0][n] for n in names if all(_same(each.get(n), tags[0].get(n)) for each in tags)}
    return shared, [name for name in names if name not in shared]


def _same(one: str | None, two: str | None) -> bool:
    return one is not None and two is not None and one.strip(". ").upper() == two.strip(". ").upper()


def compounds_package(setups: list[Setup], cutoff: float, spacing: float, metal: bool, spin: bool,
                      hubbard: dict[str, float], potentials: dict[str, str],
                      other: dict[str, str]) -> dict[str, str]:
    """Return path -> text: one folder for each compound, one run.sh and a table.

    A layer gets a lattice scan, because VASP would close its vacuum. A crystal is relaxed as a whole.
    """
    if len(setups) < 2:
        raise ValueError("Choose at least two compounds.")
    if len(setups) > MOST_COMPOUNDS:
        raise ValueError(f"At most {MOST_COMPOUNDS} compounds are possible.")
    files: dict[str, str] = {}
    rows, names = [], []
    for found in setups:
        found = group(found)
        moments = None
        if spin:
            sizes = start_moments(found.elements)
            moments = found.moments if any(found.moments or []) else [
                sizes[site.specie.symbol] for site in found.structure]
        a = found.structure.lattice.a
        setup = replace(
            found, cutoff=cutoff, grid=kpoint_grid(found.structure, spacing), metal=metal, moments=moments,
            hubbard={e: hubbard[e] for e in found.elements if hubbard.get(e)},
            potentials={e: potentials.get(e, e) for e in found.elements}, other=dict(other),
            lattice=scan_values(round(0.96 * a, 3), round(1.04 * a + 0.001, 3), round(0.01 * a, 3)),
        )
        formula = found.structure.composition.reduced_formula
        # Two forms of one compound get their own folders.
        count = sum(re.sub(r"_\d+$", "", n) == formula for n in names)
        name = f"{formula}_{count + 1}" if count else formula
        names.append(name)
        steps = ["lattice", "relax", "static"] if setup.slab else ["relax", "static"]
        files |= {f"{name}/{path}": text for path, text in vasp_package(setup, steps).items()}
        rows.append(f"  {name:16} {setup.kind:12} {len(found.structure):4} atoms   "
                    f"k-points {' x '.join(map(str, setup.grid))}")
    files["run.sh"] = _start(replace(setups[0], other=dict(other)), "compounds",
                             "several compounds with the same settings", names)
    notes = "".join(f"  {name}: {note}\n" for name, found in zip(names, setups, strict=True)
                    for note in kind_notes(found))
    files["summary.sh"] = _COMPOUNDS.replace("@NAMES@", " ".join(names))
    files["README.txt"] = f"""Several compounds with the same settings (VASP)

{chr(10).join(rows)}

The same for all: ENCUT {cutoff:g} eV, k-point spacing {spacing:g} 1/A, smearing, convergence limits, potentials
and U of each element. Do not change them in one folder only.
  layer:   scan of the lattice constant with fixed cell height, then relaxation and static run
  crystal: cell and atoms are relaxed, then a static run
  others:  only the atoms are relaxed, because the cell has vacuum

1. Test ENCUT and the k-points for the most demanding compound first, and use its values for all.
2. Check VASP, POTCAR_DIR and the lines of your job system in run.sh.
3. Test one small compound: bash run.sh {names[0]}
4. All: bash run.sh      Start it again to continue. Finished runs are not repeated.
5. Table: bash summary.sh

What to check
  Pressure (crystals): it should be close to 0 kB. If not, the cell changed much during the relaxation: start again
    from 01_relax/CONTCAR, or use a larger ENCUT. With vacuum in the cell, the value has no meaning.
  Moments: only one starting order is used. Compare magnetic orders with the tab Magnetic orders.
  Energies: compare total energies only between forms of the same compound. Use formation energies otherwise.
{notes}"""
    return files


# Scripts -------------------------------------------------------------------------------


def _start(setup: Setup, job: str, title: str, names: list[str]) -> str:
    return _header(setup, job) + f'''
# {title}. Start: bash run.sh{_submit(setup)}
# Some folders only: bash run.sh {names[0]}     Start it again to continue: finished runs are not repeated.

# ---- Check these lines for your computer ------------------------------------
# module load vasp
export VASP="${{VASP:-mpirun -np {setup.cores} {"vasp_ncl" if _noncollinear(setup) else "vasp_std"}}}"
export POTCAR_DIR="${{POTCAR_DIR:-$HOME/potpaw_PBE}}"  # has one folder for each potential
# -----------------------------------------------------------------------------
{_FOLDER}
[ $# -gt 0 ] || set -- {" ".join(names)}
failed=""
for name in "$@"; do
    [ -f "$name/run.sh" ] || {{ echo "There is no folder $name." >&2; exit 1; }}
    echo "===== $name"
    # One folder that stops does not stop the others.
    bash "$name/run.sh" || failed="$failed $name"
done
bash summary.sh
[ -z "$failed" ] || {{ echo "Not finished:$failed. Read the messages above." >&2; exit 1; }}
'''


_FOLDER = r'''export LC_ALL=C
cd "$(dirname "${BASH_SOURCE[0]}")"
# A job system runs a copy of this script elsewhere, so go back to the folder of the package.
[ -f summary.sh ] || cd "${SLURM_SUBMIT_DIR:-${PBS_O_WORKDIR:-.}}"
[ -f summary.sh ] || { echo "Start the job in the folder that has summary.sh." >&2; exit 1; }
# The folders have their own run.sh, which must not go back to this one.
unset SLURM_SUBMIT_DIR PBS_O_WORKDIR
'''

_COMPOUNDS = "#!/bin/bash\n# Table of the finished compounds. Start: bash summary.sh\n" + _FOLDER + r'''
{
printf "%-18s %9s %9s %9s %11s %14s %9s %13s\n" name "a (A)" "b (A)" "c (A)" "V (A^3)" "E (eV/atom)" moment "pressure(kB)"
for name in @NAMES@; do
    run="$(ls -d "$name"/*_static)"
    if ! grep -qs "General timing and accounting" "$run/OUTCAR"; then
        printf "%-18s not finished\n" "$name"
        continue
    fi
    cell="$(awk 'NR == 2 { s = $1 }
        NR > 2 && NR < 6 { for (i = 1; i < 4; i++) v[NR-3, i] = $i }
        NR == 7 { for (i = 1; i <= NF; i++) n += $i }
        END {
            d = v[0,1] * (v[1,2] * v[2,3] - v[1,3] * v[2,2]) - v[0,2] * (v[1,1] * v[2,3] - v[1,3] * v[2,1]) \
                + v[0,3] * (v[1,1] * v[2,2] - v[1,2] * v[2,1])
            if (d < 0) d = -d
            for (k = 0; k < 3; k++) printf "%.4f ", s * sqrt(v[k,1]^2 + v[k,2]^2 + v[k,3]^2)
            printf "%.3f %d", d * s^3, n
        }' "$run/POSCAR")"
    read -r a b c volume atoms <<< "$cell"
    rest="$(awk -v n="$atoms" '/energy  without entropy=/ { e = $NF }
        /number of electron/ && /magnetization/ { m = $NF }
        /external pressure/ { p = $4 }
        END { printf "%.6f %s %s", e / n, (m == "" ? "-" : m), (p == "" ? "-" : p) }' "$run/OUTCAR")"
    read -r energy moment pressure <<< "$rest"
    printf "%-18s %9s %9s %9s %11s %14s %9s %13s\n" \
        "$name" "$a" "$b" "$c" "$volume" "$energy" "$moment" "$pressure"
done
} | tee summary.txt
echo "Written to summary.txt."
'''

_ORDERS = "#!/bin/bash\n# Energies and final moments of the orders. Start: bash summary.sh\n" + _FOLDER + r'''
{
printf "%-7s %14s %10s  %-8s %s\n" order "E (eV/f.u.)" "dE (meV)" state "final moments of the magnetic atoms"
for order in @NAMES@; do
    run="$order/02_static"
    if ! grep -qs "General timing and accounting" "$run/OUTCAR"; then
        echo "$order - not_finished"
        continue
    fi
    awk -v order="$order" -v units=@UNITS@ '
        FNR == NR { if ($1 == "MAGMOM") for (i = 3; i <= NF; i++) start[i - 2] = $i; next }
        /energy  without entropy=/ { e = $NF }
        /magnetization \(x\)/ { inside = 1 }
        inside && $1 ~ /^[0-9]+$/ && NF >= 5 { m[$1] = $NF; if ($1 > last) last = $1 }
        inside && $1 == "tot" { inside = 0 }
        END {
            same = opposite = 1
            for (i = 1; i <= last; i++) {
                size = m[i] < 0 ? -m[i] : m[i]
                if (size > big) big = size
                if (start[i] + 0 != 0) {
                    if (m[i] * start[i] <= 0 || size < 0.02) same = 0
                    if (m[i] * start[i] >= 0 || size < 0.02) opposite = 0
                }
            }
            state = big < 0.02 ? "NM" : (same || opposite ? "kept" : "CHANGED")
            if (last == 0 && order != "NM") state = "unknown"
            printf "%s %.8f %s", order, e / units, state
            for (i = 1; i <= last; i++) if (start[i] + 0 != 0 || m[i] >= 0.1 || m[i] <= -0.1) printf " %.2f", m[i]
            printf "\n"
        }' "$run/INCAR" "$run/OUTCAR"
done | awk '{ line[NR] = $0; if ($2 != "-" && (low == "" || $2 + 0 < low)) low = $2 + 0 }
    END {
        for (i = 1; i <= NR; i++) {
            n = split(line[i], w, " ")
            if (w[2] == "-") { printf "%-7s not finished\n", w[1]; continue }
            text = ""
            for (k = 4; k <= n; k++) text = text sprintf("%7s", w[k])
            printf "%-7s %14.6f %10.2f  %-8s%s\n", w[1], w[2], 1000 * (w[2] - low), w[3], text
        }
    }'
} | tee summary.txt
echo "Written to summary.txt."
'''
