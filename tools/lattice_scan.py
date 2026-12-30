"""Equilibrium size and stiffness from total energies at several cell sizes.

The energies are fitted with the third-order Birch-Murnaghan equation. It is a cubic polynomial in
x = S^(-2/D), where S is the volume of a crystal (D = 3) or the area of a layer (D = 2).
"""

import math
from dataclasses import dataclass

import numpy as np
from numpy.polynomial import Polynomial

from tools.energies import Total, compare_settings
from tools.findings import Finding, good, problem, warning

_TO_UNIT = {2: 16.02176634, 3: 160.2176634}  # eV/angstrom^2 to N/m, eV/angstrom^3 to GPa
_SAME = 1e-3  # relative; larger differences of the cell shape are real
_SMOOTH = 5e-3  # relative; larger steps of a, b or c are not a relaxation
NEEDED = 5  # sizes; four would fit the four parameters of the equation exactly


@dataclass
class Scan:
    dimensions: int  # 2: only a and b change; 3: the whole cell
    names: list[str]
    a: np.ndarray  # angstrom, rising
    energies: np.ndarray  # eV per cell
    used: np.ndarray  # True for the sizes in the fit
    a0: float
    e0: float
    modulus: float  # N/m for a layer, GPa for a crystal
    residual: float  # meV per atom, root mean square of the sizes used
    curve: tuple[np.ndarray, np.ndarray]
    findings: list[Finding]
    cubic: bool = True  # only then is the modulus of a crystal with a fixed shape the bulk modulus
    # a, b, c and the volume (crystal) or area (layer) at the minimum, if the shape was relaxed at each size.
    # The values `a` then stand for the size: the lattice constant a of a cell with the shape at the minimum.
    cell: tuple[float, float, float, float] | None = None

    @property
    def unit(self) -> str:
        return "N/m" if self.dimensions == 2 else "GPa"


def _shape(run: Total) -> tuple[float, float, float, tuple[float, ...]]:
    """Return a, b, c and the cosines of the angles."""
    rows = np.array(run.lattice)
    a, b, c = np.linalg.norm(rows, axis=1)
    unit = rows / np.array([[a], [b], [c]])
    return a, b, c, (unit[1] @ unit[2], unit[0] @ unit[2], unit[0] @ unit[1])


def _cubic(shape: tuple) -> bool:
    """Whether the cell is a cube or the primitive cell of a face- or body-centred cube."""
    a, b, c, angles = shape
    return max(a, b, c) - min(a, b, c) <= _SAME * a and any(
        np.allclose(angles, value, atol=_SAME) for value in (0, 1 / 2, -1 / 3)
    )


def _dimensions(shapes: list) -> tuple[int, bool]:
    """Return 2 (c fixed) or 3, and whether the shape is the same at all sizes."""
    a, b, c = (np.array([shape[i] for shape in shapes]) for i in range(3))
    angles = np.array([shape[3] for shape in shapes])

    def constant(values: np.ndarray) -> bool:
        return np.ptp(values) <= _SAME * abs(values.mean())

    if constant(a):
        raise ValueError("The lattice constant a is the same in all runs.")
    if constant(b):
        raise ValueError("The lattice constant b is the same in all runs. A scan of one axis alone gives no "
                         "equilibrium cell.")
    same = constant(b / a) and np.ptp(angles, axis=0).max() <= _SAME
    if constant(c):
        return 2, same
    return 3, same and constant(c / a)


def _fit(a: np.ndarray, energies: np.ndarray, factor: float, dimensions: int):
    """Return a0, E0, the modulus in eV per angstrom^D, and the fitted function of a."""
    x = (factor * a**dimensions) ** (-2 / dimensions)
    polynomial = Polynomial.fit(x, energies, 3)
    second = polynomial.deriv(2)
    places = [
        root.real for root in polynomial.deriv().roots()
        if abs(root.imag) < 1e-12 and x.min() <= root.real <= x.max() and second(root.real) > 0
    ]
    if not places:
        return None
    x0 = min(places, key=polynomial)
    size = x0 ** (-dimensions / 2)
    modulus = 4 / dimensions**2 * second(x0) * x0**2 / size

    def curve(values):
        return polynomial((factor * values**dimensions) ** (-2 / dimensions))

    return (size / factor) ** (1 / dimensions), float(polynomial(x0)), float(modulus), curve


