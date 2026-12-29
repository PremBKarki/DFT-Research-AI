"""Band structure and band gap from vasprun.xml or EIGENVAL.

The gap is found by counting electrons: with N electrons per cell, the N lowest states at
every k-point are filled. This does not need the Fermi energy, which is unreliable in a
band-structure run because its k-points lie only on lines.
"""

from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

from tools import qe_files, vasp_text
from tools.findings import Finding, good, warning
from tools.vasp_reader import open_vasprun, run_settings

TOUCHING = 1e-3  # eV; a smaller gap or overlap cannot be told from zero


@dataclass
class Gap:
    kind: str  # "gap", "touching" or "metal"
    gap: float | None = None  # eV
    vbm: float | None = None  # eV, not shifted
    cbm: float | None = None
    vbm_k: list[float] | None = None  # fractional coordinates
    cbm_k: list[float] | None = None
    direct: bool | None = None
    direct_gap: float | None = None  # smallest gap at one k-point, eV


@dataclass
class Bands:
    kpoints: np.ndarray  # fractional, one row per k-point
    distances: np.ndarray  # 1/angstrom along the path
    breaks: list[int]  # index where a new, unconnected part starts
    ticks: list[tuple[float, str]]
    energies: dict[str, np.ndarray]  # spin -> [k-point, band], eV, not shifted
    fermi: float | None
    electrons: float
    is_path: bool
    gap: Gap
    spin_gaps: dict[str, float | None]  # gap of each spin around the Fermi energy
    settings: dict = field(default_factory=dict)
    fermi_given: bool = False  # entered by the user, from a static run
    source: str = "vasprun.xml"


def find_gap(
    energies: dict[str, np.ndarray], electrons: float, capacity: int, kpoints: np.ndarray
) -> Gap:
    """Find the gap by filling the lowest states. `capacity` is electrons per state."""
    filled = electrons / capacity
    if abs(filled - round(filled)) > 1e-3:
        return Gap("metal")  # a partly filled band
    # Spin-up and spin-down states at one k-point fill in order of energy.
    states = np.sort(np.concatenate(list(energies.values()), axis=1), axis=1)
    count = round(filled)
    if not 0 < count < states.shape[1]:
        raise ValueError("The file has no empty bands, so the gap is unknown. Increase NBANDS.")
    top, bottom = states[:, count - 1], states[:, count]
    v, c = int(top.argmax()), int(bottom.argmin())
    gap = float(bottom[c] - top[v])
    if gap < -TOUCHING:
        return Gap("metal")
    # Several k-points can share an edge; the gap is direct if any one has both.
    both = (top > top[v] - TOUCHING) & (bottom < bottom[c] + TOUCHING)
    if both.any():
        v = c = int(both.argmax())
    return Gap(
        "gap" if gap > TOUCHING else "touching",
        max(gap, 0.0),
        float(top.max()),
        float(bottom.min()),
        kpoints[v].tolist(),
        kpoints[c].tolist(),
        bool(both.any()),
        float((bottom - top).min()),
    )


def spin_gap(energies: np.ndarray, fermi: float) -> float | None:
    """Gap of one spin around the Fermi energy, or None if a band crosses it."""
    low, high = energies.min(axis=0), energies.max(axis=0)
    if ((low < fermi) & (high > fermi)).any() or not (low >= fermi).any():
        return None
    below = high[high <= fermi]
    return float(low[low >= fermi].min() - below.max()) if below.size else None


def path_distances(kpoints: np.ndarray, reciprocal: np.ndarray) -> tuple[np.ndarray, list[int]]:
    """Return distances along the path and the places where it jumps."""
    steps = np.linalg.norm(np.diff(kpoints, axis=0) @ reciprocal, axis=1)
    breaks = []
    for i, step in enumerate(steps):
        near = [steps[j] for j in (i - 1, i + 1) if 0 <= j < len(steps)]
        # A jump is much longer than the steps on both sides of it.
        if len(steps) > 3 and step > 4 * max(near) and step > 1e-6:
            breaks.append(i + 1)
    steps[[i - 1 for i in breaks]] = 0.0
    return np.concatenate([[0.0], np.cumsum(steps)]), breaks


