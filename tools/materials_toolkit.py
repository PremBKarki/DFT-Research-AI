"""Build and examine crystals: X-ray pattern, distances, defects, surfaces, interfaces, inputs.

pymatgen is imported inside the functions because loading it takes a few seconds.
"""

import json
import math
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import numpy as np

from tools import vasp_inputs
from tools.materials_database import Material
from tools.structure_analyzer import StructureError, layer, to_poscar, transform

# Wavelengths in angstrom; K-alpha is the average of K-alpha 1 and 2, weighted 2 : 1.
RADIATION = {
    "Cu Kα": 1.54184, "Cu Kα1": 1.54056, "Mo Kα": 0.71073, "Co Kα": 1.79026,
    "Fe Kα": 1.93735, "Cr Kα": 2.29100, "Ag Kα": 0.560885,
}
MAX_ATOMS = 300  # for diffraction and distances


@dataclass(frozen=True)
class Peak:
    angle: float  # 2 theta in degrees
    intensity: float  # percent of the strongest peak
    spacing: float  # angstrom
    hkl: tuple[int, int, int]  # one of the planes; indices of the conventional cell
    planes: int  # number of planes with this spacing, as h k l and -h -k -l count twice


@dataclass(frozen=True)
class Cell:
    """A built structure and what makes it different from the others."""

    name: str
    structure: object
    facts: dict[str, object]


def build(material: Material):
    """Return the crystal of a database entry."""
    from pymatgen.core import Structure

    if material.cell is None:
        raise StructureError("The database gave no complete structure for this entry.")
    lattice, species, positions = material.cell
    return Structure(lattice, species, positions, coords_are_cartesian=True)


def _small_bulk(structure, purpose: str) -> None:
    if layer(structure)[1] is not None:
        raise StructureError(
            f"This cell contains vacuum. {purpose} needs a bulk crystal, because the result "
            "would depend on the size of the vacuum."
        )
    if len(structure) > MAX_ATOMS:
        raise StructureError(f"{purpose} is limited to {MAX_ATOMS} atoms.")


@cache
def _scattering() -> dict[str, list]:
    path = Path(__file__).parent / "data" / "atomic_scattering.json"
    return json.loads(path.read_text(encoding="utf-8"))


def xrd(structure, wavelength: float, first: float = 10.0, last: float = 90.0) -> list[Peak]:
    """Return the peaks of a powder of perfect crystals without heat vibration or texture.

    Kinematic theory: |F|^2 times (1 + cos^2 2 theta) / (sin^2 theta cos theta).
    """
    if not 0 < first < last < 180:
        raise ValueError("The angles must rise and lie between 0 and 180 degrees.")
    _small_bulk(structure, "The powder pattern")
    cell = transform(structure, "conventional")
    symbols = [site.specie.symbol for site in cell]
    if missing := sorted(set(symbols) - set(_scattering())):
        raise StructureError("No scattering data for " + ", ".join(missing) + ".")
    charge = np.array([site.specie.Z for site in cell], float)
    a, b = np.moveaxis(np.array([_scattering()[symbol] for symbol in symbols], float), 2, 0)

    low, high = (2 * math.sin(math.radians(angle / 2)) / wavelength for angle in (first, last))
    reciprocal = cell.lattice.reciprocal_lattice_crystallographic
    found = reciprocal.get_points_in_sphere([[0, 0, 0]], [0, 0, 0], high)
    points = sorted(
        (float(length), tuple(int(round(value)) for value in hkl))
        for hkl, length, *_ in found if length >= max(low, 1e-8)
    )
    if not points:
        return []
    lengths = np.array([length for length, _ in points])
    planes = np.array([hkl for _, hkl in points])
    strength = np.empty(len(points))
    for start in range(0, len(points), 2000):  # in parts, to limit the memory
        part = slice(start, start + 2000)
        s2 = (lengths[part, None] / 2) ** 2
        factor = charge - 41.78214 * s2 * (a * np.exp(-b * s2[..., None])).sum(axis=2)
        wave = np.exp(2j * np.pi * planes[part] @ cell.frac_coords.T)
        strength[part] = np.abs((factor * wave).sum(axis=1)) ** 2
    theta = np.arcsin(np.minimum(lengths * wavelength / 2, 1))
    strength *= (1 + np.cos(2 * theta) ** 2) / (np.sin(theta) ** 2 * np.cos(theta))

    angles = np.degrees(2 * theta)
    groups = np.split(np.arange(len(points)), np.flatnonzero(np.diff(angles) > 1e-3) + 1)
    totals = [strength[group].sum() for group in groups]
    return [
        Peak(
            angle=float(angles[group[0]]),
            intensity=float(100 * total / max(totals)),
            spacing=float(1 / lengths[group[0]]),
            # Prefer indices without minus signs and with the largest first.
            hkl=max((points[i][1] for i in group), key=lambda hkl: (min(hkl) >= 0, hkl)),
            planes=len(group),
        )
        for group, total in zip(groups, totals, strict=True)
        if total > 1e-3 / 100 * max(totals)
    ]


