"""Optical spectra from the frequency-dependent dielectric function."""

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from tools.findings import Finding, problem, warning
from tools.structure_analyzer import layer
from tools.vasp_reader import open_vasprun, run_settings

HBAR_C = 1.973269804e-5  # eV cm
DIRECTIONS = ("xx", "yy", "zz")


@dataclass
class Optics:
    energies: np.ndarray  # eV
    real: np.ndarray  # [energy, direction]
    imaginary: np.ndarray
    height: float | None  # cell height in angstrom for a layer, else None
    metallic: bool | None  # None if it could not be determined
    settings: dict = field(default_factory=dict)


def spectra(energy: np.ndarray, real: np.ndarray, imaginary: np.ndarray) -> dict:
    """Derive optical functions for light polarized along one main axis."""
    size = np.hypot(real, imaginary)
    n = np.sqrt((size + real) / 2)
    k = np.sqrt(np.maximum(size - real, 0) / 2)
    return {
        "refractive_index": n,
        "extinction": k,
        "reflectivity": ((n - 1) ** 2 + k**2) / ((n + 1) ** 2 + k**2),
        "absorption": 2 * energy * k / HBAR_C,  # 1/cm
        "energy_loss": np.divide(
            imaginary, size**2, out=np.full_like(size, np.nan), where=size > 0
        ),
    }


def absorbance(
    energy: np.ndarray, real: np.ndarray, imaginary: np.ndarray, height: float
) -> np.ndarray:
    """Share of light absorbed by a free-standing layer at normal incidence.

    The layer is a sheet with the conductivity s = (E L / hbar c) (eps2 - i (eps1 - 1)), in units of
    the vacuum's. A = 4 Re s / |2 + s|^2, at most 50 %. For small s this is E L eps2 / (hbar c). The
    cell height L cancels the dilution by vacuum.
    """
    scale = energy * height * 1e-8 / HBAR_C
    return 4 * scale * imaginary / ((2 + scale * imaginary) ** 2 + (scale * (real - 1)) ** 2)


def polarizability(static: float, height: float) -> float:
    """Two-dimensional polarizability (eps1(0) - 1) L / 4 pi, in angstrom."""
    return (static - 1) * height / (4 * np.pi)


def read_optics(folder: Path) -> Optics:
    path = folder / "vasprun.xml"
    if not path.is_file():
        raise ValueError("vasprun.xml is needed for optical properties.")
    data = open_vasprun(path, eigenvalues=True)
    try:
        energies, real, imaginary = data.dielectric
    except (KeyError, ValueError, TypeError, AttributeError, IndexError) as error:
        raise ValueError("vasprun.xml has no frequency-dependent dielectric function. Set "
                         "LOPTICS = .TRUE. in INCAR.") from error
    if not len(energies):
        raise ValueError("The dielectric function in vasprun.xml is empty.")
    energies, real, imaginary = (np.array(v, dtype=float) for v in (energies, real, imaginary))
    structure = data.final_structure
    height = None
    if layer(structure)[1] is not None:
        a, b, _ = structure.lattice.matrix
        height = float(structure.lattice.volume / np.linalg.norm(np.cross(a, b)))
    return Optics(
        energies, real[:, :3], imaginary[:, :3], height, _is_metal(data), run_settings(data)
    )


def _is_metal(data) -> bool | None:
    from tools.band_analysis import find_gap

    if not data.eigenvalues:
        return None
    energies = {str(spin): np.array(v)[:, :, 0] for spin, v in data.eigenvalues.items()}
    one = len(energies) == 2 or data.parameters.get("LNONCOLLINEAR") or data.parameters.get(
        "LSORBIT"
    )
    try:
        gap = find_gap(energies, float(data.parameters["NELECT"]), 1 if one else 2,
                       np.array(data.actual_kpoints))
    except (ValueError, KeyError):
        return None
    return gap.kind == "metal"


def assess(optics: Optics) -> list[Finding]:
    found = []
    if optics.metallic:
        found.append(problem("This material is metallic in the calculation. LOPTICS leaves out the "
                             "response of free electrons (Drude term), so spectra at low energy, "
                             "including the static dielectric constant, are not reliable."))
    if optics.height is not None:
        found.append(warning("This is a layer with vacuum. The dielectric function, refractive index, "
                             "reflectivity, absorption coefficient and loss function depend on the "
                             "amount of vacuum. Report the absorbance and 2D polarizability."))
    if optics.imaginary.min() < -0.01 * np.abs(optics.imaginary).max():
        found.append(warning("The imaginary part has negative values, which is not physical for a "
                             "material that absorbs light."))
    found.append(warning("These spectra leave out electron-hole attraction (excitons) unless the "
                         "calculation used BSE. Check the convergence of NBANDS and k-points."))
    return found