def read_labels(text: str) -> list[tuple[list[float], str]]:
    """Return coordinates and names of labelled points in KPOINTS."""
    labels = []
    lines = text.splitlines()
    if len(lines) < 4 or any(
        line.strip().lower().startswith("c") for line in lines[2:4] if line.strip()[:1].isalpha()
    ):
        return []  # Cartesian coordinates are not matched
    line_mode = lines[2].strip().lower().startswith("l")
    for line in lines[4 if line_mode else 3 :]:
        words = line.replace("!", " ").split()
        try:
            point = [float(word) for word in words[:3]]
        except ValueError:
            continue
        name = [word for word in words[3:] if not _is_number(word)]
        if len(point) == 3 and name:
            labels.append((point, _pretty(name[0])))
    return labels


def _is_number(word: str) -> bool:
    try:
        float(word)
    except ValueError:
        return False
    return True


def _pretty(name: str) -> str:
    name = name.strip("$'\"").lstrip("\\")
    return {"GAMMA": "Γ", "G": "Γ", "DELTA": "Δ", "SIGMA": "Σ", "LAMBDA": "Λ"}.get(
        name.upper(), name.replace("_", "")
    )


def _ticks(kpoints, distances, breaks, labels) -> list[tuple[float, str]]:
    """Name the corners of the path. Corners without a name show their coordinates."""
    steps = np.diff(kpoints, axis=0)
    corners = {0, len(kpoints) - 1, *breaks, *(i - 1 for i in breaks)}
    for i in range(1, len(kpoints) - 1):
        before, after = steps[i - 1], steps[i]
        size = np.linalg.norm(before) * np.linalg.norm(after)
        if size < 1e-12 or before @ after < size * (1 - 1e-6):
            corners.add(i)
    for i, point in enumerate(kpoints):
        if any(np.allclose(point, known, atol=1e-4) for known, _ in labels):
            corners.add(i)
    ticks: list[tuple[float, str]] = []
    for i in sorted(corners):
        name = next((n for p, n in labels if np.allclose(kpoints[i], p, atol=1e-4)), None)
        if name is None:
            zero = np.allclose(kpoints[i], 0)
            name = "Γ" if zero else "(" + " ".join(f"{x:.3g}" for x in kpoints[i]) + ")"
        place = float(distances[i])
        if ticks and abs(ticks[-1][0] - place) < 1e-9:
            if name not in ticks[-1][1].split("|"):
                ticks[-1] = (place, f"{ticks[-1][1]}|{name}")
        else:
            ticks.append((place, name))
    return ticks


def read_bands(folder: Path) -> Bands:
    """Read vasprun.xml, or EIGENVAL with OUTCAR. The point names come from KPOINTS."""
    if (folder / "vasprun.xml").is_file():
        source, raw = "vasprun.xml", _from_vasprun(folder / "vasprun.xml")
    elif (folder / qe_files.XML).is_file():
        source, raw = f"{qe_files.XML} of Quantum ESPRESSO", _from_qe(folder)
    else:
        source, raw = "EIGENVAL and OUTCAR", _from_text(folder)
    kpoints, weights, energies, is_path, electrons, noncollinear, fermi, structure, settings = raw
    extra = weights < 1e-10
    everywhere, every_point = energies, kpoints  # a band edge can also lie on the regular grid
    if extra.any() and not extra.all():  # hybrid functionals: the path has zero weight
        kpoints = kpoints[extra]
        energies = {spin: values[extra] for spin, values in energies.items()}
        is_path = True
    capacity = 1 if len(energies) == 2 or noncollinear else 2
    reciprocal = np.array(structure.lattice.reciprocal_lattice.matrix)
    distances, breaks = path_distances(kpoints, reciprocal)
    text = folder / "KPOINTS"
    labels = (
        read_labels(text.read_text(encoding="utf-8", errors="replace"))
        if text.is_file() else qe_files.read_labels(folder)
    )
    return Bands(
        kpoints,
        distances,
        breaks,
        _ticks(kpoints, distances, breaks, labels) if is_path else [],
        energies,
        fermi,
        electrons,
        is_path,
        find_gap(everywhere, electrons, capacity, every_point),
        {s: spin_gap(e, fermi) for s, e in everywhere.items()} if fermi is not None else {},
        settings,
        source=source,
    )


