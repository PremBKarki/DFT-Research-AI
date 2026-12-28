"""Elastic constants, moduli and mechanical stability.

Matrices use the Voigt order xx, yy, zz, yz, zx, xy. Stability conditions follow
F. Mouhat and F.-X. Coudert, Phys. Rev. B 90, 224104 (2014).
"""

import re
from pathlib import Path

import numpy as np

from tools.findings import Finding, good, problem, warning

_VASP_ORDER = [0, 1, 2, 4, 5, 3]  # VASP prints xx, yy, zz, xy, yz, zx
_FLOAT = re.compile(r"[-+]?\d+\.\d+")
PUGH_LIMIT = 1.75  # bulk / shear modulus; higher means ductile
SYSTEMS = (
    "cubic", "hexagonal", "trigonal", "tetragonal", "orthorhombic", "monoclinic", "triclinic"
)


def read_elastic(folder: Path) -> tuple[np.ndarray, object]:
    """Return the relaxed-ion matrix in GPa and the starting structure from OUTCAR."""
    path = folder / "OUTCAR"
    if not path.is_file():
        raise ValueError("OUTCAR is needed for elastic constants.")
    matrix: list[list[float]] = []
    names, counts, lattice, positions = [], [], [], []
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if "VRHFIN =" in line:
                names.append(line.split("=")[1].split(":")[0].strip())
            elif "ions per type =" in line and not counts:
                counts = [int(word) for word in line.split("=")[1].split()]
            elif "direct lattice vectors" in line and not lattice:
                lattice = [_floats(next(lines, ""))[:3] for _ in range(3)]
            elif "position of ions in fractional coordinates" in line and not positions:
                positions = [_floats(next(lines, ""))[:3] for _ in range(sum(counts))]
            elif "TOTAL ELASTIC MODULI (kBar)" in line:
                next(lines, None)
                next(lines, None)
                matrix = [_floats(next(lines, "")) for _ in range(6)]
    if not matrix:
        raise ValueError("OUTCAR has no elastic constants. They need IBRION = 6 and ISIF = 3, and "
                         "are written at the end of the run.")
    if any(len(row) != 6 for row in matrix):
        raise ValueError("The table of elastic constants is incomplete.")
    order = np.ix_(_VASP_ORDER, _VASP_ORDER)
    from pymatgen.core import Structure

    species = [n for n, count in zip(names, counts, strict=False) for _ in range(count)]
    try:
        structure = Structure(lattice, species, positions)
    except (ValueError, TypeError, IndexError) as error:
        raise ValueError("The structure in OUTCAR could not be read.") from error
    return check_matrix(np.array(matrix)[order] / 10), structure


def _floats(line: str) -> list[float]:
    return [float(word) for word in _FLOAT.findall(line)]


def parse_matrix(text: str) -> np.ndarray:
    """Read a 6 x 6 matrix in GPa that the user typed."""
    try:
        rows = [[float(w) for w in re.split(r"[,\s]+", line.strip())]
                for line in text.strip().splitlines() if line.strip()]
    except ValueError as error:
        raise ValueError("Use numbers only: six rows with six values.") from error
    if len(rows) != 6 or any(len(row) != 6 for row in rows):
        raise ValueError("Enter six rows with six values.")
    return check_matrix(np.array(rows))


def check_matrix(matrix: np.ndarray) -> np.ndarray:
    """Reject a matrix that is not symmetric, else remove small rounding differences."""
    if not np.isfinite(matrix).all():
        raise ValueError("The matrix has a value that is not a number.")
    if np.abs(matrix - matrix.T).max() > 0.05 * np.abs(matrix).max():
        raise ValueError("The matrix is not symmetric (C12 must equal C21, and so on).")
    return (matrix + matrix.T) / 2


# Bulk ----------------------------------------------------------------------------------


def moduli(c: np.ndarray) -> dict:
    """Voigt, Reuss and Hill averages for a polycrystal, in GPa."""
    s = np.linalg.inv(c)

    def sums(m):
        diagonal, off = m[0, 0] + m[1, 1] + m[2, 2], m[0, 1] + m[1, 2] + m[0, 2]
        return diagonal, off, m[3, 3] + m[4, 4] + m[5, 5]

    d, o, t = sums(c)
    bulk_v, shear_v = (d + 2 * o) / 9, (d - o + 3 * t) / 15
    d, o, t = sums(s)
    bulk_r, shear_r = 1 / (d + 2 * o), 15 / (4 * d - 4 * o + 3 * t)
    bulk, shear = (bulk_v + bulk_r) / 2, (shear_v + shear_r) / 2
    return {
        "bulk_voigt": bulk_v,
        "bulk_reuss": bulk_r,
        "bulk_hill": bulk,
        "shear_voigt": shear_v,
        "shear_reuss": shear_r,
        "shear_hill": shear,
        "young_hill": 9 * bulk * shear / (3 * bulk + shear),
        "poisson_hill": (3 * bulk - 2 * shear) / (2 * (3 * bulk + shear)),
        "pugh_ratio": bulk / shear,
        "universal_anisotropy": 5 * shear_v / shear_r + bulk_v / bulk_r - 6,
    }


def ductility(pugh_ratio: float) -> str:
    """The verdict of Pugh's criterion in words."""
    side, verdict = ("above", "ductile") if pugh_ratio > PUGH_LIMIT else ("not above", "brittle")
    return (f"Bulk / shear = {pugh_ratio:.3f} is {side} {PUGH_LIMIT}, so Pugh's criterion "
            f"predicts {verdict} behaviour. This is an empirical guide, not proof.")


