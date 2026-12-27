"""Bands and DOS of Quantum ESPRESSO.

data-file-schema.xml (from the .save folder) has structure, k-points and energies of every state.
dos.x writes *.dos, and projwfc.x writes one *.pdos_atm# file for each atom and orbital.
"""

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

XML = "data-file-schema.xml"
FILES = (XML, "*.dos", "*.pdos_atm#*", "*.in")
HARTREE = 27.211386245988  # eV (CODATA 2018)
BOHR = 0.529177210903  # angstrom (CODATA 2018)
_PDOS = re.compile(r"pdos_atm#\d+\(([A-Z][a-z]?)\w*\)_wfc#\d+\(([spdf])")


def _open(folder: Path):
    try:
        return ET.parse(folder / XML).getroot()
    except (ET.ParseError, OSError) as error:
        raise ValueError(f"{XML} is missing, incomplete or damaged.") from error


def _floats(text: str | None) -> list[float]:
    return [float(word) for word in (text or "").split()]


def _true(node, name: str) -> bool:
    return (node.findtext(name) or "").strip().lower() == "true"


def read_run(folder: Path) -> dict:
    """Return structure, bands, Fermi energy, moment and settings. Energies are in eV."""
    from pymatgen.core import Lattice, Structure

    root = _open(folder)
    try:
        atoms, bands = root.find("output/atomic_structure"), root.find("output/band_structure")
        cell = np.array([_floats(atoms.findtext(f"cell/a{i}")) for i in (1, 2, 3)])  # bohr
        names = [re.match(r"[A-Z][a-z]?", a.get("name"))[0] for a in atoms.iterfind("atomic_positions/atom")]
        places = [_floats(a.text) for a in atoms.iterfind("atomic_positions/atom")]
        structure = Structure(Lattice(cell * BOHR), names, np.array(places) * BOHR,
                              coords_are_cartesian=True)
        points = bands.findall("ks_energies")
        spin = _true(bands, "lsda")
        noncollinear = _true(bands, "noncolin") or _true(bands, "spinorbit")
        # Written in units of 2 pi / alat; k . a gives the fractional coordinates.
        cartesian = np.array([_floats(p.findtext("k_point")) for p in points])
        kpoints = cartesian @ cell.T / float(atoms.get("alat"))
        weights = np.array([float(p.find("k_point").get("weight")) for p in points])
        values = np.array([_floats(p.findtext("eigenvalues")) for p in points]) * HARTREE
        electrons = float(bands.findtext("nelec"))
        up = int(bands.findtext("nbnd_up") or 0) if spin else values.shape[1]
        if spin and not up:
            up = values.shape[1] // 2
        fermi = bands.findtext("fermi_energy") or bands.findtext("highestOccupiedLevel")
        calculation = (root.findtext("input/control_variables/calculation") or "").strip()
        functional = (root.findtext("output/dft/functional") or "").strip()
        cutoff = float(root.findtext("output/basis_set/ecutwfc")) * 2  # Hartree -> Ry
        moment = root.findtext("output/magnetization/total")
    except (AttributeError, TypeError, ValueError, IndexError) as error:
        raise ValueError(f"{XML} is incomplete or has an unknown format.") from error
    if not len(points):
        raise ValueError(f"{XML} has no bands.")
    if root.find("output/dft/dftU") is not None:
        functional += " + U"
    if vdw := (root.findtext("output/dft/vdW/vdw_corr") or "").strip():
        functional += f" + {vdw}"
    creator = root.find("general_info/creator")
    return {
        "structure": structure, "kpoints": kpoints, "weights": weights, "electrons": electrons,
        "energies": {"up": values[:, :up], "down": values[:, up:]} if spin else {"all": values},
        "noncollinear": noncollinear, "is_path": calculation == "bands",
        "fermi": float(fermi) * HARTREE if fermi else None,
        # In nscf and bands runs the moment is not calculated; the file then has zero.
        "moment": float(moment) if spin and moment and calculation not in ("nscf", "bands") else None,
        "settings": {
            "formula": structure.composition.reduced_formula, "atoms": len(structure),
            "Quantum ESPRESSO": creator.get("VERSION") if creator is not None else None,
            "calculation": calculation, "functional": functional, "ecutwfc (Ry)": cutoff,
            "ISPIN": 2 if spin else 1, "spin-orbit coupling": _true(bands, "spinorbit"),
            "k-points in file": len(points),
        },
    }


def read_labels(folder: Path) -> list[tuple[list[float], str]]:
    """Names after ! in a K_POINTS crystal_b list, as written by this app."""
    for path in sorted(folder.glob("*.in")):
        text = path.read_text(encoding="utf-8", errors="replace")
        if match := re.search(r"^\s*K_POINTS\W+crystal_b\W*\n(.*?)(?=^\s*[A-Z&]|\Z)", text, re.M | re.S | re.I):
            found = re.findall(r"^\s*(\S+)\s+(\S+)\s+(\S+)\s+\d+\s*!\s*(\S+)", match[1], re.M)
            try:
                return [([float(x) for x in row[:3]], "Γ" if row[3] == "Gamma" else row[3])
                        for row in found]
            except ValueError:
                return []
    return []


def _table(path: Path) -> tuple[str, np.ndarray]:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    rows = []
    for line in lines[1:]:
        if line.strip():
            try:
                rows.append([float(re.sub(r"(\d)([-+]\d{3})$", r"\1E\2", w)) for w in line.split()])
            except ValueError:
                raise ValueError(f"{path.name} has a line that is not made of numbers.") from None
    if len(rows) < 2 or len({len(row) for row in rows}) != 1:
        raise ValueError(f"{path.name} is incomplete.")
    return lines[0], np.array(rows)


def read_dos(folder: Path) -> tuple[np.ndarray, float, dict, dict]:
    """Return energies (not shifted), Fermi energy, total DOS and element -> orbital -> spin."""
    paths = sorted(folder.glob("*.dos"))
    if len(paths) != 1:
        raise ValueError("The folder must have one *.dos file of dos.x.")
    head, table = _table(paths[0])
    match = re.search(r"EFermi\s*=\s*([-+.\d]+)", head)
    if match is None:
        raise ValueError(f"{paths[0].name} does not state one Fermi energy.")
    energies = table[:, 0]
    spin = "dosup" in head
    total = {"up": table[:, 1], "down": table[:, 2]} if spin else {"all": table[:, 1]}
    projected: dict = {}
    for path in sorted(folder.glob("*.pdos_atm#*")):
        name = _PDOS.search(path.name)
        head, table = _table(path)
        if name is None or " ik" in head:
            raise ValueError(f"{path.name}: this kind of projected DOS is not supported.")
        columns = [table[:, 1], table[:, 2]] if "ldosup" in head else [table[:, 1]]
        if not spin:
            columns = [sum(columns)]
        elif len(columns) == 1:
            raise ValueError(f"{path.name} and {paths[0].name} come from different runs.")
        orbital = projected.setdefault(name[1], {}).setdefault(
            name[2], {s: np.zeros(len(energies)) for s in total})
        for s, column in zip(total, columns, strict=True):
            # projwfc.x can use another energy grid than dos.x.
            orbital[s] = orbital[s] + np.interp(energies, table[:, 0], column, 0.0, 0.0)
    order = {e: {o: projected[e][o] for o in "spdf" if o in projected[e]} for e in projected}
    return energies, float(match[1]), total, order
