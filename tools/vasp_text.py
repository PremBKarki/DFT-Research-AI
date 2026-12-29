"""Bands and DOS from the text files EIGENVAL and DOSCAR, for runs without vasprun.xml.

OUTCAR of the same run is needed too: only it states the settings and the exact number of
electrons. POSCAR or CONTCAR gives the lattice and the elements.
"""

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tools.energies import method_name, read_total
from tools.structure_analyzer import StructureError, read_structure
from tools.vasp_reader import read_outcar

FILES = ("EIGENVAL", "DOSCAR", "OUTCAR", "KPOINTS", "CONTCAR", "POSCAR", "INCAR")
_SHORT_EXPONENT = re.compile(r"(\d)([-+]\d{3})$")  # Fortran writes 1.0E-100 as 1.0-100
_ORBITALS = {3: "spd", 4: "spdf", 9: "spppddddd", 16: "spppdddddfffffff"}


@dataclass
class TextRun:
    structure: object  # pymatgen Structure
    electrons: float
    fermi: float | None  # eV
    spin: bool
    noncollinear: bool
    settings: dict
    steps: float = 0  # NSW


def _numbers(line: str, name: str) -> list[float]:
    try:
        return [float(_SHORT_EXPONENT.sub(r"\1E\2", word)) for word in line.split()]
    except ValueError:  # e.g. **** when a number does not fit
        raise ValueError(f"{name} has a line that is not made of numbers: {line.strip()[:40]}") from None


def _lines(folder: Path, name: str) -> list[str]:
    path = folder / name
    if not path.is_file() or not path.stat().st_size:
        raise ValueError(f"vasprun.xml or {name} is needed, and {name} is missing or empty.")
    return path.read_text(encoding="utf-8", errors="replace").splitlines()


def read_run(folder: Path) -> TextRun:
    """Read what EIGENVAL and DOSCAR do not state."""
    if not (folder / "OUTCAR").is_file():
        raise ValueError("Without vasprun.xml, OUTCAR of the same run is needed too.")
    run, total = read_outcar(folder / "OUTCAR"), read_total(folder)
    electrons, flags, kpoints = None, {}, None
    with (folder / "OUTCAR").open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if match := re.match(r"\s*NELECT\s*=\s*([\d.]+)", line):
                electrons = float(match[1])
            elif match := re.match(r"\s*(LNONCOLLINEAR|LSORBIT)\s*=\s*(\S)", line):
                flags[match[1]] = match[2].upper() == "T"
            elif "NKPTS =" in line and kpoints is None:
                kpoints = int(line.split("NKPTS =")[1].split()[0])
            elif "Iteration" in line:
                break
    if electrons is None:
        raise ValueError("OUTCAR does not state the number of electrons.")
    # CONTCAR is empty until the first ionic step is finished.
    path = next((p for p in (folder / "CONTCAR", folder / "POSCAR")
                 if p.is_file() and p.stat().st_size), None)
    if path is None:
        raise ValueError("Without vasprun.xml, POSCAR or CONTCAR is needed too.")
    try:
        structure = read_structure(path.name, path.read_text(encoding="utf-8", errors="replace"))
    except StructureError as error:
        raise ValueError(f"{path.name}: {error}") from error
    if len(structure) != total.atoms:
        raise ValueError(f"{path.name} and OUTCAR have different numbers of atoms.")
    cutoff = run.parameters.get("ENCUT")
    settings = {
        "formula": structure.composition.reduced_formula,
        "atoms": len(structure),
        "VASP": (run.version or "").removeprefix("vasp."),
        "functional": method_name(total).removesuffix(f", {cutoff:g} eV" if cutoff else ""),
        "ENCUT (eV)": cutoff,
        "ISMEAR": run.parameters.get("ISMEAR"),
        "SIGMA (eV)": run.parameters.get("SIGMA"),
        "ISPIN": run.parameters.get("ISPIN"),
        "spin-orbit coupling": flags.get("LSORBIT", False),
        "k-points in file": kpoints,
    }
    return TextRun(structure, electrons, run.fermi, run.parameters.get("ISPIN") == 2,
                   any(flags.values()), settings, run.parameters.get("NSW") or 0)


