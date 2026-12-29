"""All VASP calculations in one table, with their state."""

import streamlit as st

from tools.energies import Total, method_name
from tools.material_comparison import name as usual_name
from ui.components import storage_errors
from ui.energy_inputs import ask_for_folders, folders, read


@storage_errors
def render() -> None:
    st.title("Calculation Overview")
    available = folders()
    if not available:
        ask_for_folders("OUTCAR")
        return
    rows = []
    bar = st.progress(0.0, "Reading calculations...")
    for number, (name, folder) in enumerate(available.items(), start=1):
        rows.append(_row(name, folder))
        bar.progress(number / len(available), f"Reading calculations: {number} of {len(available)}")
    bar.empty()

    bad = [row for row in rows if row["State"] != "OK"]
    left, middle, right = st.columns(3)
    left.metric("Calculations", len(rows))
    middle.metric("OK", len(rows) - len(bad))
    right.metric("Need attention", len(bad))
    if bad and st.toggle("Show only those that need attention"):
        rows = bad
    st.dataframe(
        rows, hide_index=True, height="content",
        column_config={
            "Energy (eV per f.u.)": st.column_config.NumberColumn(format="%.5f"),
            "a (Å)": st.column_config.NumberColumn(format="%.4f"),
        },
    )
    st.caption("OK means: finished, and the electronic loop and any relaxation converged. It does not "
               "mean that ENCUT, k-points or the structure are right: check important runs in the VASP "
               "Workspace. Compare energies only between rows with the same method. f.u. is formula "
               "unit. Only folders with an OUTCAR are listed.")


def _row(name: str, folder) -> dict:
    try:
        run = read(name, folder)
    except ValueError as error:
        return {"Calculation": name, "State": str(error).removeprefix(f"{folder.name}: "),
                "Material": None, "Atoms": None, "Energy (eV per f.u.)": None, "a (Å)": None,
                "Method": None, "k-points": None, "Spin": None}
    return {
        "Calculation": name,
        "State": ", ".join(run.problems).capitalize() or "OK",
        "Material": usual_name(run.formula),
        "Atoms": run.atoms,
        "Energy (eV per f.u.)": run.energy / run.units,
        "a (Å)": _a(run),
        "Method": method_name(run),
        "k-points": " × ".join(map(str, run.grid)) if run.grid else None,
        "Spin": run.spin,
    }


def _a(run: Total) -> float | None:
    return sum(x * x for x in run.lattice[0]) ** 0.5 if run.lattice else None
