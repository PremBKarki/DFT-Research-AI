"""Elastic constants, moduli and mechanical stability."""

from dataclasses import asdict

import numpy as np
import streamlit as st

from tools import elastic_analysis as elastic
from ui.components import (
    finish,
    pick_calculation,
    show_findings,
    show_method,
    show_values,
    storage_errors,
)

BULK = {
    "bulk_hill": ("Bulk modulus", "GPa"), "bulk_voigt": ("Bulk modulus, upper bound (Voigt)", "GPa"),
    "bulk_reuss": ("Bulk modulus, lower bound (Reuss)", "GPa"),
    "shear_hill": ("Shear modulus", "GPa"),
    "shear_voigt": ("Shear modulus, upper bound (Voigt)", "GPa"),
    "shear_reuss": ("Shear modulus, lower bound (Reuss)", "GPa"),
    "young_hill": ("Young's modulus", "GPa"), "poisson_hill": ("Poisson's ratio", ""),
    "pugh_ratio": ("Bulk / shear (Pugh's ratio)", ""),
    "universal_anisotropy": ("Universal anisotropy (0 = isotropic)", ""),
}
LAYER = {
    "C11": ("C11", "N/m"), "C22": ("C22", "N/m"), "C12": ("C12", "N/m"), "C66": ("C66", "N/m"),
    "young_x": ("Young's modulus along x", "N/m"), "young_y": ("Young's modulus along y", "N/m"),
    "shear": ("Shear modulus", "N/m"), "layer_modulus": ("Layer modulus", "N/m"),
    "poisson_xy": ("Poisson's ratio (stretched along x)", ""),
    "poisson_yx": ("Poisson's ratio (stretched along y)", ""),
}


@storage_errors
def render() -> None:
    st.title("Mechanical Properties")
    source = st.radio("Elastic constants from", ["OUTCAR", "Typed matrix"], horizontal=True)
    if source == "OUTCAR":
        picked = pick_calculation("elastic", ("OUTCAR",), elastic.read_elastic)
        if picked is None:
            return
        from tools.structure_analyzer import layer, summarize

        name, files, (matrix, structure) = picked
        summary = summarize(structure)
        title, system = f"{summary.formula}: {name}", summary.crystal_system
        height = float(structure.lattice.c) if layer(structure)[1] is not None else None
        if height and abs(structure.lattice.alpha - 90) + abs(structure.lattice.beta - 90) > 0.1:
            st.error("For a layer, c must be perpendicular to a and b.")
            return
    else:
        entered = _typed()
        if entered is None:
            return
        name, files, title = "Typed matrix", {}, "Typed matrix"
        matrix, system, height = entered
    st.header(title)
    if height is None:
        _bulk(name, files, matrix, system)
    else:
        _layer(name, files, matrix, height)


def _typed():
    text = st.text_area(
        "Elastic constants (GPa), six rows with six values", height=180,
        help="Order: xx, yy, zz, yz, zx, xy. VASP prints xy before yz and zx.",
    )
    left, right = st.columns(2)
    system = left.selectbox("Crystal system", elastic.SYSTEMS)
    height = right.number_input(
        "Cell height for a layer (Å); leave empty for bulk", 1.0, 200.0, value=None
    )
    if not text.strip():
        return None
    try:
        return elastic.parse_matrix(text), system, height
    except ValueError as error:
        st.error(str(error))
        return None


def _tests(tests: list[tuple[str, bool]]) -> None:
    if tests:
        st.dataframe(
            [{"Condition": text, "Result": "Met" if met else "Not met"} for text, met in tests],
            hide_index=True,
        )


