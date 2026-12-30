"""Equilibrium lattice constant from runs at several cell sizes."""

from collections import defaultdict
from dataclasses import asdict
from pathlib import Path

import streamlit as st

from tools import lattice_scan
from tools.energies import facts
from ui.components import finish, show_findings, show_method, show_values, storage_errors
from ui.energy_inputs import folders, load
from ui.plots import Line, Plot, show


@storage_errors
def render() -> None:
    st.title("Lattice Scan")
    st.write("Find the equilibrium lattice constant from calculations of one structure at several "
             "sizes.")
    groups: dict[str, dict[str, Path]] = defaultdict(dict)
    for name, folder in folders().items():
        groups[str(Path(name).parent)][name] = folder
    groups = {name: runs for name, runs in groups.items() if len(runs) >= lattice_scan.NEEDED}
    if not groups:
        st.info(f"Copy a folder into data/calculations that contains at least {lattice_scan.NEEDED} "
                "folders, one for each size, with an OUTCAR in each. The lattice scan of Complete "
                "setup in the VASP Workspace makes such folders.")
        return
    left, right = st.columns(2)
    group = left.selectbox("Folder with the scan", list(groups), key="lattice_group")
    window = right.slider("Use sizes within this distance of the lowest energy (%)", 1.0, 15.0, 5.0,
                          0.5, help="The fit equation is only exact near the minimum. At least "
                                    f"{lattice_scan.NEEDED} sizes are always used.")
    available = groups[group]
    chosen = st.multiselect("Calculations", list(available), default=list(available),
                            key=f"lattice_runs_{group}", format_func=lambda name: Path(name).name)
    runs = [run for name in chosen if (run := load(name, available[name])) is not None]
    try:
        scan = lattice_scan.analyze(runs, window)
    except ValueError as error:
        st.info(str(error))
        return

    show_findings(scan.findings)
    layer = scan.dimensions == 2
    stiffness = "Stiffness of the layer (equal strain along a and b)" if layer else (
        "Bulk modulus" if scan.cubic else "Stiffness at fixed c/a (upper limit of the bulk modulus)")
    size = "a (Å)" if scan.cell is None else "Size (Å)"
    show_values([
        *([("Equilibrium lattice constant a", scan.a0, "Å", 4)] if scan.cell is None else [
            *((f"Equilibrium lattice constant {axis}", value, "Å", 4)
              for axis, value in zip("abc", scan.cell, strict=False)),
            ("Area" if layer else "Volume", scan.cell[3], "Å²" if layer else "Å³", 3)]),
        ("Energy at the minimum", scan.e0, "eV per cell", 5),
        (stiffness, scan.modulus, scan.unit, 1),
        ("Average error of the fit", scan.residual, "meV per atom", 3),
    ])
    if layer:
        st.caption("c is the same in all runs, so the cell is treated as a layer with vacuum. For a "
                   "bulk crystal, a stiffness in N/m has no meaning.")
    if scan.cell is not None:
        st.caption(f"Size: the {'square' if layer else 'cube'} root of the {'area' if layer else 'volume'}, "
                   "scaled to be a at the lowest energy.")
    show(Plot(size, "Energy above the minimum (eV per cell)", [
        Line("Fit", scan.curve[0], scan.curve[1] - scan.e0),
        Line("Used", scan.a[scan.used], scan.energies[scan.used] - scan.e0, 1, marks="markers"),
        *([] if scan.used.all() else [
            Line("Not used", scan.a[~scan.used], scan.energies[~scan.used] - scan.e0, 2,
                 marks="markers", symbol=1)]),
    ]), "lattice_scan")
    rows = [
        {"Calculation": Path(name).name, size: float(a), "Energy (eV per cell)": float(energy),
         "Used": bool(used)}
        for name, a, energy, used in zip(scan.names, scan.a, scan.energies, scan.used, strict=True)
    ]
    st.dataframe(rows, hide_index=True, column_config={
        size: st.column_config.NumberColumn(format="%.4f"),
        "Energy (eV per cell)": st.column_config.NumberColumn(format="%.6f")})
    show_method(
        "Third-order Birch-Murnaghan equation: $E$ is a cubic polynomial in $S^{-2/D}$, where $S$ is "
        "the volume ($D = 3$) or, if $c$ is fixed, the area of the layer ($D = 2$). The stiffness is "
        "$S\\,\\mathrm{d}^2E/\\mathrm{d}S^2$ at the minimum: the bulk modulus of a crystal, or "
        "$(C_{11} + C_{12})/2$ of a hexagonal or square layer."
    )
    finish(
        "structure_agent", "lattice_scan",
        {"scan": group, "changed": "a and b, c fixed" if layer else "whole cell",
         "equilibrium_a_angstrom": scan.a0 if scan.cell is None else scan.cell[0],
         "equilibrium_a_b_c_and_volume_or_area": scan.cell, "energy_at_minimum_eV_per_cell": scan.e0,
         "stiffness": scan.modulus, "stiffness_unit": scan.unit,
         "fit_error_meV_per_atom": scan.residual, "sizes": rows,
         "calculations": [facts(run) for run in runs],
         "findings": [asdict(finding) for finding in scan.findings]},
        "Is this lattice constant reliable, and what should I calculate next?",
    )
