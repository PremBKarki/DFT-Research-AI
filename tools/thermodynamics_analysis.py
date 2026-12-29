"""Harmonic thermodynamic properties from phonopy files.

Values are per mole of the cell that phonopy used: kJ/mol and J/(K mol).
"""

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tools.findings import Finding, good, problem, warning
from tools.phonon_analysis import NOISE, read_dos

GAS = 8.314462618  # J/(K mol)
H_OVER_K = 47.99243073  # K per THz
KJ_PER_EV = 96.48533212
ACOUSTIC = 3  # modes with zero frequency at Γ, which phonopy always leaves out


@dataclass
class Thermal:
    source: str
    temperature: np.ndarray  # K
    free_energy: np.ndarray  # kJ/mol
    entropy: np.ndarray  # J/(K mol)
    heat_capacity: np.ndarray  # J/(K mol), constant volume
    zero_point: float  # kJ/mol
    atoms: float  # in the cell; from the DOS it is an integral
    imaginary_share: float | None  # part of the DOS; None if not known
    left_out: int = 0  # modes that phonopy left out and that can be the acoustic ones at Γ


def read_folder(folder: Path) -> Thermal:
    if (path := folder / "thermal_properties.yaml").is_file():
        return read_yaml(path)
    if (path := folder / "total_dos.dat").is_file():
        return from_dos(*read_dos(path))
    raise ValueError("thermal_properties.yaml or total_dos.dat of phonopy is needed.")


def read_yaml(path: Path) -> Thermal:
    keys = ("temperature", "free_energy", "entropy", "heat_capacity")
    columns: dict[str, list[float]] = {key: [] for key in keys}
    head: dict[str, float] = {}
    units: dict[str, str] = {}
    started = False
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            match = re.match(r"\s*(?:- )?(\w+):\s*(\S*)", line)
            if not match:
                continue
            key, value = match.groups()
            if key == "thermal_properties":
                started = True
            elif not started and key in keys:
                units[key] = value
            else:
                try:
                    number = float(value)
                except ValueError:
                    continue
                if started and key in columns:
                    columns[key].append(number)
                elif not started:
                    head[key] = number
    if units.get("free_energy", "kJ/mol") != "kJ/mol" or "natom" not in head:
        raise ValueError("This does not look like thermal_properties.yaml of phonopy.")
    if len({len(values) for values in columns.values()}) != 1 or len(columns["entropy"]) < 2:
        raise ValueError("thermal_properties.yaml is incomplete.")
    t, f, s, c = (np.array(columns[key]) for key in keys)
    if not all(np.isfinite(values).all() for values in (t, f, s, c)):
        raise ValueError("thermal_properties.yaml has values that are not numbers. This often means "
                         "imaginary frequencies.")
    zero = head.get("zero_point_energy", f[0] if t[0] == 0 else np.nan)
    total = head.get("num_modes")
    used = head.get("num_integrated_modes")
    share, acoustic = None, 0
    if total and used is not None:
        missing = round(total - used)
        # Only a mesh that contains Γ has them; three modes are too few to change the results.
        acoustic = min(missing, ACOUSTIC)
        share = (missing - acoustic) / total
    return Thermal(path.name, t, f, s, c, float(zero), head["natom"], share, acoustic)


def from_dos(frequency: np.ndarray, density: np.ndarray, highest: float = 1000.0) -> Thermal:
    """Integrate the harmonic formulas over the phonon DOS (states per THz and cell)."""
    whole = np.trapezoid(density, frequency)
    if whole <= 0:
        raise ValueError("The phonon DOS is empty.")
    imaginary = np.trapezoid(np.where(frequency < -NOISE, density, 0), frequency) / whole
    # Frequencies near zero give infinite terms but carry almost no states.
    used = frequency > 1e-3
    nu, g = frequency[used], density[used]
    temperature = np.arange(0, highest + 1, 10.0)
    zero = np.trapezoid(g * nu, nu) / 2 * H_OVER_K * GAS / 1000
    free, entropy, heat = [zero], [0.0], [0.0]
    for t in temperature[1:]:
        x = np.minimum(H_OVER_K * nu / t, 700)
        occupied = 1 / np.expm1(x)
        logarithm = np.log(-np.expm1(-x))
        free.append(zero + np.trapezoid(g * logarithm, nu) * GAS * t / 1000)
        entropy.append(np.trapezoid(g * (x * occupied - logarithm), nu) * GAS)
        heat.append(np.trapezoid(g * x**2 * occupied * (occupied + 1), nu) * GAS)
    return Thermal("total_dos.dat", temperature, np.array(free), np.array(entropy),
                   np.array(heat), float(zero), float(whole / 3), float(imaginary))


def at(data: Thermal, temperature: float) -> dict[str, float]:
    if not data.temperature[0] <= temperature <= data.temperature[-1]:
        raise ValueError("This temperature is outside the range of the file.")
    return {
        name: float(np.interp(temperature, data.temperature, getattr(data, name)))
        for name in ("free_energy", "entropy", "heat_capacity")
    }


def assess(data: Thermal) -> list[Finding]:
    found = []
    limit = 3 * data.atoms * GAS
    share = data.imaginary_share
    if share is not None and share > 1e-3:
        found.append(problem(f"{100 * share:.1f} % of the phonon states have imaginary frequencies and "
                             "are left out. The results are not valid for an unstable structure."))
    elif share is None:
        found.append(warning("This file does not say whether there are imaginary frequencies. Check "
                             "the phonon bands on the Dynamical Properties page first."))
    elif data.left_out:
        found.append(good(f"phonopy left out {data.left_out} of the phonon states. Up to three are normal: "
                          "the acoustic modes at Γ have zero frequency. Imaginary frequencies would "
                          "show in the phonon bands."))
    if data.source == "total_dos.dat" and abs(data.atoms - round(data.atoms)) > 0.03 * data.atoms:
        found.append(warning(f"The phonon DOS adds up to {data.atoms:.2f} atoms, not a whole number. Use "
                             "a wider frequency range or a finer step."))
    if data.heat_capacity.max() > 1.01 * limit:
        found.append(problem("The heat capacity is above the classical limit of 3 R per atom."))
    else:
        found.append(good("The heat capacity stays below the classical limit of 3 R per atom "
                          f"({limit:.1f} J/(K mol))."))
    found.append(warning("Only lattice vibrations at fixed volume are included. Metals also have an "
                         "electronic part, and thermal expansion needs calculations at several "
                         "volumes."))
    return found
