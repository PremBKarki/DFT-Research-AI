"""Phonon bands and DOS written by phonopy (band.yaml and total_dos.dat).

band.yaml is read line by line, because a general YAML reader is slow for large files.
Frequencies are in THz; phonopy writes imaginary frequencies as negative numbers.
"""

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tools.band_analysis import _pretty
from tools.findings import Finding, good, problem, warning

THZ_TO_CM = 33.35641
THZ_TO_MEV = 4.135667696
NOISE = 0.05  # THz; smaller negative values are treated as numerical noise
_FLOAT = re.compile(r"[-+]?\d+\.?\d*(?:[Ee][-+]?\d+)?")


@dataclass
class Phonons:
    qpoints: np.ndarray  # fractional
    distances: np.ndarray
    frequencies: np.ndarray  # [q-point, branch], THz
    breaks: list[int]
    ticks: list[tuple[float, str]]
    atoms: int | None
    lowest: float
    lowest_q: list[float]
    imaginary_points: int
    near_gamma: bool  # all imaginary frequencies are close to Γ
    gamma_acoustic: float | None  # largest size of the three acoustic branches at Γ
    gamma_optical: float | None = None  # lowest other branch at Γ


def read_bands(path: Path) -> Phonons:
    qpoints, distances, rows, labels = [], [], [], {}
    pairs: list[tuple[str, str]] = []
    segments: list[int] = []
    reciprocal: list[list[float]] = []
    atoms = None
    section = ""
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            text = line.strip()
            if line[:1].isalpha():
                section = text.split(":")[0]
                if section == "natom":
                    atoms = int(text.split(":")[1].split()[0])
            elif text.startswith("- q-position:"):
                qpoints.append([float(x) for x in _FLOAT.findall(text.split(":")[1])])
                rows.append([])
            elif not qpoints:
                if section == "segment_nqpoint" and text.startswith("-"):
                    segments.append(int(text[1:]))
                elif section == "reciprocal_lattice" and text.startswith("-"):
                    reciprocal.append(
                        [float(x) for x in _FLOAT.findall(text.split("#")[0][1:])]
                    )
                elif section == "labels" and text.startswith("-"):
                    names = re.findall(r"'([^']*)'|\"([^\"]*)\"", text)
                    if len(names) == 2:
                        pairs.append(tuple(_pretty(a or b) for a, b in names))
            elif text.startswith("distance:"):
                distances.append(float(text.split(":")[1]))
            elif text.startswith("label:"):
                labels[len(qpoints) - 1] = _pretty(text.split(":", 1)[1].strip())
            elif text.startswith("frequency:"):
                rows[-1].append(float(text.split(":")[1]))
    if not rows or not rows[0]:
        raise ValueError("This does not look like a band.yaml file of phonopy.")
    if len({len(row) for row in rows}) != 1 or len(distances) != len(rows):
        raise ValueError("band.yaml is incomplete.")
    q, x, f = np.array(qpoints), np.array(distances), np.array(rows)
    if sum(segments) != len(q):
        segments = [len(q)]
    starts = np.cumsum([0, *segments[:-1]]).tolist()
    ends = [start + size - 1 for start, size in zip(starts, segments, strict=True)]
    if len(pairs) == len(segments):
        for (first, last), start, end in zip(pairs, starts, ends, strict=True):
            labels[start], labels[end] = first, last
    ticks: list[tuple[float, str]] = []
    for i in sorted({*starts, *ends}):
        name = labels.get(i) or ("Γ" if np.allclose(q[i], 0) else
                                 "(" + " ".join(f"{v:.3g}" for v in q[i]) + ")")
        if ticks and abs(ticks[-1][0] - x[i]) < 1e-9:
            if name not in ticks[-1][1].split("|"):
                ticks[-1] = (float(x[i]), f"{ticks[-1][1]}|{name}")
        else:
            ticks.append((float(x[i]), name))
    # Compare q-points inside the first zone: q and q + G are the same.
    size = np.linalg.norm(
        (q - np.round(q)) @ (np.array(reciprocal) if len(reciprocal) == 3 else np.eye(3)), axis=1
    )
    imaginary = f.min(axis=1) < -NOISE
    at_gamma = np.flatnonzero(size < 1e-6)
    place = np.unravel_index(f.argmin(), f.shape)[0]
    return Phonons(
        q, x, f,
        [s for s in starts[1:] if not np.allclose(q[s], q[s - 1])],
        ticks,
        atoms,
        float(f.min()),
        q[place].tolist(),
        int(imaginary.sum()),
        bool(imaginary.any() and size[imaginary].max() < 0.2 * size.max()),
        float(np.sort(np.abs(f[at_gamma]), axis=1)[:, 2].max()) if at_gamma.size else None,
        min((float(row[np.argsort(np.abs(row))[3:]].min()) for row in f[at_gamma]), default=None)
        if f.shape[1] > 3 else None,
    )


