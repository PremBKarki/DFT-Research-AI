"""Convergence of energy and force with ENCUT or the k-point grid."""

import math
from dataclasses import dataclass

from tools.energies import Total, compare_settings
from tools.findings import Finding, good, problem, warning


@dataclass
class Series:
    parameter: str  # axis title
    values: list[float]
    labels: list[str]
    energies: list[float]  # eV per atom
    forces: list[float | None]  # largest force, eV/angstrom
    findings: list[Finding]

    @property
    def differences(self) -> list[float]:
        """Energy relative to the most accurate run, meV per atom."""
        return [1000 * (energy - self.energies[-1]) for energy in self.energies]


def from_runs(runs: list[Total]) -> Series:
    """Find out which setting was changed, and sort the runs by it."""
    if len(runs) < 3:
        raise ValueError("Select at least three calculations.")
    if len({run.formula for run in runs}) > 1:
        raise ValueError("The calculations have different compositions.")
    cutoffs = {run.settings.get("ENCUT (eV)") for run in runs}
    grids = {run.grid or run.kpoints for run in runs}
    if None in cutoffs:
        raise ValueError("ENCUT is missing in one of the files.")
    if len(cutoffs) > 1 and len(grids) > 1:
        raise ValueError("Both ENCUT and the k-points change. Change only one at a time.")
    findings = compare_settings(runs, skip=("ENCUT (eV)",))
    findings = [f for f in findings if f.level != "good"]
    if len(cutoffs) > 1:
        name = "ENCUT (eV)"
        keys = {run.name: run.settings["ENCUT (eV)"] for run in runs}
        labels = {run.name: f"{keys[run.name]:g} eV" for run in runs}
    elif len(grids) > 1:
        whole = all(run.grid for run in runs)
        name = "k-points in the full grid" if whole else "Irreducible k-points"
        keys = {run.name: math.prod(run.grid) if whole else run.kpoints for run in runs}
        labels = {
            run.name: " × ".join(map(str, run.grid)) if whole else str(run.kpoints) for run in runs
        }
        if not whole:
            findings.append(warning("The grid is not known for every run. Add KPOINTS to each "
                                    "folder."))
    else:
        raise ValueError("ENCUT and the k-points are the same in all runs.")
    if len(set(keys.values())) < len(runs):
        raise ValueError(f"Two calculations have the same value of: {name}.")
    ordered = sorted(runs, key=lambda run: keys[run.name])
    return Series(
        name,
        [float(keys[run.name]) for run in ordered],
        [labels[run.name] for run in ordered],
        [run.energy / run.atoms for run in ordered],
        [run.max_force for run in ordered],
        findings,
    )


def from_text(text: str, parameter: str, atoms: int) -> Series:
    """Read lines with the setting and the total energy in eV."""
    rows = []
    for line in text.strip().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            value, energy = map(float, line.replace(",", " ").split())
        except ValueError as error:
            raise ValueError(f'"{line.strip()}": write the setting and the energy, e.g. '
                             "520 -65.123") from error
        rows.append((value, energy / atoms))
    rows.sort()
    if len({value for value, _ in rows}) < 3 or len({v for v, _ in rows}) < len(rows):
        raise ValueError("Enter at least three different settings, each one once.")
    values, energies = map(list, zip(*rows, strict=True))
    return Series(parameter, values, [f"{v:g}" for v in values], energies, [None] * len(rows), [])


def first_converged(changes: list[float | None], limit: float) -> int | None:
    """Index of the first run from which all later ones stay within the limit.

    The last run is the reference, so on its own it proves nothing.
    """
    if any(change is None for change in changes):
        return None
    start = len(changes)
    while start and abs(changes[start - 1]) <= limit:
        start -= 1
    return start if start < len(changes) - 1 else None


def assess(series: Series, energy_limit: float, force_limit: float) -> list[Finding]:
    found = list(series.findings)
    place = first_converged(series.differences, energy_limit)
    if place is None:
        found.append(problem(f"The energy is not converged within {energy_limit:g} meV per atom. "
                             "Add runs with a higher setting."))
    else:
        found.append(good(f"Energy: converged within {energy_limit:g} meV per atom from "
                          f"{series.labels[place]}."))
        if place == len(series.values) - 2:
            found.append(warning("Only the last two runs agree. One more run would make this "
                                 "conclusion safer."))
    forces = series.forces
    if None not in forces and max(forces) > 1e-4:
        place = first_converged([f - forces[-1] for f in forces], force_limit)
        if place is None:
            found.append(problem(f"The largest force is not converged within {force_limit:g} eV/Å."))
        else:
            found.append(good(f"Largest force: converged within {force_limit:g} eV/Å from "
                              f"{series.labels[place]}."))
    found.append(warning("Total energies converge more slowly than energy differences. Elastic "
                         "constants, phonons and magnetic energies may need tighter settings."))
    return found
