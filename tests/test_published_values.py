"""The analysis must give back published reference values.

Bulk: all-electron PBE equations of state of the Delta project (WIEN2k 13.1), Lejaeghere et al.,
Science 351, aad3000 (2016), github.com/molmod/DeltaCodesDFT. Layers: elastic constants of
C2DB, c2db.fysik.dtu.dk (PBE). The energies are calculated from these values, so the tests check
the analysis, not a DFT program.
"""

import numpy as np
import pytest

from tools import lattice_scan
from tools.energies import Total

# element: volume (angstrom^3/atom), B0 (GPa), its derivative, lattice constant, atoms per cube
BULK = {
    "Si": (20.4530, 88.545, 4.31, 5.4695, 8),
    "Al": (16.4796, 78.077, 4.57, 4.0396, 4),
    "Fe": (11.3436, 197.652, 5.80, 2.8309, 2),
}
# layer: a (angstrom), C11 and C12 (N/m)
LAYERS = {"Sc2N": (3.179, 118.56, 22.41), "Sc4N3": (3.211, 323.47, 62.66), "Sc2C": (3.314, 92.47, 12.57)}


@pytest.mark.parametrize("element", BULK)
def test_bulk_equation_of_state(element):
    volume, modulus, slope, a0, atoms = BULK[element]
    b0 = modulus / 160.2176634  # eV/angstrom^3

    def energy(v):
        x = (volume / v) ** (2 / 3)
        return 9 / 16 * volume * b0 * ((x - 1) ** 3 * slope + (x - 1) ** 2 * (6 - 4 * x))

    runs = [Total(f"{a:.3f}", {element: atoms}, atoms * energy(a**3 / atoms),
                  lattice=(a * np.eye(3)).tolist())
            for a in a0 * np.linspace(0.98, 1.02, 9)]
    scan = lattice_scan.analyze(runs)
    assert scan.cubic and scan.unit == "GPa"
    assert scan.a0 == pytest.approx(a0, rel=1e-4)
    assert scan.modulus == pytest.approx(modulus, rel=1e-3)


@pytest.mark.parametrize("formula", LAYERS)
def test_layer_stiffness_from_elastic_constants(formula):
    from pymatgen.core import Composition

    a0, c11, c12 = LAYERS[formula]
    area = 3**0.5 / 2 * a0**2
    runs = []
    for strain in np.linspace(-0.004, 0.004, 9):
        a = a0 * (1 + strain)
        energy = area * (c11 + c12) * strain**2 / 16.02176634
        atoms = {str(e): int(n) for e, n in Composition(formula).items()}
        runs.append(Total(f"{a:.4f}", atoms, energy, lattice=[
            [a, 0, 0], [-a / 2, 3**0.5 / 2 * a, 0], [0, 0, 20]]))
    scan = lattice_scan.analyze(runs)
    assert scan.unit == "N/m" and scan.a0 == pytest.approx(a0, rel=1e-4)
    assert scan.modulus == pytest.approx((c11 + c12) / 2, rel=0.01)


def test_non_cubic_crystal_has_no_bulk_modulus():
    runs = [Total(f"{a:.3f}", {"Sc": 2}, (a - 3) ** 2,
                  lattice=[[a, 0, 0], [-a / 2, 3**0.5 / 2 * a, 0], [0, 0, 1.6 * a]])
            for a in np.linspace(2.94, 3.06, 7)]
    scan = lattice_scan.analyze(runs)
    assert not scan.cubic and any("upper limit" in f.text for f in scan.findings)
