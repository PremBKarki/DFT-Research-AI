"""Work function from the electrostatic potential of a slab (LOCPOT)."""

import warnings
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tools.findings import Finding, good, problem, warning
from tools.vasp_reader import read_outcar

FLAT = 0.02  # eV; larger changes mean that the vacuum level is not reached
SAME = 0.05  # eV; a larger difference means two different surfaces


@dataclass
class Potential:
    formula: str
    height: np.ndarray  # angstrom along c
    average: np.ndarray  # eV, planar average
    vacuum: float  # angstrom
    above: float  # vacuum level above the slab, eV
    below: float  # vacuum level below the slab, eV
    variation: float  # largest change of the potential in the regions used, eV
    fermi: float | None
    drop: float  # steady change of the potential over the whole vacuum, eV
    exchange_included: bool | None  # True if LOCPOT holds the total potential (LVTOT)


def read_grid(path: Path, kind: str = "total"):
    """Read CHGCAR or LOCPOT. Returns (structure, grid)."""
    from pymatgen.io.vasp import VolumetricData

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            poscar, data, _ = VolumetricData.parse_file(path)
    except (ValueError, IndexError, KeyError, AttributeError, TypeError) as error:
        raise ValueError(f"{path.name} is incomplete or damaged.") from error
    if kind not in data or not np.isfinite(data[kind]).all():
        raise ValueError(f"{path.name} has no usable data.")
    return poscar.structure, data[kind]


def check_axis(structure) -> None:
    """Planar averages along c need c perpendicular to a and b."""
    if abs(structure.lattice.alpha - 90) > 0.1 or abs(structure.lattice.beta - 90) > 0.1:
        raise ValueError("The c axis must be perpendicular to a and b.")


def read_potential(folder: Path) -> Potential:
    path = folder / "LOCPOT"
    if not path.is_file():
        raise ValueError("LOCPOT is needed. Set LVHAR = .TRUE. in INCAR.")
    structure, grid = read_grid(path)
    fermi = exchange = None
    if (outcar := folder / "OUTCAR").is_file():
        fermi = read_outcar(outcar).fermi
        with outcar.open(encoding="utf-8", errors="replace") as lines:
            for line in lines:
                if line.lstrip().startswith("LVHAR"):
                    exchange = line.split("=")[1].split()[0].strip(".").upper()[:1] != "T"
                    break
    return analyze(structure, grid.mean(axis=(0, 1)), fermi, exchange)


def analyze(structure, average: np.ndarray, fermi=None, exchange=None) -> Potential:
    from tools.structure_analyzer import layer

    check_axis(structure)
    vacuum = layer(structure)[1]
    if vacuum is None:
        raise ValueError("No vacuum was found along c. The work function needs a slab.")
    z = np.sort(structure.frac_coords[:, 2] % 1.0)
    gaps = np.diff(np.append(z, z[0] + 1))
    top, gap = z[gaps.argmax()], gaps.max()
    # Position in the vacuum: 0 at the highest atom, 1 at the lowest atom of the next copy.
    place = ((np.arange(len(average)) / len(average) - top) % 1.0) / gap
    # A dipole correction makes a step in the middle, so each side is read separately.
    regions = [(place > low) & (place < high) for low, high in ((0.35, 0.47), (0.53, 0.65))]
    sides = [average[region] for region in regions]
    if min(map(len, sides)) < 2:
        raise ValueError("The grid of LOCPOT is too coarse.")
    # A field in the vacuum gives both sides the same slope; the tails of the atoms do not.
    slopes = [np.polyfit(place[region], side, 1)[0] for region, side in zip(regions, sides, strict=True)]
    drop = min(slopes, key=abs) if slopes[0] * slopes[1] > 0 else 0.0
    return Potential(
        structure.composition.reduced_formula,
        np.arange(len(average)) / len(average) * structure.lattice.c,
        average,
        vacuum,
        float(sides[0].mean()),
        float(sides[1].mean()),
        float(max(np.ptp(side) for side in sides)),
        fermi,
        float(drop),
        exchange,
    )


def assess(data: Potential) -> list[Finding]:
    found = []
    if data.variation > FLAT:
        found.append(problem(f"The potential changes by {data.variation:.3f} eV in the vacuum, so there "
                             "is no clear vacuum level. Use more vacuum. If the two surfaces differ, "
                             "add LDIPOL = .TRUE. and IDIPOL = 3."))
    elif abs(data.drop) > SAME:
        found.append(problem(f"The potential falls steadily by about {abs(data.drop):.2f} eV through the "
                             "vacuum. The two surfaces differ, and there is no dipole correction, so "
                             "neither work function is right. Add LDIPOL = .TRUE. and IDIPOL = 3."))
    else:
        found.append(good("The potential is flat in the vacuum."))
    if abs(data.above - data.below) > SAME >= abs(data.drop) and data.variation <= FLAT:
        found.append(warning("The two surfaces have different vacuum levels, so each has its own "
                             "work function."))
    if data.vacuum < 12:
        found.append(warning(f"The vacuum is {data.vacuum:.1f} Å. Check that the result does not change "
                             "with 15 to 20 Å."))
    if data.exchange_included:
        found.append(warning("LVHAR is not set, so LOCPOT may include the exchange-correlation part. "
                             "It fades slowly in vacuum. Use LVHAR = .TRUE."))
    return found