def analyze(runs: list[Total], window: float = 5.0) -> Scan:
    """Fit runs of one structure. `window`: use sizes within this many percent of the lowest."""
    if len(runs) < NEEDED:
        raise ValueError(f"A scan needs at least {NEEDED} finished calculations; {len(runs)} can be "
                         "used.")
    if len({tuple(sorted(run.composition.items())) for run in runs}) > 1:
        raise ValueError("The calculations have different atoms in the cell.")
    if missing := [run.name for run in runs if run.lattice is None]:
        raise ValueError(f"No lattice vectors were found in: {', '.join(missing)}.")
    dimensions, same_shape = _dimensions([_shape(run) for run in runs])

    def extent(run: Total) -> float:
        return run.area if dimensions == 2 else abs(np.linalg.det(np.array(run.lattice)))

    runs = sorted(runs, key=extent)
    shapes = [_shape(run) for run in runs]
    a = np.array([shape[0] for shape in shapes])
    if not same_shape:
        near = min(range(len(runs)), key=lambda i: runs[i].energy)
        a = a[near] * (np.array([extent(run) for run in runs]) / extent(runs[near])) ** (1 / dimensions)
        # A relaxed shape follows the size smoothly. Otherwise the energy is not a function of the size alone.
        for axis in np.array([shape[:3] for shape in shapes]).T:
            if np.abs(Polynomial.fit(a, axis, 2)(a) / axis - 1).max() > _SMOOTH:
                raise ValueError("The shape of the cell jumps between the sizes. Either keep the shape (or c of a "
                                 "layer) fixed, or relax the shape at every size (ISIF = 4 in VASP).")
    if np.diff(a).min() < 1e-4:
        raise ValueError("Two calculations have the same lattice constant.")
    energies = np.array([run.energy for run in runs])
    lowest = int(energies.argmin())
    if lowest in (0, len(runs) - 1):
        side = "smaller" if lowest == 0 else "larger"
        raise ValueError(f"The lowest energy is at the edge of the scan (a = {a[lowest]:.3f} Å). "
                         f"Add {side} sizes.")
    factor = float(extent(runs[0]) / a[0] ** dimensions)

    distance = np.abs(a / a[lowest] - 1)
    used = distance <= window / 100 + 1e-9
    if used.sum() < NEEDED:
        used = distance <= np.sort(distance)[NEEDED - 1] + 1e-9
    result = _fit(a[used], energies[used], factor, dimensions)
    if result is None:
        raise ValueError("The energies have no smooth minimum. Check the single calculations.")
    a0, e0, modulus, curve = result

    atoms = runs[0].atoms
    errors = 1000 * (curve(a[used]) - energies[used]) / atoms
    residual = float(np.sqrt(np.mean(errors**2)))
    findings = _assess(runs, a, energies, used, factor, dimensions, a0, residual)
    cubic = _cubic(shapes[0])
    cell = None
    if not same_shape:
        axes = np.array([shape[:3] for shape in shapes])[used]
        cell = (*(float(Polynomial.fit(a[used], axis, 2)(a0)) for axis in axes.T), factor * a0**dimensions)
        findings.append(warning("The shape of the cell changes between the sizes, so the energies are fitted "
                                f"against the {'area' if dimensions == 2 else 'volume'}. This is right only if "
                                "the shape was relaxed at every size (ISIF = 4 in VASP)."))
    elif dimensions == 3 and not cubic:
        findings.append(warning("This crystal is not cubic, and c/a is the same at every size. The "
                                "stiffness is therefore only an upper limit of the bulk modulus, which "
                                "can be much smaller in layered crystals. Relax the cell for the "
                                "equilibrium c/a."))
    x = np.linspace(a[used].min(), a[used].max(), 200)
    return Scan(dimensions, [run.name for run in runs], a, energies, used, float(a0), e0,
                modulus * _TO_UNIT[dimensions], residual, (x, curve(x)), findings, cubic or not same_shape, cell)


def _assess(runs, a, energies, used, factor, dimensions, a0, residual) -> list[Finding]:
    found = compare_settings(runs)
    if len({run.grid for run in runs}) > 1:
        found.append(problem("The k-point grid differs between the sizes. Use the same grid for "
                             "all of them."))
    if residual > 1:
        found.append(warning(f"The fit misses the energies by {residual:.2f} meV per atom. The "
                             "magnetic state or the structure may change during the scan. Look at "
                             "the plot and the single runs."))
    below, above = (a[used] < a0).sum(), (a[used] > a0).sum()
    if min(below, above) < 2:
        found.append(warning("There are fewer than two sizes on one side of the minimum, so the "
                             "result is uncertain."))
    if not used.all() and (whole := _fit(a, energies, factor, dimensions)):
        change = abs(whole[0] - a0)
        text = (f"With all {len(a)} sizes instead of the {used.sum()} nearest to the minimum, a "
                f"changes by {change:.4f} Å.")
        found.append(warning(text) if change > 0.01 else good(text))
    if any(run.ionic_steps == 0 for run in runs):
        found.append(warning("The atoms were not relaxed at each size (NSW = 0). The equilibrium "
                             "size is then approximate, and the stiffness too high. Relax the atoms "
                             "at each size, or relax the cell from this result."))
    return found