def broaden(peaks: list[Peak], width: float, first: float, last: float):
    """Give every peak the same Gaussian shape; `width` is the full width at half maximum."""
    x = np.arange(first, last + width / 10, width / 10)
    y = sum(
        (p.intensity * np.exp(-4 * math.log(2) * ((x - p.angle) / width) ** 2) for p in peaks),
        np.zeros_like(x),
    )
    return x, 100 * y / y.max() if y.max() > 0 else y


def rdf(structure, cutoff: float = 8.0, step: float = 0.1):
    """Return r, g(r) and the mean number of atoms within r of an atom.

    g(r) is the number of atoms in each shell divided by the number at uniform density.
    """
    _small_bulk(structure, "The distribution of distances")
    count = round(cutoff / step)
    edges = np.linspace(0, count * step, count + 1)
    # A distance exactly on an edge must not jump between shells because of rounding.
    distances = np.array([
        other.nn_distance
        for around in structure.get_all_neighbors(edges[-1] + 1e-6) for other in around
    ])
    found, _ = np.histogram(distances + 1e-7, edges)
    shells = 4 / 3 * np.pi * np.diff(edges**3)
    density = len(structure) / structure.volume
    per_atom = found / len(structure)
    return (edges[:-1] + edges[1:]) / 2, per_atom / (shells * density), per_atom.cumsum()


def repeats_for(structure, length: float = 10.0) -> tuple[int, int, int]:
    """Repeat the cell until copies of a defect are at least `length` apart; never the vacuum."""
    # Distances between the faces, which are shorter than a, b and c in a skewed cell.
    heights = [1 / value for value in structure.lattice.reciprocal_lattice_crystallographic.abc]
    numbers = [max(1, math.ceil(length / height - 1e-6)) for height in heights]
    if layer(structure)[1] is not None:
        numbers[2] = 1
    return tuple(numbers)


def point_defects(structure, element: str, replacement: str | None = None,
                  repeats: tuple[int, int, int] = (1, 1, 1)) -> list[Cell]:
    """Remove or replace one atom of `element`, once for each kind of site in the crystal."""
    from pymatgen.core import Element
    from pymatgen.symmetry.analyzer import SpacegroupAnalyzer

    if replacement is not None:
        if not Element.is_valid_symbol(replacement):
            raise ValueError(f"{replacement} is not a chemical element.")
        if replacement == element:
            raise ValueError("Choose a different element.")
    same = SpacegroupAnalyzer(structure, symprec=0.01).get_symmetry_dataset().equivalent_atoms
    sites = [i for i in sorted(set(same)) if structure[i].specie.symbol == element]
    if not sites:
        raise ValueError(f"The structure contains no {element}.")
    copies = math.prod(repeats)
    if len(structure) * copies < 2:
        raise ValueError("The cell has only one atom. Repeat it to make a defect.")
    cells = []
    for number, site in enumerate(sites, 1):
        # Sites of a repeated cell keep the order of the first one: all copies of atom 0 first.
        cell = transform(structure, "supercell", repeats)
        if replacement is None:
            cell.remove_sites([int(site) * copies])
        else:
            cell.replace(int(site) * copies, replacement)
        what = f"V_{element}" if replacement is None else f"{replacement}_{element}"
        cells.append(Cell(f"{what}{number if len(sites) > 1 else ''}", cell, {
            "Site": number,
            "Equal sites in the starting cell": int((same == site).sum()),
            "Atoms": len(cell),
            "Formula": cell.composition.formula,
            f"Share of {element} sites (%)": 100 / (
                copies * sum(s.specie.symbol == element for s in structure)),
        }))
    return cells


def likely_site(elements: list[str], new: str) -> str:
    """Return the element that is most like the new one in electronegativity (Pauling), else the first.

    This is only a start for the user: N goes to O in TiO2, and Sc to Ti in TiN.
    """
    from pymatgen.core import Element

    if not Element.is_valid_symbol(new) or math.isnan(Element(new).X):
        return elements[0]
    known = [element for element in elements if not math.isnan(Element(element).X)]
    return min(known, key=lambda element: abs(Element(element).X - Element(new).X), default=elements[0])