def _bulk(name, files, matrix, system) -> None:
    findings, tests = elastic.assess(matrix, system)
    values = None
    if np.linalg.eigvalsh(matrix).min() > 0:  # averages have no meaning if unstable
        values = elastic.moduli(matrix)
    facts = {
        "calculation": name, "files_sha256": files, "crystal_system": system,
        "elastic_constants_GPa": matrix.round(3).tolist(), "voigt_order": "xx yy zz yz zx xy",
        "stability_conditions": dict(tests), "findings": [asdict(f) for f in findings],
    }
    tensor_tab, moduli_tab = st.tabs(["Elastic constants and stability", "Moduli"])
    with tensor_tab:
        show_findings(findings)
        st.write(f"Crystal system: {system}")
        _tests(tests)
        _matrix(matrix)
        show_method("A crystal is stable if the energy grows for every small strain, so all "
                    "eigenvalues of $C$ must be positive. The conditions for each crystal system "
                    "follow Mouhat and Coudert, Phys. Rev. B 90, 224104 (2014).")
        finish("elastic_agent", "elastic_tensor", facts, "What do these elastic constants show?")
    with moduli_tab:
        if values is None:
            st.info("Moduli are not calculated for an unstable matrix.")
            return
        show_values([(label, values[k], unit, 2 if unit else 3) for k, (label, unit) in
                     BULK.items()])
        st.caption("Averages (Hill) for a material made of many randomly oriented grains.")
        verdict = elastic.ductility(values["pugh_ratio"])
        st.caption(verdict)
        show_method(
            "Hill averages: $K = (K_V + K_R)/2$ and $G = (G_V + G_R)/2$. "
            "$E = 9KG/(3K+G)$, $\\nu = (3K-2G)/(2(3K+G))$, "
            "$A^U = 5G_V/G_R + K_V/K_R - 6$."
        )
        finish("mechanical_agent", "moduli",
               {**facts, "moduli_GPa_and_ratios": values, "ductility_verdict": verdict},
               "Is this material stiff, ductile or brittle?")


def _layer(name, files, matrix, height) -> None:
    block = matrix[np.ix_([0, 1, 5], [0, 1, 5])]
    if abs(np.linalg.det(block)) < 1e-9:
        st.error("The in-plane elastic constants cannot be used: the matrix is singular.")
        return
    values = elastic.layer_constants(matrix, height)
    findings, tests = elastic.assess_layer(values)
    facts = {
        "calculation": name, "files_sha256": files, "type": "layer with vacuum along z",
        "cell_height_angstrom": height, "constants_N_per_m_and_ratios": values,
        "stability_conditions": dict(tests), "findings": [asdict(f) for f in findings],
    }
    tensor_tab, moduli_tab = st.tabs(["Elastic constants and stability", "Moduli"])
    formula = (
        "$C^{2D} = C^{3D} L_z$ with the cell height $L_z$, so the result does not depend on the "
        "vacuum: C (N/m) = C (GPa) × $L_z$ (Å) / 10. "
    )
    with tensor_tab:
        show_findings(findings)
        _tests(tests)
        show_values([(*LAYER[key][:1], values[key], "N/m", 2) for key in list(LAYER)[:4]])
        show_method(formula + "A layer is stable in its plane if $C_{11}>0$, $C_{66}>0$ and "
                    "$C_{11}C_{22}>C_{12}^2$.")
        finish("elastic_agent", "elastic_tensor", facts, "What do these elastic constants show?")
    with moduli_tab:
        if values["lowest_eigenvalue"] <= 0:
            st.info("Moduli are not calculated for an unstable layer.")
            return
        show_values([(label, values[key], unit, 2 if unit else 3)
                     for key, (label, unit) in list(LAYER.items())[4:]])
        show_method(formula + "$E_x = (C_{11}C_{22}-C_{12}^2)/C_{22}$, "
                    "$\\nu_{xy} = C_{12}/C_{22}$, layer modulus "
                    "$= (C_{11}+C_{22}+2C_{12})/4$.")
        finish("mechanical_agent", "moduli", facts, "How stiff is this layer?")


def _matrix(matrix) -> None:
    names = ["xx", "yy", "zz", "yz", "zx", "xy"]
    st.dataframe(
        [{"GPa": row, **{n: round(float(v), 1) + 0.0 for n, v in zip(names, values, strict=True)}}
         for row, values in zip(names, matrix, strict=True)],
        hide_index=True,
    )
