"""Charge density profiles and differences, Bader charges and ELF along bonds."""

import re
import warnings
from pathlib import Path

import numpy as np

from tools.findings import Finding, good, problem, warning
from tools.work_function import check_axis, read_grid


def profile(structure, grid: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return height (angstrom) and electrons per angstrom. CHGCAR holds density x volume."""
    check_axis(structure)
    length = structure.lattice.c
    points = grid.shape[2]
    return np.arange(points) / points * length, grid.mean(axis=(0, 1)) / length


def read_charge(folder: Path) -> tuple:
    path = folder / "CHGCAR"
    if not path.is_file():
        raise ValueError(f"{folder.name}: CHGCAR is needed.")
    return read_grid(path)


def difference(whole: tuple, parts: list[tuple]) -> np.ndarray:
    """Charge density of the whole minus its parts, on the same grid and cell."""
    structure, grid = whole
    for other, values in parts:
        if values.shape != grid.shape:
            raise ValueError(f"The grids differ: {grid.shape} and {values.shape}. Set the same NGXF, "
                             "NGYF and NGZF in all runs.")
        if not np.allclose(other.lattice.matrix, structure.lattice.matrix, atol=1e-3):
            raise ValueError("The cells differ. Use the cell of the whole system in all runs.")
    symbols = sorted(site.specie.symbol for site in structure)
    if symbols != sorted(site.specie.symbol for other, _ in parts for site in other):
        raise ValueError("The parts together do not contain the same atoms as the whole.")
    sites = [site for other, _ in parts for site in other]
    for site in structure:
        if not any(site.specie == s.specie and site.distance(s) < 0.02 for s in sites):
            raise ValueError("The atoms of the parts must stay at the positions they have in the "
                             "whole system. Do not relax the parts.")
    return grid - sum(values for _, values in parts)


def moved_charge(structure, change: np.ndarray) -> float:
    """Electrons that moved: the integral of the positive part."""
    return float(np.maximum(change, 0).sum() / change.size)


def write_grid(structure, grid: np.ndarray, target: Path) -> None:
    """Write a density for VESTA. Never overwrites."""
    from pymatgen.io.vasp import Chgcar, Poscar

    if target.exists():
        raise ValueError(f"{target.name} already exists. Rename or move it first.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        Chgcar(Poscar(structure), {"total": grid}).write_file(target)


# Bader ---------------------------------------------------------------------------------


def read_bader(folder: Path) -> dict:
    """Combine ACF.dat of the Bader program with the valence electrons in OUTCAR."""
    acf, outcar = folder / "ACF.dat", folder / "OUTCAR"
    if not acf.is_file() or not outcar.is_file():
        raise ValueError("ACF.dat of the Bader program and OUTCAR are needed.")
    electrons = []
    for line in acf.read_text(encoding="utf-8", errors="replace").splitlines():
        words = line.split()
        if len(words) >= 5 and words[0].isdigit():
            try:
                electrons.append(float(words[4]))
            except ValueError as error:
                raise ValueError("ACF.dat could not be read.") from error
    if not electrons:
        raise ValueError("ACF.dat contains no atoms.")
    names, counts, valence = [], [], []
    with outcar.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if "VRHFIN =" in line:
                names.append(line.split("=")[1].split(":")[0].strip())
            elif "ions per type =" in line and not counts:
                counts = [int(word) for word in line.split("=")[1].split()]
            elif re.match(r"\s*ZVAL\s*=", line):
                # Columns of width 6 can touch, so split at each number with two decimals.
                valence = [float(v) for v in re.findall(r"\d+\.\d\d", line)]
                break
    if not len(names) == len(counts) == len(valence) or sum(counts) != len(electrons):
        raise ValueError("ACF.dat and OUTCAR do not describe the same atoms.")
    atoms = []
    for name, count, start in zip(names, counts, valence, strict=True):
        for _ in range(count):
            held = electrons[len(atoms)]
            atoms.append({"atom": len(atoms) + 1, "element": name, "valence_electrons": start,
                          "bader_electrons": held, "net_charge_e": start - held})
    elements = {
        name: float(np.mean([a["net_charge_e"] for a in atoms if a["element"] == name]))
        for name in dict.fromkeys(names)
    }
    return {
        "atoms": atoms,
        "mean_net_charge_e": elements,
        "missing_electrons": sum(a["net_charge_e"] for a in atoms),
    }


def assess_bader(report: dict) -> list[Finding]:
    missing = report["missing_electrons"]
    found = []
    if abs(missing) > 0.02 * max(1.0, len(report["atoms"]) ** 0.5):
        found.append(problem(f"The Bader charges miss {missing:.3f} electrons of a neutral cell. Use a "
                             "finer grid (NGXF, NGYF, NGZF), or state the charge of the cell."))
    else:
        found.append(good("The Bader charges add up to a neutral cell."))
    found.append(warning("Run the Bader program with the all-electron density as reference "
                         "(LAECHG = .TRUE., then AECCAR0 + AECCAR2). Bader charges are smaller than "
                         "formal oxidation states."))
    return found


# ELF -----------------------------------------------------------------------------------


def read_elf(folder: Path) -> tuple:
    path = folder / "ELFCAR"
    if not path.is_file():
        raise ValueError("ELFCAR is needed. Set LELF = .TRUE. in INCAR.")
    structure, grid = read_grid(path)
    if grid.min() < -0.01 or grid.max() > 1.01:
        raise ValueError("The values are not between 0 and 1, so this is not an ELFCAR file.")
    return structure, grid


def along_bond(structure, grid: np.ndarray, first: int, second: int, points: int = 101) -> tuple:
    """Return distance (angstrom) and value on the line to the nearest copy of an atom."""
    from scipy.ndimage import map_coordinates

    start = structure[first].frac_coords
    if first == second:
        neighbours = structure.get_neighbors(structure[first], min(structure.lattice.abc) + 0.1)
        copies = [n for n in neighbours if n.index == first]
        length, end = min(((n.nn_distance, n.frac_coords) for n in copies), key=lambda x: x[0])
    else:
        length, image = structure[first].distance_and_image(structure[second])
        end = structure[second].frac_coords + image
    line = start + np.linspace(0, 1, points)[:, None] * (end - start)
    values = map_coordinates(
        grid, (line * np.array(grid.shape)).T, order=1, mode="grid-wrap"
    )
    return np.linspace(0, length, points), values
