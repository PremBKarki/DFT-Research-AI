"""Read Quantum ESPRESSO pw.x output and prepare input templates."""

import math
import re
from dataclasses import dataclass, field

import numpy as np

from tools.findings import Finding, good, problem, warning
from tools.structure_analyzer import kpoint_grid, layer

RYDBERG = 13.605693122994  # eV (CODATA 2018)
BOHR = 0.529177210903  # angstrom (CODATA 2018)

_NUMBER = r"([-+]?\d+\.?\d*(?:[EeDd][-+]?\d+)?)"


@dataclass
class QeRun:
    """Values from a pw.x output. None means that the file does not state the value."""

    version: str | None = None
    finished: bool = False
    atoms: int | None = None
    cutoff: float | None = None  # Ry
    energies: list[float] = field(default_factory=list)  # eV
    iterations: list[int] = field(default_factory=list)
    scf_converged: bool | None = None  # last scf loop
    relaxed: bool | None = None  # None if atoms were not relaxed
    fermi: float | None = None  # eV
    gap: float | None = None  # eV, between the printed highest and lowest levels
    total_force: float | None = None  # Ry/bohr
    pressure: float | None = None  # kbar
    magnetization: float | None = None  # Bohr magneton per cell
    error: str | None = None


def read_output(text: str) -> QeRun:
    if "Program PWSCF" not in text:
        raise ValueError("This is not an output file of pw.x.")
    run = QeRun(finished="JOB DONE." in text)

    def last(pattern: str) -> float | None:
        values = re.findall(pattern, text)
        return float(re.sub("[Dd]", "e", values[-1])) if values else None

    if match := re.search(r"Program PWSCF (v\.\S+)", text):
        run.version = match[1]
    atoms = last(r"number of atoms/cell\s*=\s*(\d+)")
    run.atoms = int(atoms) if atoms else None
    run.cutoff = last(rf"kinetic-energy cutoff\s*=\s*{_NUMBER}")
    # "!" marks each converged energy; "!!" the final one of a hybrid functional.
    run.energies = [
        float(value) * RYDBERG
        for value in re.findall(rf"^!+\s+total energy\s*=\s*{_NUMBER} Ry", text, re.M)
    ]
    run.iterations = [
        int(n) for n in re.findall(r"convergence has been achieved in\s+(\d+) iterations", text)
    ]
    reached = text.rfind("convergence has been achieved in")
    failed = text.rfind("convergence NOT achieved")
    if max(reached, failed) >= 0:
        run.scf_converged = reached > failed
    if "BFGS Geometry Optimization" in text:
        # "End of BFGS Geometry Optimization" is also printed after a failure.
        run.relaxed = "bfgs converged in" in text
    run.fermi = last(rf"the Fermi energy is\s+{_NUMBER} ev")
    if levels := re.findall(
        rf"highest occupied, lowest unoccupied level \(ev\):\s+{_NUMBER}\s+{_NUMBER}", text
    ):
        run.gap = float(levels[-1][1]) - float(levels[-1][0])
    run.total_force = last(rf"Total force =\s+{_NUMBER}")
    run.pressure = last(rf"P=\s*{_NUMBER}")
    run.magnetization = last(rf"total magnetization\s*=\s*{_NUMBER} Bohr mag/cell")
    if match := re.search(r"Error in routine\s+(.+?)\s*:?\s*\n\s*(.+)", text):
        run.error = f"{match[1].strip()}: {match[2].strip()}"
    return run


def assess(run: QeRun) -> list[Finding]:
    found = []
    if run.error:
        found.append(problem(f"Quantum ESPRESSO stopped with an error. {run.error}"))
    if not run.finished:
        found.append(problem("The calculation did not finish, or is still running."))
    if run.scf_converged is False:
        found.append(problem("The last scf loop did not converge, so its energy is not "
                             "reliable. Try a smaller mixing_beta or more steps."))
    elif run.scf_converged:
        found.append(good("The last scf loop converged."))
    if run.relaxed is False:
        found.append(problem("The relaxation did not converge. Continue from the last "
                             "positions."))
    elif run.relaxed:
        found.append(good("The relaxation converged."))
    if run.pressure is not None and abs(run.pressure) > 100:
        found.append(warning(f"The pressure is {run.pressure:.0f} kbar. Unless you intended "
                             "this, the cell is far from its equilibrium size."))
    return found


