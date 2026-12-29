"""Cohesive energy from energies of isolated atoms."""

from tools.energies import Total
from tools.findings import Finding, warning


def cohesive_energy(compound: Total, atoms: dict[str, float]) -> dict:
    """E_coh = (sum n_i E_i - E_total) / N. Positive means bound. All energies in eV."""
    if missing := [element for element in compound.composition if element not in atoms]:
        raise ValueError(f"The energy of an isolated atom is missing: {', '.join(missing)}.")
    separated = sum(count * atoms[element] for element, count in compound.composition.items())
    per_cell = separated - compound.energy
    return {
        "per_atom": per_cell / compound.atoms,
        "per_formula_unit": per_cell / compound.units,
    }


def check_atom(run: Total) -> list[Finding]:
    """Check that a calculation describes an isolated atom in its ground state."""
    found = []
    element = run.formula
    if not run.spin:
        found.append(warning(f"{element} atom: ISPIN is not 2. Most free atoms are magnetic, so the "
                             "cohesive energy would be too large."))
    if run.lattice is not None:
        shortest = min(sum(x * x for x in row) ** 0.5 for row in run.lattice)
        if shortest < 10:
            found.append(warning(f"{element} atom: the box is only {shortest:.1f} Å wide. Use about "
                                 "12 to 15 Å, so that copies of the atom do not interact."))
        a, b, c = (sum(x * x for x in row) ** 0.5 for row in run.lattice)
        if max(a, b, c) - min(a, b, c) < 0.01:
            found.append(warning(f"{element} atom: all sides of the box are equal. This can force too "
                                 "high a symmetry on the electrons. Use slightly different sides, for "
                                 "example 14 × 15 × 16 Å, and compare the energies."))
    return found


def assess(result: dict) -> list[Finding]:
    if result["per_atom"] <= 0:
        return [warning("The cohesive energy is not positive, so the material would not be bound. "
                        "Check the energies of the atoms.")]
    if result["per_atom"] > 12:
        return [warning("A cohesive energy above 12 eV per atom is unusual. Check the energies of the "
                        "atoms: they must be spin-polarized totals from the same POTCAR files.")]
    return []
