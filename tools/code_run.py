"""One result type for the ABINIT, GPAW, CP2K and WIEN2k readers, and its checks.

Each code has its own reader, because formats, units and energy definitions differ.
"""

import math
import re
from dataclasses import dataclass, field

from tools.findings import Finding, good, problem, warning
from tools.structure_analyzer import kpoint_grid, layer

HARTREE = 27.211386245988  # eV (CODATA 2018)
RYDBERG = HARTREE / 2
BOHR = 0.529177210903  # angstrom (CODATA 2018)

NUMBER = r"([-+]?\d+\.?\d*(?:[EeDd][-+]?\d+)?)"


@dataclass
class CodeRun:
    """Values from an output file. None means that the file does not state the value."""

    code: str
    version: str | None = None
    finished: bool | None = None  # None: the code does not mark the end of a run
    atoms: int | None = None
    energies: list[float] = field(default_factory=list)  # eV, one for each converged step
    scf_converged: bool | None = None  # last scf loop
    relaxed: bool | None = None  # None if atoms were not relaxed
    fermi: float | None = None  # eV
    gap: float | None = None  # eV, as printed by the code
    metal: bool | None = None  # as stated by the code
    max_force: float | None = None  # eV/angstrom
    pressure: float | None = None  # GPa
    magnetization: float | None = None  # Bohr magneton per cell
    error: str | None = None
    steps: list[dict] = field(default_factory=list)  # data sets or iterations
    notes: list[Finding] = field(default_factory=list)  # checks that only this code needs


def number(text: str) -> float:
    return float(re.sub("[Dd]", "e", text))


def last(pattern: str, text: str) -> float | None:
    """Return the last number that a pattern finds."""
    found = None
    for match in re.finditer(pattern, text, re.M):
        found = match
    return number(found[1]) if found else None


def assess(run: CodeRun) -> list[Finding]:
    found = []
    if run.error:
        found.append(problem(f"{run.code} stopped with an error: {run.error}"))
    if run.finished is False:
        found.append(problem("The calculation did not finish, or is still running."))
    elif run.finished is None:
        found.append(warning(f"{run.code} does not mark the end of a run in this file, so check "
                             "that the job is complete."))
    if run.scf_converged is False:
        found.append(problem("The last scf loop did not converge, so its energy is not reliable."))
    elif run.scf_converged:
        found.append(good("The last scf loop converged."))
    elif run.energies:
        found.append(warning("The file does not state whether the last scf loop converged."))
    if not run.energies:
        found.append(problem("The file contains no total energy."))
    if run.relaxed is False:
        found.append(problem("The relaxation did not converge. Continue from the last positions."))
    elif run.relaxed:
        found.append(good("The relaxation converged."))
    if run.pressure is not None and abs(run.pressure) > 10:
        found.append(warning(f"The pressure is {run.pressure:.0f} GPa. Unless you intended this, "
                             "the cell is far from its equilibrium size."))
    return found + run.notes


def is_slab(structure) -> bool:
    return layer(structure)[1] is not None


def odd_grid(structure, spacing: float) -> tuple[int, ...]:
    """A grid for codes whose Monkhorst-Pack grids contain gamma only if they are odd."""
    return tuple(n + 1 - n % 2 for n in kpoint_grid(structure, spacing))


def elements(structure) -> list[str]:
    if not structure.is_ordered:
        raise ValueError("Sites with partial occupation cannot be used in a DFT calculation.")
    return list(dict.fromkeys(site.specie.symbol for site in structure))


def longest(vectors: list[list[float]]) -> float | None:
    return max((math.hypot(*vector) for vector in vectors), default=None)
