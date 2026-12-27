"""Formation energy and stability against competing compounds."""

from dataclasses import asdict

import numpy as np
import streamlit as st

from tools import formation_energy as formation
from tools.calculation_summary import method_name
from tools.energies import compare_settings, facts
from tools.material_comparison import USER, make
from ui.components import add_to_comparison, finish, show_findings, show_method, storage_errors
from ui.energy_inputs import elements_of, pick_elements, pick_runs
from ui.plots import Line, Plot, show


@storage_errors
def render() -> None:
    st.title("Formation Energy")
    compounds = pick_runs("formation", "Compounds")
    if not compounds:
        return
    elements = elements_of(compounds)
    st.subheader("Reference elements")
    st.caption("Use the stable phase of each element: hcp Sc, an N₂ molecule in a large box, graphite "
               "for C. Same ENCUT, functional and POTCAR as the compounds.")
    references, runs = pick_elements("formation_reference", elements, single_atom=False)
    if len(references) < len(elements):
        st.info("Give the energy of every element. Nothing is assumed for a missing value.")
        return
    results = [formation.formation_energy(compound, references) for compound in compounds]
    per_atom = [result["per_atom"] for result in results]
    try:
        hull = formation.above_hull(compounds, per_atom)
    except ValueError as error:
        st.error(str(error))
        return
    findings = compare_settings([*compounds, *runs])
    findings += formation.assess([c.name for c in compounds], per_atom, hull)
    st.header("Result")
    show_findings(findings)
    st.dataframe(
        [
            {
                "Material": c.formula, "Calculation": c.name,
                "Formation energy (eV/atom)": f"{r['per_atom']:.4f}",
                "Formation energy (eV per formula unit)": f"{r['per_formula_unit']:.4f}",
                "Above competing phases (meV/atom)": f"{1000 * h:.1f}",
            }
            for c, r, h in zip(compounds, results, hull, strict=True)
        ],
        hide_index=True,
    )
    st.caption("The last column compares only with the compounds selected here and the elements.")
    if len(elements) == 2 and len(compounds) > 1:
        _hull_plot(elements[1], compounds, per_atom, hull)
    show_method(
        "$$\\Delta E_f = E_{compound} - \\sum_i n_i \\mu_i,\\qquad "
        "\\Delta E_f^{atom} = \\Delta E_f / N_{atoms}$$\n\n"
        "$\\mu_i$ is the energy per atom of element $i$ in the chosen reference phase. The energy "
        "above competing phases is the distance to the lowest mixture (convex hull) of the "
        "elements and selected compounds. Zero-point and temperature effects are left out."
    )
    # Energies from runs with different settings must not be passed on.
    if not any(finding.level == "problem" for finding in compare_settings([*compounds, *runs])):
        add_to_comparison("formation", [
            make(c.formula, "Formation energy", r["per_atom"], USER, reference=c.name,
                 method=method_name(c) if c.settings else "typed energies")
            for c, r in zip(compounds, results, strict=True)
        ])
    finish(
        "formation_energy_agent", "formation",
        {
            "results": [
                {"material": c.formula, "calculation": c.name, "unit": "eV", **r,
                 "above_selected_phases_eV_per_atom": h}
                for c, r, h in zip(compounds, results, hull, strict=True)
            ],
            "reference_energies_eV_per_atom": references,
            "compounds": [facts(c) for c in compounds], "references": [facts(r) for r in runs],
            "findings": [asdict(f) for f in findings],
        },
        "How stable are these compounds, and which competing phases are missing?",
    )


def _hull_plot(element, compounds, per_atom, hull) -> None:
    x = np.array([c.composition.get(element, 0) / c.atoms for c in compounds])
    y = np.array(per_atom)
    on_hull = sorted({(0.0, 0.0), (1.0, 0.0),
                      *((a, b) for a, b, h in zip(x, y, hull, strict=True) if h < 1e-6 and b < 0)})
    edge = np.array(on_hull)
    show(
        Plot(f"Fraction of {element} atoms", "Formation energy (eV/atom)",
             [Line("Lowest mixture", edge[:, 0], edge[:, 1]),
              Line("Compounds", x, y, 1, marks="markers",
                   labels=[f"{c.formula}: {c.name}" for c in compounds])],
             x_range=(-0.02, 1.02), zero_y=True),
        "formation_energy",
    )
