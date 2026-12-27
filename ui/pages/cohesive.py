"""Cohesive energy from total energies of the material and isolated atoms."""

from dataclasses import asdict

import streamlit as st

from tools import cohesive_energy as cohesive
from tools.calculation_summary import method_name
from tools.energies import compare_settings, facts
from tools.material_comparison import USER, make
from ui.components import add_to_comparison, finish, show_findings, show_method, storage_errors
from ui.energy_inputs import elements_of, pick_elements, pick_runs


@storage_errors
def render() -> None:
    st.title("Cohesive Energy")
    compounds = pick_runs("cohesive", "Materials")
    if not compounds:
        return
    st.subheader("Isolated atoms")
    st.caption("One atom in a box of about 15 Å, Γ point only, ISPIN = 2, ISMEAR = 0, and the same "
               "ENCUT, functional and POTCAR as the material.")
    elements = elements_of(compounds)
    atoms, runs = pick_elements("cohesive_atom", elements, single_atom=True)
    if len(atoms) < len(elements):
        st.info("Give the energy of every atom. Nothing is assumed for a missing value.")
        return
    results = [cohesive.cohesive_energy(compound, atoms) for compound in compounds]
    findings = compare_settings([*compounds, *runs])
    for run in runs:
        findings += cohesive.check_atom(run) if run.settings else []
    for result in results:
        findings += [f for f in cohesive.assess(result) if f not in findings]
    st.header("Result")
    show_findings(findings)
    st.dataframe(
        [
            {
                "Material": c.formula, "Calculation": c.name,
                "Cohesive energy (eV/atom)": f"{r['per_atom']:.4f}",
                "Cohesive energy (eV per formula unit)": f"{r['per_formula_unit']:.4f}",
            }
            for c, r in zip(compounds, results, strict=True)
        ],
        hide_index=True,
    )
    st.caption("A positive value means that the material is bound.")
    show_method("$$E_{coh} = \\frac{\\sum_i n_i E_i^{atom} - E_{total}}{N_{atoms}}$$\n\n"
                "Energies are the VASP values for zero smearing, energy(sigma->0).")
    # Energies from runs with different settings must not be passed on.
    if not any(finding.level == "problem" for finding in compare_settings([*compounds, *runs])):
        add_to_comparison("cohesive", [
            make(c.formula, "Cohesive energy", r["per_atom"], USER, reference=c.name,
                 method=method_name(c) if c.settings else "typed energies")
            for c, r in zip(compounds, results, strict=True)
        ])
    finish(
        "cohesive_energy_agent", "cohesive",
        {
            "results": [{"material": c.formula, "calculation": c.name, "unit": "eV", **r}
                        for c, r in zip(compounds, results, strict=True)],
            "atom_energies_eV": atoms, "materials": [facts(c) for c in compounds],
            "atoms": [facts(run) for run in runs], "findings": [asdict(f) for f in findings],
        },
        "Are these cohesive energies reasonable?",
    )