def conditions(c: np.ndarray, system: str) -> list[tuple[str, bool]]:
    """Stability conditions of a crystal system. Empty if only the general test applies."""
    c11, c12, c13, c33, c44, c66 = c[0, 0], c[0, 1], c[0, 2], c[2, 2], c[3, 3], c[5, 5]
    if system == "cubic":
        return [("C11 > |C12|", c11 > abs(c12)), ("C11 + 2 C12 > 0", c11 + 2 * c12 > 0),
                ("C44 > 0", c44 > 0)]
    uniaxial = [("C11 > |C12|", c11 > abs(c12)),
                ("2 C13² < C33 (C11 + C12)", 2 * c13**2 < c33 * (c11 + c12)),
                ("C44 > 0", c44 > 0)]
    if system == "hexagonal":
        return uniaxial
    if system == "tetragonal":
        c16 = c[0, 5]
        return [*uniaxial, ("C66 > 0", c66 > 0),
                ("2 C16² < C66 (C11 − C12)", 2 * c16**2 < c66 * (c11 - c12))]
    if system == "trigonal":
        c14, c15 = c[0, 3], c[0, 4]
        return [*uniaxial,
                ("2 (C14² + C15²) < C44 (C11 − C12)",
                 2 * (c14**2 + c15**2) < c44 * (c11 - c12))]
    if system == "orthorhombic":
        c22, c23 = c[1, 1], c[1, 2]
        determinant = (c11 * c22 * c33 + 2 * c12 * c13 * c23
                       - c11 * c23**2 - c22 * c13**2 - c33 * c12**2)
        return [("C11 > 0", c11 > 0), ("C11 C22 > C12²", c11 * c22 > c12**2),
                ("C11 C22 C33 + 2 C12 C13 C23 − C11 C23² − C22 C13² − C33 C12² > 0",
                 determinant > 0),
                ("C44, C55, C66 > 0", min(c44, c[4, 4], c66) > 0)]
    return []


def fits_symmetry(c: np.ndarray, system: str) -> bool:
    """Check that the matrix has the form which the conditions of the system assume."""
    limit = 0.05 * np.abs(c).max()

    def same(*pairs):
        return all(abs(a - b) < limit for a, b in pairs)

    shear = c[:3, 3:]  # coupling of stretch and shear
    if system == "cubic":
        return same((c[0, 0], c[1, 1]), (c[0, 0], c[2, 2]), (c[0, 1], c[0, 2]),
                    (c[0, 1], c[1, 2]), (c[3, 3], c[4, 4]), (c[3, 3], c[5, 5])
                    ) and np.abs(shear).max() < limit
    if system in ("hexagonal", "trigonal", "tetragonal"):
        basic = same((c[0, 0], c[1, 1]), (c[0, 2], c[1, 2]), (c[3, 3], c[4, 4]))
        if system == "tetragonal":
            return basic
        basic = basic and same((c[5, 5], (c[0, 0] - c[0, 1]) / 2))
        return basic and (system == "trigonal" or np.abs(shear).max() < limit)
    return system != "orthorhombic" or np.abs(shear).max() < limit


def assess(c: np.ndarray, system: str) -> tuple[list[Finding], list[tuple[str, bool]]]:
    """Return findings and the symmetry conditions that were tested."""
    lowest = float(np.linalg.eigvalsh(c).min())
    found = []
    if lowest > 0:
        found.append(good("Mechanically stable: every eigenvalue of the elastic matrix is "
                          f"positive (lowest {lowest:.1f} GPa)."))
    else:
        found.append(problem("Mechanically unstable: the elastic matrix has a negative or zero "
                             f"eigenvalue ({lowest:.1f} GPa)."))
    tests = conditions(c, system)
    if tests and not fits_symmetry(c, system):
        found.append(warning(f"The matrix does not have the form expected for a {system} crystal in "
                             "standard orientation, so its special conditions were not used. The "
                             "eigenvalue test is still valid."))
        tests = []
    return found, tests


# Layers --------------------------------------------------------------------------------


def layer_constants(c: np.ndarray, height: float) -> dict:
    """In-plane constants in N/m: C(GPa) times the cell height, so vacuum cancels."""
    c2 = c[np.ix_([0, 1, 5], [0, 1, 5])] * height * 0.1
    s2 = np.linalg.inv(c2)
    return {
        "C11": c2[0, 0],
        "C22": c2[1, 1],
        "C12": c2[0, 1],
        "C66": c2[2, 2],
        "young_x": 1 / s2[0, 0],
        "young_y": 1 / s2[1, 1],
        "shear": 1 / s2[2, 2],
        "poisson_xy": -s2[0, 1] / s2[0, 0],
        "poisson_yx": -s2[0, 1] / s2[1, 1],
        "layer_modulus": (c2[0, 0] + c2[1, 1] + 2 * c2[0, 1]) / 4,
        "lowest_eigenvalue": float(np.linalg.eigvalsh(c2).min()),
    }


def assess_layer(values: dict) -> tuple[list[Finding], list[tuple[str, bool]]]:
    tests = [
        ("C11 > 0", values["C11"] > 0),
        ("C11 C22 > C12²", values["C11"] * values["C22"] > values["C12"] ** 2),
        ("C66 > 0", values["C66"] > 0),
    ]
    if values["lowest_eigenvalue"] > 0:
        found = [good("The layer is mechanically stable in its plane.")]
    else:
        found = [problem("The layer is mechanically unstable in its plane.")]
    found.append(warning("Constants along the vacuum have no meaning for a layer and are left "
                         "out. Bending is not tested: check the phonons too."))
    return found, tests
