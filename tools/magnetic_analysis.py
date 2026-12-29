"""Magnetic moments from OUTCAR, and comparison of magnetic configurations."""

import re
from dataclasses import dataclass, field, replace
from functools import reduce
from math import gcd, hypot
from pathlib import Path

from tools.energies import Total, compare_settings
from tools.findings import Finding, good, problem, warning
from tools.vasp_reader import _number, read_outcar

MAGNETIC = 0.1  # Bohr magneton; smaller atomic moments are treated as induced or noise


@dataclass
class Moments:
    composition: dict[str, int]
    elements: list[str]  # one per atom
    atoms: list[list[float]]  # per atom: [m] or [mx, my, mz]
    orbitals: list[dict[str, float]]  # per atom, collinear runs only
    total: list[float] | None  # whole cell, from the charge density
    energy: float | None  # eV per cell, sigma -> 0
    settings: dict = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)
    without_spin: bool = False  # ISPIN = 1: every moment is zero by construction

    @property
    def units(self) -> int:
        """Formula units in the cell."""
        return reduce(gcd, self.composition.values())

    @property
    def formula(self) -> str:
        return "".join(
            f"{name}{count // self.units if count > self.units else ''}"
            for name, count in self.composition.items()
        )

    @property
    def atom_sum(self) -> list[float]:
        return [sum(values) for values in zip(*self.atoms, strict=True)]

    @property
    def order(self) -> str:
        """Describe the pattern of the moments that the calculation ended with."""
        if self.without_spin:
            return "Non-magnetic (calculated without spin)"
        if len(self.atoms[0]) == 3:
            large = any(hypot(*moment) > MAGNETIC for moment in self.atoms)
            return "Non-collinear calculation" if large else "Non-magnetic"
        large = [moment[0] for moment in self.atoms if abs(moment[0]) > MAGNETIC]
        if not large:
            small = self.total is not None and abs(self.total[0]) > MAGNETIC
            return "Weakly magnetic or itinerant" if small else "Non-magnetic"
        if all(m > 0 for m in large) or all(m < 0 for m in large):
            return "Ferromagnetic"
        net = self.total[0] if self.total else sum(large)
        if abs(net) < 0.02 * sum(map(abs, large)):
            return "Antiferromagnetic (moments cancel)"
        return "Ferrimagnetic (opposite moments, not cancelled)"


def read_moments(folder: Path, allow_no_spin: bool = False) -> Moments:
    """Read the last moments in OUTCAR.

    With `allow_no_spin`, a run with ISPIN = 1 is accepted as a non-magnetic reference.
    """
    path = folder / "OUTCAR"
    if not path.is_file():
        raise ValueError("OUTCAR is needed for magnetic moments.")
    run = read_outcar(path)
    names: list[str] = []
    counts: list[int] = []
    tables: dict[str, list[list[float]]] = {}
    columns: list[str] = []
    total = None
    noncollinear = False
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if "VRHFIN =" in line:
                names.append(line.split("=")[1].split(":")[0].strip())
            elif "ions per type =" in line and not counts:
                counts = [int(word) for word in line.split("=")[1].split()]
            elif re.search(r"LNONCOLLINEAR\s*=\s*T", line):
                noncollinear = True
            elif "number of electron " in line and "magnetization" in line:
                values = [_number(word) for word in line.split("magnetization")[1].split()]
                total = values if values and None not in values else None
            elif match := re.match(r"\s*magnetization \(([xyz])\)", line):
                columns, tables[match[1]] = _read_table(lines)
    without_spin = run.parameters.get("ISPIN") == 1 and not noncollinear and not tables
    if without_spin and allow_no_spin:
        columns, tables, total = ["tot"], {"x": [[0.0]] * sum(counts)}, [0.0]
    if not tables:
        raise ValueError("OUTCAR has no atomic moments. Use ISPIN = 2 (or spin-orbit coupling) "
                         "and LORBIT = 11.")
    if len(names) != len(counts):
        raise ValueError("The elements in OUTCAR could not be read.")
    elements = [n for n, count in zip(names, counts, strict=True) for _ in range(count)]
    axes = [tables[axis] for axis in ("xyz" if noncollinear else "x") if axis in tables]
    if any(len(table) != len(elements) for table in axes) or len(axes) not in (1, 3):
        raise ValueError("The table of moments in OUTCAR is incomplete.")
    composition: dict[str, int] = {}
    for element in elements:
        composition[element] = composition.get(element, 0) + 1
    moments = Moments(
        composition,
        elements,
        [[table[i][-1] for table in axes] for i in range(len(elements))],
        []
        if noncollinear
        else [dict(zip(columns, row, strict=False)) for row in axes[0]],
        total if total and len(total) == len(axes) else None,
        run.energy,
        {"VASP": run.version, **run.parameters},
        without_spin=without_spin,
    )
    moments.findings = _assess(moments, run)
    return moments


