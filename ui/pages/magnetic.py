"""Magnetic moments of one calculation, and comparison of several."""

from dataclasses import asdict

import streamlit as st

from core.config import get_settings
from tools import magnetic_analysis
from tools.vasp_reader import find_folders
from ui.components import (
    finish,
    pick_calculation,
    show_findings,
    show_method,
    show_values,
    storage_errors,
)
from ui.energy_inputs import read


@storage_errors
def render() -> None:
    st.title("Magnetic Properties")
    moments_tab, compare_tab = st.tabs(["Magnetic moments", "Compare configurations"])
    with moments_tab:
        _moments()
    with compare_tab:
        _compare()


def _moments() -> None:
    picked = pick_calculation("moments", ("OUTCAR",), magnetic_analysis.read_moments)
    if picked is None:
        return
    name, files, moments = picked
    st.header(f"{moments.formula}: {name}")
    show_findings(moments.findings)
    axes = ["Moment"] if len(moments.atom_sum) == 1 else ["Moment x", "Moment y", "Moment z"]
    total = moments.total or [None] * len(axes)
    rows = []
    for axis, whole, atoms in zip(axes, total, moments.atom_sum, strict=True):
        rows += [
            (f"{axis}, whole cell", whole, "μB", 3),
            (f"{axis}, sum over atoms", atoms, "μB", 3),
        ]
    if len(axes) == 1 and total[0] is not None:
        rows.append(("Moment per formula unit", total[0] / moments.units, "μB", 3))
    show_values(rows)
    st.subheader("Atoms")
    table = [
        {"Atom": i + 1, "Element": element, **{f"{a} (μB)": v for a, v in
                                                zip(axes, values, strict=True)}}
        for i, (element, values) in enumerate(zip(moments.elements, moments.atoms, strict=True))
    ]
    for row, orbitals in zip(table, moments.orbitals, strict=False):
        row.update({f"{k} (μB)": v for k, v in orbitals.items() if k != "tot"})
    st.dataframe(table, hide_index=True)
    show_method(
        "Atomic moments come from the last table in OUTCAR. They count spin inside a sphere "
        "around each atom, so they depend on the sphere size and do not add up exactly to the "
        "moment of the cell. The pattern is read from atoms with more than "
        f"{magnetic_analysis.MAGNETIC} μB."
    )
    finish(
        "magnetic_agent", "moments",
        {
            "calculation": name, "files_sha256": files, "formula": moments.formula,
            "formula_units": moments.units, "settings": moments.settings,
            "pattern": moments.order, "total_moment_muB": moments.total,
            "energy_eV_per_cell": moments.energy, "atoms": table[:200],
            "findings": [asdict(finding) for finding in moments.findings],
        },
        "Is this magnetic state plausible, and which patterns should I test next?",
    )


def _read(name: str, folder) -> magnetic_analysis.Moments:
    try:
        return magnetic_analysis.read_moments(folder, allow_no_spin=True)
    except ValueError as error:
        raise ValueError(f"{name}: {error}") from error


def _compare() -> None:
    root = get_settings().database_path.parent / "calculations"
    folders = find_folders(root, ("OUTCAR",)) if root.exists() else []
    names = {str(folder.relative_to(root)): folder for folder in folders}
    st.write("Choose calculations of the same material with different starting moments "
             "(MAGMOM), for example ferromagnetic and antiferromagnetic.")
    if len(names) < 2:
        st.info(f"Copy at least two calculation folders with OUTCAR into {root} and reload "
                "this page.")
        return
    chosen = st.multiselect("Calculations", list(names))
    if st.button("Compare", type="primary", disabled=len(chosen) < 2):
        st.session_state.pop("magnetic_comparison", None)
        try:
            with st.spinner("Reading files..."):
                runs = {n: _read(n, names[n]) for n in chosen}
                totals = [read(n, names[n]) for n in chosen]
                rows, findings = magnetic_analysis.compare(runs, totals)
        except ValueError as error:
            st.error(str(error))
        else:
            settings = {total.name: {**runs[total.name].settings, **total.settings,
                                     "U_eV": total.hubbard, "k_point_grid": total.grid}
                        for total in totals}
            st.session_state["magnetic_comparison"] = (rows, findings, settings)
    if "magnetic_comparison" not in st.session_state:
        return
    rows, findings, settings = st.session_state["magnetic_comparison"]
    show_findings(findings)
    st.dataframe(
        rows,
        hide_index=True,
        column_config={
            "calculation": "Calculation",
            "pattern": "Final pattern",
            "energy_per_fu": st.column_config.NumberColumn("Energy (eV per f.u.)", format="%.6f"),
            "relative_mev_per_fu": st.column_config.NumberColumn("Above lowest (meV per f.u.)",
                                                                 format="%.2f"),
            "moment_per_fu": st.column_config.NumberColumn("Moment (μB per f.u.)", format="%.3f"),
        },
    )
    show_method("$\\Delta E = E_i / n_i - \\min_j (E_j / n_j)$, where $n$ is the number of formula "
                "units (f.u.) in the cell and $E$ is the total energy for zero smearing.")
    finish(
        "magnetic_agent", "comparison",
        {"comparison": rows, "settings": settings, "findings": [asdict(f) for f in findings]},
        "Which state is most stable, and is the difference large enough to trust?",
    )
