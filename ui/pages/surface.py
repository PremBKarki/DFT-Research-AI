"""Surface and cleavage energy."""

from dataclasses import asdict

import streamlit as st

from tools import surface_energy as surface
from tools.energies import compare_settings, facts
from tools.findings import warning
from ui.components import finish, show_findings, show_method, show_values, storage_errors
from ui.energy_inputs import ask_for_folders, folders, load, pick_runs


@storage_errors
def render() -> None:
    st.title("Surface Energy")
    st.write("Needs slabs with vacuum along c, and the bulk material with the same composition.")
    available = folders()
    if len(available) < 2:
        ask_for_folders("OUTCAR (slab and bulk)")
        return
    slabs = pick_runs("surface", "Slabs", typed=False)
    choice = st.selectbox("Bulk", list(available), index=None, key="surface_bulk")
    if not slabs or choice is None:
        return
    bulk = load(choice, available[choice])
    if bulk is None:
        return
    try:
        results = [surface.surface_energy(slab, bulk) for slab in slabs]
    except ValueError as error:
        st.error(str(error))
        return
    fit = None
    if len(slabs) > 1:
        try:
            fit = surface.from_thickness(slabs, bulk)
        except ValueError as error:
            st.warning(f"No fit over thickness: {error}")
    findings = compare_settings([*slabs, bulk])
    findings.append(warning("If the two surfaces of a slab differ, the result is their mean. Check that "
                            "it does not change with thickness and vacuum."))
    if any(result["surface_energy"] <= 0 for result in results):
        findings.append(warning("A surface energy is not positive. Check that slab and bulk use "
                                "the same settings and equally dense k-points."))
    st.header("Result")
    show_findings(findings)
    st.dataframe(
        [
            {
                "Slab": slab.name, "Bulk cells": f"{r['bulk_cells_in_slab']:g}",
                "Area (Å²)": f"{r['area']:.3f}",
                "Surface energy (J/m²)": f"{r['surface_energy']:.4f}",
                "Cleavage energy (J/m²)": f"{r['cleavage_energy']:.4f}",
            }
            for slab, r in zip(slabs, results, strict=True)
        ],
        hide_index=True,
    )
    st.caption("Cleavage energy: work to split the crystal into two surfaces. Use slabs that were not "
               "relaxed for it.")
    if fit is not None:
        st.subheader("Fit over thickness")
        show_values([
            ("Surface energy from the fit", fit["surface_energy"], "J/m²", 4),
            ("Bulk energy from the fit", fit["bulk_energy_from_fit"], "eV per bulk cell", 5),
            ("Bulk energy from the bulk run", bulk.energy, "eV per bulk cell", 5),
            ("Largest deviation from the line", fit["largest_deviation"], "eV", 5),
        ])
        if fit["largest_deviation"] is None:
            st.caption("Two slabs always lie on a line. Add a third to test the fit.")
    show_method(
        "$$\\gamma = \\frac{E_{slab} - n E_{bulk}}{2A},\\qquad E_{cl} = \\frac{E_{slab} - "
        "n E_{bulk}}{A}$$\n\n$n$ is the number of bulk cells in the slab and $A$ the area of one side. "
        "The fit uses $E_{slab} = 2A\\gamma + nE_{bulk}$. 1 eV/Å² = 16.022 J/m²."
    )
    finish(
        "surface_energy_agent", "surface",
        {
            "results_J_per_m2": [{"slab": s.name, **r} for s, r in zip(slabs, results, strict=True)],
            "fit": fit, "bulk": facts(bulk), "slabs": [facts(slab) for slab in slabs],
            "findings": [asdict(f) for f in findings],
        },
        "Is this surface energy converged and reasonable?",
    )
