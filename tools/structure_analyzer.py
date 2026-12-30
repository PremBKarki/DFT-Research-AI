"""Crystal structure analysis with pymatgen and spglib.

pymatgen is imported inside the functions because loading it takes a few seconds.
"""

import math
import warnings
from collections import defaultdict
from dataclasses import dataclass

ENOUGH_VACUUM = 15.0  # angstrom; the usual choice for a layer
VACUUM_GAP = 8.0  # angstrom without atoms along c, above which a cell is called a slab


class StructureError(Exception):
    """A problem with a structure, in words that can be shown to the user."""


@dataclass(frozen=True)
class Summary:
    formula: str
    atoms: int
    a: float  # angstrom
    b: float
    c: float
    alpha: float  # degrees
    beta: float
    gamma: float
    volume: float  # cubic angstrom
    density: float  # g/cm3
    space_group: str
    space_group_number: int
    crystal_system: str
    layer_thickness: float | None  # angstrom, between outermost atomic centres
    vacuum: float | None  # angstrom; None if the cell is not a slab along c


def read_structure(name: str, text: str):
    """Read POSCAR, CONTCAR or CIF text and return a pymatgen Structure."""
    from pymatgen.core import Structure

    is_cif = name.lower().endswith(".cif") or "_cell_length_a" in text
    if not is_cif:
        lines = text.splitlines()
        if len(lines) < 8:
            raise StructureError("This is not a complete POSCAR, CONTCAR or CIF file.")
        # Without names (old VASP 4 format) the elements would have to be guessed.
        if not all(word[0].isalpha() for word in lines[5].split()) or not lines[5].split():
            raise StructureError("Line 6 must contain the element symbols, e.g. Sc N.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            structure = Structure.from_str(text, fmt="cif" if is_cif else "poscar")
    except Exception as error:  # pymatgen raises many kinds for malformed files
        raise StructureError("The structure file could not be read.") from error
    if not len(structure) or not structure.is_ordered:
        raise StructureError("Structures with partly occupied sites are not supported.")
    return structure


def summarize(structure, symprec: float = 0.01) -> Summary:
    from pymatgen.symmetry.analyzer import SpacegroupAnalyzer

    lattice = structure.lattice
    try:
        symmetry = SpacegroupAnalyzer(structure, symprec=symprec)
        group = (
            symmetry.get_space_group_symbol(),
            symmetry.get_space_group_number(),
            symmetry.get_crystal_system(),
        )
    except Exception as error:
        raise StructureError(
            "The symmetry could not be determined. Atoms may overlap, or the tolerance "
            "may be too large."
        ) from error
    thickness, vacuum = layer(structure)
    return Summary(
        structure.composition.reduced_formula,
        len(structure),
        *lattice.abc,
        *lattice.angles,
        lattice.volume,
        float(structure.density),
        *group,
        thickness,
        vacuum,
    )


def layer(structure) -> tuple[float | None, float | None]:
    """Return (thickness, vacuum) in angstrom for a slab along c, else (None, None)."""
    a, b, _ = structure.lattice.matrix
    cross = (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )
    height = structure.lattice.volume / math.hypot(*cross)
    z = sorted(float(value) % 1.0 for value in structure.frac_coords[:, 2])
    gap = height * max(
        following - current for current, following in zip(z, [*z[1:], z[0] + 1], strict=True)
    )
    return (height - gap, gap) if gap > VACUUM_GAP else (None, None)


def open_axes(structure) -> tuple[bool, bool, bool]:
    """Return for a, b and c whether there is vacuum along it: one for a layer, two for a wire, all for a molecule."""
    import numpy as np

    vectors, found = structure.lattice.matrix, []
    for axis in range(3):
        area = np.linalg.norm(np.cross(vectors[axis - 2], vectors[axis - 1]))
        places = np.sort(structure.frac_coords[:, axis] % 1.0)
        gap = np.diff([*places, places[0] + 1]).max() * structure.lattice.volume / area
        found.append(bool(gap > VACUUM_GAP))
    return tuple(found)


def vacuum_verdict(vacuum: float) -> str:
    """Say whether the vacuum of a slab is enough to separate it from its copies."""
    if vacuum >= ENOUGH_VACUUM:
        return (f"The vacuum of {vacuum:.1f} Å reaches the usual {ENOUGH_VACUUM:.0f} Å, so it is "
                "normally large enough. Confirm it with a convergence test.")
    return (f"The vacuum of {vacuum:.1f} Å is below the usual {ENOUGH_VACUUM:.0f} Å, so it may be too "
            "small. Increase it, or show with a convergence test that the result does not change.")


def neighbours(structure, tolerance: float = 1.15) -> list[dict]:
    """List neighbour distances for each pair of elements.

    Two atoms count as neighbours when their distance is at most `tolerance` times the
    sum of their covalent radii. This is a geometric rule, not proof of a bond.
    """
    from pymatgen.core.molecule_structure_comparator import CovalentRadius

    symbols = [site.specie.symbol for site in structure]
    radii = {s: CovalentRadius.radius.get(s) for s in set(symbols)}
    if None in radii.values():
        raise StructureError("No covalent radius is available for one of the elements.")
    distances = defaultdict(list)
    found = structure.get_all_neighbors(2 * tolerance * max(radii.values()))
    for symbol, around in zip(symbols, found, strict=True):
        for other in around:
            name = other.specie.symbol
            if other.nn_distance <= tolerance * (radii[symbol] + radii[name]):
                distances[symbol, name].append(float(other.nn_distance))
    return [
        {
            "atom": atom,
            "neighbour": other,
            "per_atom": len(values) / symbols.count(atom),
            "shortest": min(values),
            "mean": sum(values) / len(values),
            "longest": max(values),
        }
        for (atom, other), values in sorted(distances.items())
    ]


def transform(structure, cell: str, repeats: tuple[int, int, int] = (1, 1, 1), symprec=0.01):
    """Return a new structure; `cell` is original, primitive, conventional or supercell."""
    from pymatgen.symmetry.analyzer import SpacegroupAnalyzer

    if cell == "supercell":
        if len(structure) * math.prod(repeats) > 2000:
            raise StructureError("The supercell would have more than 2000 atoms.")
        return structure * repeats
    if cell == "original":
        return structure
    symmetry = SpacegroupAnalyzer(structure, symprec=symprec)
    if cell == "primitive":
        return symmetry.get_primitive_standard_structure()
    if cell == "conventional":
        return symmetry.get_conventional_standard_structure()
    raise ValueError(f"Unknown cell: {cell}")


def to_poscar(structure) -> str:
    """Return POSCAR text with the atoms of each element grouped together."""
    from pymatgen.core import Structure
    from pymatgen.io.vasp import Poscar

    order = list(dict.fromkeys(site.specie.symbol for site in structure))
    sites = sorted(structure, key=lambda site: order.index(site.specie.symbol))
    return Poscar(Structure.from_sites(sites)).get_str(significant_figures=10)


def to_cif(structure) -> str:
    """Return CIF text that lists every atom (space group P1)."""
    from pymatgen.io.cif import CifWriter

    return str(CifWriter(structure, significant_figures=8))


def kpoint_grid(structure, spacing: float) -> tuple[int, int, int]:
    """Return divisions for a spacing in 1/angstrom, as VASP does for KSPACING.

    An axis with vacuum gets one point, because there is no dispersion along it.
    """
    grid = [
        max(1, math.ceil(length / spacing - 1e-9))
        for length in structure.lattice.reciprocal_lattice.abc
    ]
    return tuple(1 if empty else n for n, empty in zip(grid, open_axes(structure), strict=True))
