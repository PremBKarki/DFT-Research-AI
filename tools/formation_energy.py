"""Formation energy, and stability against the other calculated compounds."""

import numpy as np

from tools.energies import Total
from tools.findings import Finding, good, problem, warning


def formation_energy(compound: Total, references: dict[str, float]) -> dict:
    """dE_f = E - sum n_i mu_i, with mu_i the energy per atom of element i in eV."""
    if missing := [element for element in compound.composition if element not in references]:
        raise ValueError(f"The reference energy is missing: {', '.join(missing)}.")
    elements = sum(count * references[element] for element, count in compound.composition.items())
    per_cell = compound.energy - elements
    return {
        "per_atom": per_cell / compound.atoms,
        "per_formula_unit": per_cell / compound.units,
    }


def above_hull(compounds: list[Total], per_atom: list[float]) -> list[float]:
    """Energy above the best mixture of the given compounds and the elements (eV/atom)."""
    from scipy.optimize import linprog

    elements = sorted({element for compound in compounds for element in compound.composition})
    fractions = np.array(
        [[c.composition.get(e, 0) / c.atoms for e in elements] for c in compounds]
    )
    phases = np.vstack([np.eye(len(elements)), fractions])
    energies = np.concatenate([np.zeros(len(elements)), per_atom])
    result = []
    for fraction, energy in zip(fractions, per_atom, strict=True):
        best = linprog(energies, A_eq=phases.T, b_eq=fraction, bounds=(0, None))
        if not best.success:
            raise ValueError("The comparison with other compounds failed.")
        result.append(max(0.0, float(energy - best.fun)))
    return result


def assess(names: list[str], per_atom: list[float], hull: list[float]) -> list[Finding]:
    found = []
    for name, energy, above in zip(names, per_atom, hull, strict=True):
        if energy >= 0:
            found.append(problem(f"{name}: the formation energy is not negative, so it is unstable "
                                 "against its elements at 0 K."))
        elif above > 1e-6:
            found.append(warning(f"{name}: a mixture of the other selected phases is "
                                 f"{1000 * above:.0f} meV per atom lower. It may still be made as a "
                                 "metastable phase."))
        else:
            found.append(good(f"{name}: stable against its elements and the other selected "
                              "compounds at 0 K."))
    found.append(warning("A negative formation energy alone does not prove stability. Every "
                         "competing compound must be included, and mechanical and phonon stability "
                         "checked."))
    return found