def make_input(structure, kind: str, ecutwfc: int, spacing: float, spin: bool, metal: bool) -> str:
    """Return a pw.x input template. `kind` is scf, relax or vc-relax."""
    if kind not in ("scf", "relax", "vc-relax"):
        raise ValueError(f"Unknown calculation: {kind}")
    slab = layer(structure)[1] is not None
    lattice = cell_vectors(structure)
    elements = list(dict.fromkeys(site.specie for site in structure))
    formula = structure.composition.reduced_formula
    lines = [
        "&CONTROL",
        f"  calculation = '{kind}'",
        f"  prefix = '{formula}'",
        "  outdir = './tmp'",
        "  pseudo_dir = './pseudo'",
        "/",
        "&SYSTEM",
        "  ibrav = 0",
        f"  nat = {len(structure)}",
        f"  ntyp = {len(elements)}",
        f"  ecutwfc = {ecutwfc}  ! Ry; confirm with a convergence test",
        f"  ecutrho = {ecutwfc * 8}  ! 8x for ultrasoft or PAW; 4x is enough for norm-conserving",
    ]
    if metal:
        lines += ["  occupations = 'smearing'", "  smearing = 'cold'", "  degauss = 0.01  ! Ry"]
    elif spin:
        # pw.x refuses spin with fixed occupations, unless the total moment is known.
        lines += ["  occupations = 'smearing'", "  smearing = 'gauss'", "  degauss = 0.002  ! Ry"]
    if spin:
        lines.append("  nspin = 2")
        lines += [
            f"  starting_magnetization({number}) = 0.2  ! {element}: a first guess, from -1 to 1. "
            "Zero for all gives no magnetism"
            for number, element in enumerate(elements, start=1)
        ]
    if slab:
        lines.append("  assume_isolated = '2D'  ! needs the layer centred at z = 0")
    lines += ["/", "&ELECTRONS", "  conv_thr = 1.0d-8", "/"]
    if kind != "scf":
        lines += ["&IONS", "/"]
    if kind == "vc-relax":
        lines.append("&CELL")
        if slab:
            lines.append("  cell_dofree = '2Dxy'  ! keeps the vacuum")
        lines.append("/")
    lines += ["! Replace each .UPF name with your pseudopotential file.", "ATOMIC_SPECIES"]
    lines += [f"  {e}  {float(e.atomic_mass):.4f}  {e}.UPF" for e in elements]
    grid = " ".join(map(str, kpoint_grid(structure, spacing)))
    lines += ["K_POINTS automatic", f"  {grid} 0 0 0", "CELL_PARAMETERS angstrom"]
    lines += ["  " + " ".join(f"{x:.10f}" for x in row) for row in lattice]
    lines.append("ATOMIC_POSITIONS crystal")
    shift = _centre_shift(structure) if slab else 0.0
    for site in structure:
        x, y, z = site.frac_coords
        z = (z + shift + 0.5) % 1.0 - 0.5 if slab else z
        lines.append(f"  {site.specie}  {x:.10f} {y:.10f} {z:.10f}")
    return "\n".join(lines) + "\n"


def cell_vectors(structure) -> np.ndarray:
    """Return the cell in angstrom; for a layer, turned so that c points along z.

    assume_isolated = '2D' cuts the Coulomb interaction at half of the cell height along z.
    """
    matrix = structure.lattice.matrix
    thickness, vacuum = layer(structure)
    if vacuum is None:
        return matrix
    a, _, c = matrix
    if max(abs(structure.lattice.alpha - 90), abs(structure.lattice.beta - 90)) > 0.01:
        raise ValueError("For a layer, Quantum ESPRESSO needs c at right angles to a and b.")
    if vacuum <= thickness:
        raise ValueError(
            f"The layer is {thickness:.1f} Å thick, but the vacuum is only {vacuum:.1f} Å. The 2D "
            "cut-off of Quantum ESPRESSO needs more vacuum than layer. Increase c.")
    if np.allclose(matrix[:2, 2], 0, atol=1e-8) and np.allclose(c[:2], 0, atol=1e-8):
        return matrix
    x, z = a / np.linalg.norm(a), c / np.linalg.norm(c)
    turned = matrix @ np.array([x, np.cross(z, x), z]).T
    turned[:2, 2] = turned[2, :2] = 0  # rounding
    return turned


def _centre_shift(structure) -> float:
    """Return the shift along c that puts the middle of a slab at zero."""
    z = sorted(float(value) % 1.0 for value in structure.frac_coords[:, 2])
    gaps = [
        (following - current, following)
        for current, following in zip(z, [*z[1:], z[0] + 1], strict=True)
    ]
    gap, start = max(gaps)  # the slab starts after the largest gap
    return -math.fmod(start + (1 - gap) / 2, 1.0)