def _from_vasprun(path: Path) -> tuple:
    data = open_vasprun(path, dos=True, eigenvalues=True)  # the DOS part has the Fermi energy
    if not data.eigenvalues:
        raise ValueError("vasprun.xml has no eigenvalues.")
    kpoints = np.array(data.actual_kpoints, dtype=float)
    weights = np.array(data.actual_kpoints_weights, dtype=float)
    names = {1: "up", -1: "down"}
    energies = {names[int(s)]: np.array(v)[:, :, 0] for s, v in data.eigenvalues.items()}
    if len(energies) == 1:
        energies = {"all": next(iter(energies.values()))}
    style = getattr(data.kpoints.style, "name", str(data.kpoints.style))
    is_path = bool(
        len(kpoints) > 3
        and style.lower() not in ("gamma", "monkhorst", "automatic")
        and np.allclose(weights, weights[0])
    )
    return (
        kpoints, weights, energies, is_path, float(data.parameters["NELECT"]),
        bool(data.parameters.get("LNONCOLLINEAR") or data.parameters.get("LSORBIT")),
        float(data.efermi) if data.efermi is not None else None,
        data.final_structure, run_settings(data),
    )


def _from_qe(folder: Path) -> tuple:
    run = qe_files.read_run(folder)
    return tuple(run[name] for name in (
        "kpoints", "weights", "energies", "is_path", "electrons", "noncollinear", "fermi",
        "structure", "settings",
    ))


def _from_text(folder: Path) -> tuple:
    if not (folder / "EIGENVAL").is_file():
        raise ValueError("vasprun.xml, or EIGENVAL with OUTCAR and POSCAR, or data-file-schema.xml of "
                         "Quantum ESPRESSO is needed for the band structure.")
    run = vasp_text.read_run(folder)
    kpoints, weights, energies = vasp_text.read_eigenval(folder, run)
    return (
        kpoints, weights, energies, vasp_text.is_path(folder, weights), run.electrons,
        run.noncollinear, run.fermi, run.structure, run.settings,
    )


def with_fermi(bands: Bands, fermi: float) -> Bands:
    """Use the Fermi energy of another run, e.g. the static run."""
    gaps = {spin: spin_gap(values, fermi) for spin, values in bands.energies.items()}
    return replace(bands, fermi=fermi, spin_gaps=gaps, fermi_given=True)


def assess(bands: Bands) -> list[Finding]:
    found: list[Finding] = []
    gap = bands.gap
    if gap.kind == "metal":
        found.append(good("Metallic: filled and empty bands overlap in energy."))
        gapped = [spin for spin, value in bands.spin_gaps.items() if value]
        if len(bands.energies) == 2 and len(gapped) == 1:
            found.append(good(f"Only one spin conducts here: spin {gapped[0]} has a gap of "
                              f"{bands.spin_gaps[gapped[0]]:.3f} eV. This suggests a half-metal; "
                              "check it with a dense k-point grid."))
        if bands.is_path and not bands.fermi_given:
            found.append(warning("The Fermi energy of a band-structure run comes from points on "
                                 "lines only. For a metal, enter the Fermi energy of the "
                                 "static run with the same settings."))
    elif gap.kind == "touching":
        found.append(warning("Filled and empty bands touch, so the gap is zero at this accuracy. "
                             "Check it with more k-points and spin-orbit coupling."))
    else:
        found.append(good(f"{'Direct' if gap.direct else 'Indirect'} gap of {gap.gap:.3f} eV."))
        if bands.fermi is not None and not gap.vbm - 0.05 <= bands.fermi <= gap.cbm + 0.05:
            found.append(warning("The Fermi energy used lies outside the gap. The gap does "
                                 "not depend on it, but check NELECT and the charge density."))
        found.append(warning("Only the k-points of this run were checked. A band edge between "
                             "or away from them would make the true gap smaller."))
        if str(bands.settings.get("functional", "")).upper() in ("GGA", "PBE", "LDA", "PBESOL"):
            found.append(warning("LDA and GGA functionals usually give band gaps that are too "
                                 "small. Hybrid functionals or GW are more accurate."))
    return found
