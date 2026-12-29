"""Transport coefficients from BoltzTraP or BoltzTraP2, and 2D carrier mobility.

Both programs assume one constant relaxation time tau and write sigma/tau and kappa/tau.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tools.findings import Finding, warning

RYDBERG = 13.605693123  # eV
E_CHARGE = 1.602176634e-19
HBAR = 1.054571817e-34
K_B = 1.380649e-23
M_E = 9.1093837e-31


@dataclass
class Transport:
    source: str
    chemical_potential: np.ndarray  # eV, as in the file
    temperatures: np.ndarray  # K
    # direction -> [chemical potential, temperature]
    seebeck: dict[str, np.ndarray]  # V/K
    conductivity: dict[str, np.ndarray]  # sigma/tau, 1/(ohm m s)
    thermal: dict[str, np.ndarray]  # kappa_e/tau at zero current, W/(m K s)


def read_folder(folder: Path) -> Transport:
    """Read the tensor file if there is one, else the averaged file."""
    for pattern in ("*.condtens", "*.trace"):
        files = sorted(folder.glob(pattern))
        if len(files) > 1:
            raise ValueError(f"The folder has several {pattern} files. Keep one per folder.")
        if files:
            return read_transport(files[0])
    raise ValueError("A .condtens or .trace file of BoltzTraP or BoltzTraP2 is needed.")


def read_transport(path: Path) -> Transport:
    tensor = path.name.endswith(".condtens")
    with path.open(encoding="utf-8", errors="replace") as lines:
        header = lines.readline()
    if "Ef[Ry]" not in header:
        raise ValueError("The first line does not look like a BoltzTraP file (Ef[Ry] is missing).")
    if "lambda" in header or "sigma[" in header:
        raise ValueError("Only results with a constant relaxation time (uniform_tau) are supported.")
    try:
        data = np.loadtxt(path, comments="#", ndmin=2)
    except ValueError as error:
        raise ValueError(f"{path.name} is incomplete or damaged.") from error
    if data.shape[1] < (30 if tensor else 8):
        raise ValueError(f"{path.name} has too few columns.")
    count = _temperatures(data[:, 1])
    if len(data) % count or not np.allclose(
        data[:, 1].reshape(-1, count), data[:count, 1]
    ):
        raise ValueError(f"{path.name} is incomplete: temperatures are missing.")
    grid = data.reshape(-1, count, data.shape[1])
    temperature = grid[0, :, 1]
    if tensor:
        places = {"x": (3, 12, 21), "y": (7, 16, 25), "z": (11, 20, 29)}
    else:
        places = {"average": (5, 4, 7)}
    seebeck, conductivity, thermal = {}, {}, {}
    for name, (s_place, e_place, k_place) in places.items():
        conductivity[name], seebeck[name] = grid[:, :, s_place], grid[:, :, e_place]
        thermal[name] = grid[:, :, k_place]
        if "kappae" not in header:
            # BoltzTraP 1 writes kappa at zero field. At zero current it is smaller.
            thermal[name] = thermal[name] - temperature * conductivity[name] * seebeck[name] ** 2
    return Transport(path.name, grid[:, 0, 0] * RYDBERG, temperature, seebeck, conductivity, thermal)


def _temperatures(column: np.ndarray) -> int:
    """Rows go through all temperatures before the chemical potential changes."""
    repeat = np.flatnonzero(np.isclose(column[1:], column[0]))
    return int(repeat[0]) + 1 if repeat.size else len(column)


def coefficients(data: Transport, direction: str, temperature: int, tau: float) -> dict:
    """Curves at one temperature. `tau` is the assumed relaxation time in seconds."""
    if tau <= 0:
        raise ValueError("The relaxation time must be positive.")
    seebeck = data.seebeck[direction][:, temperature]
    sigma = data.conductivity[direction][:, temperature] * tau
    return {
        "seebeck": seebeck * 1e6,  # μV/K, does not depend on tau
        "conductivity": sigma,  # S/m
        "thermal": data.thermal[direction][:, temperature] * tau,  # W/(m K)
        "power_factor": sigma * seebeck**2 * 1e3,  # mW/(m K²)
    }


def mobility_2d(
    stiffness: float, mass: float, mean_mass: float, deformation: float, temperature: float
) -> float:
    """Deformation-potential mobility of a 2D semiconductor in cm²/(V s).

    mu = e hbar³ C / (k_B T m* m_d E1²); C in N/m, masses in electron masses, E1 in eV.
    """
    if min(stiffness, mass, mean_mass, temperature) <= 0 or deformation == 0:
        raise ValueError("All values must be positive, and E1 must not be zero.")
    top = E_CHARGE * HBAR**3 * stiffness
    bottom = K_B * temperature * mass * mean_mass * M_E**2 * (deformation * E_CHARGE) ** 2
    return top / bottom * 1e4


def assess(data: Transport) -> list[Finding]:
    found = [warning("The relaxation time is your assumption, not a result. Conductivity, thermal "
                     "conductivity and power factor grow in proportion to it; the Seebeck coefficient "
                     "does not change.")]
    if "average" in data.seebeck:
        found.append(warning("A .trace file has only averages over x, y and z. For a layer, use the "
                             ".condtens file and look at x and y."))
    found.append(warning("For a layer with vacuum, conductivity, thermal conductivity and power "
                         "factor are diluted. "
                         "Multiply by cell height / layer thickness and state the thickness used."))
    return found
