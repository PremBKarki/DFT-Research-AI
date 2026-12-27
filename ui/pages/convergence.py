"""Convergence tests for ENCUT and k-points."""

from dataclasses import asdict

import streamlit as st

from tools import convergence_analysis as convergence
from tools.energies import facts
from ui.components import finish, show_findings, show_method, storage_errors
from ui.energy_inputs import pick_runs
from ui.plots import Line, Plot, show


@storage_errors
def render() -> None:
    st.title("Convergence Analysis")
    source = st.radio("Energies from", ["Folders", "Typed values"], horizontal=True)
    runs = []
    try:
        if source == "Folders":
            st.write("Choose runs of the same structure that differ only in ENCUT or in the "
                     "k-points.")
            runs = pick_runs("convergence", "Calculations", typed=False)
            if not runs:
                return
            series = convergence.from_runs(runs)
        else:
            left, right = st.columns(2)
            parameter = left.selectbox("Setting", ["ENCUT (eV)", "ecutwfc (Ry)",
                                                   "k-points in the full grid"])
            atoms = right.number_input("Atoms in the cell", 1, 10000, 1)
            text = st.text_area("Setting and total energy (eV), one pair per line",
                                placeholder="400 -65.101\n450 -65.119\n500 -65.123")
            if not text.strip():
                return
            series = convergence.from_text(text, parameter, atoms)
    except ValueError as error:
        st.info(str(error))
        return
    left, right = st.columns(2)
    energy_limit = left.number_input("Energy limit (meV per atom)", 0.01, 100.0, 1.0)
    force_limit = right.number_input("Force limit (eV/Å)", 0.0001, 1.0, 0.005, format="%.4f")
    findings = convergence.assess(series, energy_limit, force_limit)
    show_findings(findings)
    rows = [
        {"Setting": label, "Energy (eV/atom)": f"{energy:.6f}",
         "Difference (meV/atom)": f"{change:.3f}",
         "Largest force (eV/Å)": "Not available" if force is None else f"{force:.4f}"}
        for label, energy, change, force in zip(series.labels, series.energies,
                                                series.differences, series.forces, strict=True)
    ]
    st.dataframe(rows, hide_index=True)
    show(Plot(series.parameter, "Energy difference (meV/atom)",
              [Line("Energy", series.values, series.differences, marks="lines+markers",
                    labels=series.labels)], zero_y=True), "energy_convergence")
    if None not in series.forces and max(series.forces) > 1e-4:
        show(Plot(series.parameter, "Largest force (eV/Å)",
                  [Line("Force", series.values, series.forces, marks="lines+markers",
                        labels=series.labels)]), "force_convergence")
    show_method("Differences are relative to the highest setting. A setting counts as converged if "
                "it and all higher ones stay within the limit. The highest setting alone proves "
                "nothing, because it is the reference.")
    finish("convergence_agent", "convergence",
           {"setting": series.parameter, "runs": rows, "energy_limit_meV_per_atom": energy_limit,
            "force_limit_eV_per_angstrom": force_limit, "calculations": [facts(r) for r in runs],
            "findings": [asdict(f) for f in findings]},
           "Which setting should I use for my production runs?")