def slabs(structure, plane: tuple[int, int, int], thickness: float = 10.0,
          vacuum: float = 15.0) -> list[Cell]:
    """Cut slabs along a plane of the conventional cell, one for each possible termination.

    `thickness` and `vacuum` are the smallest distances between atomic centres, in angstrom.
    """
    from pymatgen.core.surface import SlabGenerator

    if not any(plane):
        raise ValueError("At least one index of the plane must differ from zero.")
    if layer(structure)[1] is not None:
        raise StructureError("This cell already contains vacuum. Choose a bulk crystal.")
    bulk = transform(structure, "conventional")
    # The generator counts whole layers with the gap above them. One more layer makes sure that the
    # distance between the outermost atoms reaches the thickness.
    divisor = math.gcd(*plane)
    layer_height = bulk.lattice.d_hkl([index // divisor for index in plane])
    generator = SlabGenerator(bulk, plane, thickness + layer_height, vacuum, center_slab=True, primitive=True,
                              lll_reduce=False)
    cells = []
    for number, slab in enumerate(generator.get_slabs(), 1):
        slab = slab.get_orthogonal_c_slab()
        if len(slab) > MAX_ATOMS:
            raise StructureError(f"The slab would have more than {MAX_ATOMS} atoms.")
        size, gap = layer(slab)
        a, b = slab.lattice.matrix[:2]
        equal = slab.composition.reduced_composition.almost_equals(
            bulk.composition.reduced_composition)
        cells.append(Cell(f"{''.join(map(str, plane))}_{number}", slab, {
            "Termination": number,
            "Atoms": len(slab),
            "Formula": slab.composition.formula,
            "Thickness (Å)": size,
            "Vacuum (Å)": gap,
            "Area (Å²)": float(np.linalg.norm(np.cross(a, b))),
            "Two equal surfaces": bool(slab.is_symmetric()),
            "Same composition as the bulk": bool(equal),
        }))
    if not cells:
        raise StructureError("No slab was found for this plane. Try a larger thickness.")
    return cells


def interfaces(film, substrate, film_plane: tuple[int, int, int], substrate_plane: tuple[int, int, int],
               misfit: float = 5.0, gap: float = 2.5, thickness: float = 8.0, vacuum: float = 15.0,
               max_area: float = 200.0) -> list[Cell]:
    """Put a strained film on a substrate, one cell for each pair of terminations.

    The smallest common cell with at most `misfit` percent difference in length is used (method of
    Zur and McGill, J. Appl. Phys. 55, 378 (1984), as implemented in pymatgen). Lengths in angstrom.
    """
    from pymatgen.analysis.interfaces.coherent_interfaces import CoherentInterfaceBuilder
    from pymatgen.analysis.interfaces.zsl import ZSLGenerator

    if not any(film_plane) or not any(substrate_plane):
        raise ValueError("At least one index of each plane must differ from zero.")
    if any(layer(structure)[1] is not None for structure in (film, substrate)):
        raise StructureError("One of the cells contains vacuum. Choose two bulk crystals.")
    limit = misfit / 100
    builder = CoherentInterfaceBuilder(
        transform(substrate, "conventional"), transform(film, "conventional"), film_plane, substrate_plane,
        zslgen=ZSLGenerator(max_area=max_area, max_length_tol=limit, max_area_ratio_tol=(1 + limit) ** 2 - 1),
    )
    if not builder.zsl_matches:
        raise StructureError(
            f"No common cell up to {max_area:.0f} Å² was found with a misfit of at most {misfit:g} %. "
            "Allow a larger area or misfit, or choose other planes.")
    cells = []
    for number, termination in enumerate(builder.terminations, 1):
        cell = next(builder.get_interfaces(termination, gap, vacuum, thickness, thickness, in_layers=False))
        if len(cell) > MAX_ATOMS:
            raise StructureError(f"The interface would have {len(cell)} atoms, more than {MAX_ATOMS}. "
                                 "Choose thinner slabs or a smaller area.")
        # The builder gives the Green-Lagrange strain E; the change in length is sqrt(1 + 2 E) - 1.
        strain = np.linalg.eigvalsh(np.array(cell.interface_properties["strain"], float)[:2, :2])
        lengths = 100 * (np.sqrt(1 + 2 * strain) - 1)
        a, b = cell.lattice.matrix[:2]
        film_side, substrate_side = (name.split("_")[0] for name in termination)
        cells.append(Cell(f"interface_{number}", cell, {
            "Film side": film_side,
            "Substrate side": substrate_side,
            "Atoms": len(cell),
            "Film atoms": len(cell.film_indices),
            "Area (Å²)": float(np.linalg.norm(np.cross(a, b))),
            "Smallest film strain (%)": float(lengths[0]),
            "Largest film strain (%)": float(lengths[1]),
        }))
    return cells


def vasp_files(structures: dict[str, object], kind: str, encut: int, spacing: float, spin: bool,
               metal: bool, vdw: bool) -> dict[str, str]:
    """Return INCAR, KPOINTS and POSCAR for every structure, each in its own folder."""
    files = {}
    for name, structure in structures.items():
        kpoints = (vasp_inputs.make_band_kpoints(structure) if kind == "Band structure"
                   else vasp_inputs.make_kpoints(structure, spacing))
        files |= {
            f"{name}/INCAR": vasp_inputs.make_incar(structure, kind, encut, spin, metal, vdw),
            f"{name}/KPOINTS": kpoints,
            f"{name}/POSCAR": to_poscar(structure),
        }
    return files
