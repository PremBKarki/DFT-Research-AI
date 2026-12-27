"""Surface and cleavage energy from slabs with two surfaces."""

import numpy as np

from tools.energies import Total

EV_PER_A2 = 16.0217663  # J/m2


def surface_energy(slab: Total, bulk: Total, area: float | None = None) -> dict:
    """gamma = (E_slab - n E_bulk) / 2A, the mean of both surfaces."""
    n = _units(slab, bulk)
    area = area or slab.area
    if not area or area <= 0:
        raise ValueError("The surface area is not known.")
    excess = (slab.energy - n * bulk.energy) / area
    return {
        "surface_energy": excess / 2 * EV_PER_A2,
        "surface_energy_eV_per_A2": excess / 2,
        "cleavage_energy": excess * EV_PER_A2,
        "area": area,
        "bulk_cells_in_slab": n,
    }


def _units(slab: Total, bulk: Total) -> float:
    ratios = {slab.composition.get(e, 0) / n for e, n in bulk.composition.items()}
    if set(slab.composition) != set(bulk.composition) or max(ratios) - min(ratios) > 1e-9:
        raise ValueError(f"The slab ({slab.formula}) and the bulk ({bulk.formula}) have different "
                         "compositions. The surface energy then depends on chemical potentials, "
                         "which is not supported here.")
    return ratios.pop()


def from_thickness(slabs: list[Total], bulk: Total) -> dict:
    """Fit E_slab = 2 A gamma + n E_bulk to slabs of different thickness.

    This avoids errors from small differences between the bulk and slab calculations.
    """
    n = np.array([_units(slab, bulk) for slab in slabs])
    areas = np.array([slab.area or np.nan for slab in slabs])
    if len(set(n.tolist())) < 2:
        raise ValueError("The fit needs at least two slabs of different thickness.")
    if not np.isfinite(areas).all() or np.ptp(areas) > 0.01 * areas.mean():
        raise ValueError("The slabs must have the same surface area.")
    energies = np.array([slab.energy for slab in slabs])
    slope, start = np.polyfit(n, energies, 1)
    return {
        "surface_energy": float(start / (2 * areas.mean()) * EV_PER_A2),
        "bulk_energy_from_fit": float(slope),
        "largest_deviation": float(np.abs(energies - slope * n - start).max())
        if len(slabs) > 2
        else None,
    }
