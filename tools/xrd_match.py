"""Compare a measured powder pattern with calculated patterns of possible crystals."""

import math
import re
from dataclasses import dataclass

import numpy as np

from tools.materials_toolkit import Peak, xrd

SCALES = np.linspace(0.97, 1.03, 49)  # calculated lattice constants are often 1-2 % wrong
_POINTS = 4000  # largest number of points that is compared


@dataclass(frozen=True)
class Match:
    name: str
    similarity: float  # 0 to 1; cosine of the angle between both patterns
    scale: float  # factor for all lattice constants that fits best
    x: np.ndarray
    y: np.ndarray  # calculated pattern, highest point 100


def read_pattern(text: str) -> tuple[np.ndarray, np.ndarray]:
    """Read two columns, 2 theta and intensity. Lines that do not start with two numbers are skipped."""
    rows = {}
    for line in text.splitlines():
        parts = [part for part in re.split(r"[\s,;]+", line.strip()) if part]
        try:
            angle, intensity = float(parts[0]), float(parts[1])
        except (ValueError, IndexError):
            continue
        if math.isfinite(angle) and math.isfinite(intensity) and 0 < angle < 180:
            rows[angle] = intensity
    if len(rows) < 50:
        raise ValueError("The file needs at least 50 lines with an angle 2θ and an intensity. "
                         "A list of peaks is not enough.")
    x = np.array(sorted(rows))
    y = np.array([rows[angle] for angle in x])
    if y.max() <= y.min():
        raise ValueError("All intensities are equal.")
    if x[-1] - x[0] < 10:
        raise ValueError("The pattern must cover at least 10 degrees.")
    return x, y


def remove_background(x: np.ndarray, y: np.ndarray, width: float = 3.0):
    """Return the pattern at equal steps without parts that are broader than `width` degrees."""
    from scipy.ndimage import maximum_filter1d, minimum_filter1d, uniform_filter1d

    points = min(_POINTS, max(500, len(x)))
    even = np.linspace(x[0], x[-1], points)
    values = np.interp(even, x, y)
    size = max(3, round(width / (even[1] - even[0])))
    background = uniform_filter1d(maximum_filter1d(minimum_filter1d(values, size), size), size)
    values = np.clip(values - background, 0, None)
    if values.max() <= 0:
        raise ValueError("No peaks were found above the background.")
    return even, 100 * values / values.max()


def compare(x: np.ndarray, y: np.ndarray, name: str, peaks: list[Peak], wavelength: float,
            width: float) -> Match | None:
    """Find the lattice scale with the best similarity. None if no peak is in the range."""
    strong = [peak for peak in peaks if peak.intensity > 0.3]
    if not strong:
        return None
    spacing = np.array([peak.spacing for peak in strong])
    intensity = np.array([peak.intensity for peak in strong])
    best = None
    for scale in SCALES:
        sine = wavelength / (2 * spacing * scale)
        seen = sine < 1
        angles = np.degrees(2 * np.arcsin(sine[seen]))
        shape = np.exp(-4 * math.log(2) * ((x[:, None] - angles) / width) ** 2) @ intensity[seen]
        size = np.linalg.norm(shape)
        # Peaks outside the measured range leave nothing to compare.
        similarity = float(shape @ y / (size * np.linalg.norm(y))) if shape.max() > 1e-3 else 0.0
        if best is None or similarity > best[0]:
            best = similarity, float(scale), shape
    similarity, scale, shape = best
    if similarity <= 0:
        return None
    return Match(name, similarity, scale, x, 100 * shape / shape.max())


def match(x: np.ndarray, y: np.ndarray, structures: dict[str, object], wavelength: float,
          width: float = 0.3) -> tuple[list[Match], dict[str, str]]:
    """Return the crystals in order of similarity, and the reason for each one left out."""
    from tools.structure_analyzer import StructureError

    # A larger range than measured, because the scale moves peaks in and out.
    first, last = max(1.0, x[0] * 0.95), min(179.0, x[-1] * 1.06)
    found, left_out = [], {}
    for name, structure in structures.items():
        try:
            result = compare(x, y, name, xrd(structure, wavelength, first, last), wavelength, width)
        except StructureError as error:
            left_out[name] = str(error)
            continue
        if result is None:
            left_out[name] = "No calculated peak lies in the measured range."
        else:
            found.append(result)
    return sorted(found, key=lambda m: -m.similarity), left_out