def read_eigenval(folder: Path, run: TextRun) -> tuple[np.ndarray, np.ndarray, dict]:
    """Return k-points, weights and energies: spin -> [k-point, band] in eV."""
    lines = _lines(folder, "EIGENVAL")
    if len(lines) < 8:
        raise ValueError("EIGENVAL is incomplete.")
    head = _numbers(lines[5], "EIGENVAL")
    if len(head) != 3:
        raise ValueError("This file does not look like an EIGENVAL file.")
    electrons, points, bands = map(int, head)
    if abs(electrons - run.electrons) > 1 or points != run.settings["k-points in file"]:
        raise ValueError("EIGENVAL and OUTCAR come from different runs.")
    rows = [_numbers(line, "EIGENVAL") for line in lines[6:] if line.strip()]
    if len(rows) != points * (bands + 1):
        raise ValueError("EIGENVAL is incomplete.")
    kpoints = np.array(rows[:: bands + 1])
    values = np.array([row for i, row in enumerate(rows) if i % (bands + 1)])
    if kpoints.shape[1] != 4 or values.shape[1] < (3 if run.spin else 2):
        raise ValueError("EIGENVAL has an unknown format.")
    names = ("up", "down") if run.spin else ("all",)
    energies = {
        spin: values[:, column].reshape(points, bands) for column, spin in enumerate(names, 1)
    }
    return kpoints[:, :3], kpoints[:, 3], energies


def line_mode(folder: Path) -> bool:
    path = folder / "KPOINTS"
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines() if path.is_file() else []
    return len(lines) > 2 and lines[2].strip().lower().startswith("l")


def is_path(folder: Path, weights: np.ndarray) -> bool:
    """Whether KPOINTS asked for a path. Without KPOINTS the points count as a grid."""
    path = folder / "KPOINTS"
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines() if path.is_file() else []
    if len(lines) < 3 or len(weights) < 4:
        return False
    listed = lines[1].split()[:1] not in ([], ["0"])  # 0 means a grid made by VASP
    return line_mode(folder) or (listed and np.allclose(weights, weights[0]))


def read_doscar(folder: Path, run: TextRun) -> tuple[np.ndarray, float, dict, dict]:
    """Return energies (not shifted), Fermi energy, total DOS and element -> orbital -> spin."""
    lines = _lines(folder, "DOSCAR")
    if len(lines) < 7:
        raise ValueError("DOSCAR is incomplete.")
    atoms = int(_numbers(lines[0], "DOSCAR")[0])
    if atoms != len(run.structure):
        raise ValueError("DOSCAR and OUTCAR come from different runs.")
    # emax and emin can touch in the file, so read the fixed columns from the right.
    points, fermi = int(lines[5].split()[-3]), _numbers(lines[5].split()[-2], "DOSCAR")[0]
    if run.fermi is not None and abs(fermi - run.fermi) > 0.01:
        raise ValueError("DOSCAR and OUTCAR come from different runs.")
    blocks = []
    for start in range(5, len(lines), points + 1):
        rows = [_numbers(line, "DOSCAR") for line in lines[start + 1 : start + 1 + points]]
        if len(rows) != points or len({len(row) for row in rows}) != 1:
            if not any(line.strip() for line in lines[start:]):
                break
            raise ValueError("DOSCAR is incomplete.")
        blocks.append(np.array(rows))
    names = ("up", "down") if run.spin else ("all",)
    if blocks[0].shape[1] != 1 + 2 * len(names):
        raise ValueError("DOSCAR has an unknown format.")
    # The energy column has only three decimals; the edges of the range are exact enough.
    energies = np.linspace(blocks[0][0, 0], blocks[0][-1, 0], points)
    total = {spin: blocks[0][:, i] for i, spin in enumerate(names, 1)}
    if len(blocks) == 1:
        return energies, fermi, total, {}
    if len(blocks) != atoms + 1:
        raise ValueError("DOSCAR is incomplete.")
    # With spin-orbit coupling each orbital has four columns: total, mx, my, mz.
    step = 4 if run.noncollinear else len(names)
    orbitals = _ORBITALS.get((blocks[1].shape[1] - 1) // step)
    if orbitals is None or (blocks[1].shape[1] - 1) % step:
        raise ValueError("The projected DOS in DOSCAR has an unknown format.")
    projected: dict = {}
    for site, block in zip(run.structure, blocks[1:], strict=True):
        element = projected.setdefault(site.specie.symbol, {})
        for i, orbital in enumerate(orbitals):
            spins = element.setdefault(orbital, {spin: np.zeros(points) for spin in names})
            for j, spin in enumerate(names):
                spins[spin] = spins[spin] + block[:, 1 + i * step + j]
    return energies, fermi, total, projected