def _read_table(lines) -> tuple[list[str], list[list[float]]]:
    """Read one table; the iterator stands just after its title."""
    columns: list[str] = []
    rows: list[list[float]] = []
    dashes = 0
    for line in lines:
        if line.startswith("# of ion"):
            columns = line.split()[3:]
        elif line.lstrip().startswith("---"):
            dashes += 1
            if dashes == 2:
                break
        elif dashes:
            values = [_number(word) for word in line.split()[1:]]
            if not values or None in values:
                break
            rows.append(values)
            if line.split()[0] == "tot":  # single atoms have no second dashed line
                rows.pop()
                break
    return columns, rows


def _assess(moments: Moments, run) -> list[Finding]:
    found = []
    if run.finished is False:
        found.append(problem("The calculation did not finish."))
    if run.electronic_converged is False:
        found.append(problem("The last electronic loop did not converge, so the moments are not "
                             "reliable."))
    found.append(good(f"Final pattern: {moments.order}."))
    if moments.total and len(moments.total) == 1:
        rest = moments.total[0] - moments.atom_sum[0]
        if abs(rest) > max(0.1, 0.1 * abs(moments.total[0])):
            found.append(warning(f"{rest:.2f} μB lies outside the spheres around the atoms. Use "
                                 "the total moment for the cell."))
    found.append(warning("One calculation shows one possible state. Compare the energies of several "
                         "starting patterns to find the ground state."))
    return found


def compare(
    runs: dict[str, Moments], totals: list[Total]
) -> tuple[list[dict], list[Finding]]:
    """Rank configurations by energy per formula unit. `totals` are the same runs, with settings."""
    if len(runs) < 2:
        raise ValueError("Select at least two calculations.")
    if len({run.formula for run in runs.values()}) > 1:
        raise ValueError("The calculations have different compositions.")
    if missing := [name for name, run in runs.items() if run.energy is None]:
        raise ValueError(f"No total energy was found in: {', '.join(missing)}.")
    energies = {name: run.energy / run.units for name, run in runs.items()}
    lowest = min(energies.values())
    rows = [
        {
            "calculation": name,
            "pattern": runs[name].order,
            "energy_per_fu": energies[name],
            "relative_mev_per_fu": 1000 * (energies[name] - lowest),
            "moment_per_fu": runs[name].total[0] / runs[name].units
            if runs[name].total and len(runs[name].total) == 1
            else None,
        }
        for name in sorted(energies, key=energies.get)
    ]
    # Unfinished runs are reported below, together with other reasons.
    found = compare_settings([replace(total, problems=[]) for total in totals],
                             skip=("ISMEAR", "SIGMA"))  # stricter below
    found += _compare_grids(totals)
    for tag in ("ISMEAR", "SIGMA"):
        if len({run.settings.get(tag) for run in runs.values()}) > 1:
            found.append(problem(f"{tag} differs between the calculations, so their energies cannot "
                                 "be compared."))
    if any(any(total.hubbard.values()) for total in totals):
        found.append(warning("With DFT + U, a run can stop in a state that is not the lowest one for the "
                             "same magnetic order. The error can be larger than the difference between "
                             "the orders. Start each order several times, for example with a slowly "
                             "rising U or other starting moments, and keep the lowest energy."))
    bad = [n for n, r in runs.items() if any(f.level == "problem" for f in r.findings)]
    if bad:
        found.append(problem(f"Not finished or not converged: {', '.join(bad)}."))
    if reference := [name for name, run in runs.items() if run.without_spin]:
        found.append(good(f"Calculated without spin (ISPIN = 1), so used as the non-magnetic "
                          f"reference: {', '.join(reference)}."))
    if len({row["pattern"] for row in rows}) < len(rows):
        found.append(warning("Some calculations ended in the same kind of pattern. A start can "
                             "change during the run, so compare the atomic moments."))
    if rows[1]["relative_mev_per_fu"] < 1:
        found.append(warning("The two lowest differ by less than 1 meV per formula unit. That "
                             "needs very tight convergence, and k-point grids of equal density."))
    found.append(good(f"Lowest energy of the selected calculations: {rows[0]['calculation']} "
                      f"({rows[0]['pattern']})."))
    return rows, found


def _compare_grids(totals: list[Total]) -> list[Finding]:
    if any(total.grid is None for total in totals):
        return [warning("The k-point grid is not known for every run, so it was not compared. Add "
                        "KPOINTS to each folder.")]
    if len({total.atoms for total in totals}) > 1:
        return [warning("The cells have different sizes. Check that the k-point grids have the same "
                        "density.")]
    if len(grids := {total.grid: total.name for total in reversed(totals)}) > 1:
        listed = "; ".join(f"{name}: {' × '.join(map(str, grid))}" for grid, name in grids.items())
        if len({tuple(sorted(grid)) for grid in grids}) == 1:
            return [warning(f"The k-point grids have the same numbers in another order ({listed}). That "
                            "is right only if the cells are turned in the same way.")]
        return [problem(f"The k-point grid differs ({listed}). Small energy differences are then "
                        "not reliable.")]
    return []