def read_dos(path: Path) -> tuple[np.ndarray, np.ndarray]:
    """Read frequency (THz) and DOS from total_dos.dat."""
    try:
        data = np.loadtxt(path, comments="#", ndmin=2)
    except ValueError as error:
        raise ValueError("total_dos.dat could not be read.") from error
    if data.shape[1] < 2 or len(data) < 2:
        raise ValueError("total_dos.dat must have two columns.")
    return data[:, 0], data[:, 1]


def read_folder(folder: Path) -> dict:
    """Read the files that are present. Missing parts are None."""
    bands, dos = folder / "band.yaml", folder / "total_dos.dat"
    if not bands.is_file() and not dos.is_file():
        raise ValueError("band.yaml or total_dos.dat of phonopy is needed.")
    return {
        "bands": read_bands(bands) if bands.is_file() else None,
        "dos": read_dos(dos) if dos.is_file() else None,
    }


def assess(report: dict) -> list[Finding]:
    found: list[Finding] = []
    bands: Phonons | None = report["bands"]
    if bands is not None:
        where = " ".join(f"{value:.3f}" for value in bands.lowest_q)
        if not bands.imaginary_points:
            found.append(good(f"No imaginary frequencies below −{NOISE} THz on this path. This "
                              "supports dynamical stability at 0 K."))
            found.append(warning("Only the q-points on this path were checked. Confirm with the "
                                 "phonon DOS on a full grid."))
        elif bands.gamma_optical is not None and bands.gamma_optical < -NOISE:
            # The three branches closest to zero are the acoustic ones; this is another one.
            found.append(problem(f"An optical branch is imaginary at Γ itself ({bands.gamma_optical:.2f} "
                                 "THz). This is not the usual numerical error of acoustic branches: "
                                 "the atoms want to move inside the same cell. Displace them along "
                                 "this mode and relax again."))
        elif bands.near_gamma and bands.lowest > -1:
            found.append(warning(f"Small imaginary frequencies close to Γ (lowest "
                                 f"{bands.lowest:.2f} THz). In layers this is often numerical: try a "
                                 "larger supercell, tighter EDIFF and the rotational sum rule "
                                 "before you call the material stable or unstable."))
        else:
            found.append(problem(f"Imaginary frequencies at {bands.imaginary_points} q-points; the "
                                 f"lowest is {bands.lowest:.2f} THz at q = ({where}). With converged "
                                 "settings, this means that the structure is dynamically "
                                 "unstable at 0 K."))
        if bands.gamma_acoustic is not None and bands.gamma_acoustic > 0.2:
            found.append(warning(f"The acoustic branches at Γ reach {bands.gamma_acoustic:.2f} THz "
                                 "but should be zero. Check the force accuracy (EDIFF, PREC, "
                                 "ADDGRID)."))
    if report["dos"] is not None:
        frequency, density = report["dos"]
        share = _area(frequency, density, frequency < -NOISE) / max(
            _area(frequency, density, np.isfinite(frequency)), 1e-12
        )
        if share > 1e-3:
            found.append(problem(f"{100 * share:.1f} % of the phonon states have imaginary "
                                 "frequencies."))
        else:
            found.append(good("The phonon DOS shows no significant imaginary part."))
    return found


def _area(x: np.ndarray, y: np.ndarray, chosen: np.ndarray) -> float:
    return float(np.trapezoid(np.where(chosen, y, 0.0), x))
