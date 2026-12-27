"""Prepare charge density files for VESTA."""

import warnings
from pathlib import Path


def write_spin_density(source: Path, target: Path) -> float:
    """Write the spin density of a CHGCAR as a file for VESTA; never overwrites.

    Returns the total magnetic moment in Bohr magneton, for comparison with OUTCAR.
    """
    from pymatgen.io.vasp import Chgcar

    if target.exists():
        raise ValueError(f"{target.name} already exists. Rename or move it first.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            density = Chgcar.from_file(source)
    except (ValueError, IndexError, KeyError) as error:
        raise ValueError("The CHGCAR file is incomplete or damaged.") from error
    if "diff" not in density.data or "diff_x" in density.data:
        raise ValueError("This CHGCAR has no collinear spin density (ISPIN = 2 is needed).")
    spin = density.data["diff"]
    target.parent.mkdir(parents=True, exist_ok=True)
    Chgcar(density.poscar, {"total": spin}).write_file(target)
    return float(spin.sum() / spin.size)
