"""Transport coefficients from BoltzTraP files, and 2D carrier mobility."""

from dataclasses import asdict

import numpy as np
import streamlit as st

from tools import transport_analysis as transport
from ui.components import (
    finish,
    pick_calculation,
    show_findings,
    show_method,
    show_values,
    storage_errors,
)
from ui.plots import Line, Plot, show

LABELS = {
    "Seebeck coefficient": ("seebeck", "Seebeck coefficient (μV/K)"),
    "Electrical conductivity": ("conductivity", "Electrical conductivity (S/m)"),
    "Electronic thermal conductivity": ("thermal", "Electronic thermal conductivity (W/(m K))"),
    "Power factor": ("power_factor", "Power factor (mW/(m K²))"),
}


@storage_errors
def render() -> None:
    st.title("Transport Properties")
    boltzmann_tab, mobility_tab = st.tabs(["Boltzmann transport", "2D carrier mobility"])
    with boltzmann_tab:
        _boltzmann()
    with mobility_tab:
        _mobility()


def _boltzmann() -> None:
    st.write("Reads `.condtens` or `.trace` files of BoltzTraP and "
             "[BoltzTraP2](https://gitlab.com/sousaw/BoltzTraP2).")
    picked = pick_calculation("transport", ("*.condtens", "*.trace"), transport.read_folder)
    if picked is None:
        return
    name, files, data = picked
    st.header(name)
    findings = transport.assess(data)
    show_findings(findings)
    left, middle, right = st.columns(3)
    tau = left.number_input("Relaxation time (fs), your assumption", 0.1, 10000.0, 10.0)
    zero = middle.number_input(
        "Fermi energy (eV)", value=0.0, format="%.4f",
        help="Subtracted from the chemical potential in the file. Use the same energy scale as "
             "the band structure that BoltzTraP read. With 0, the file's own scale is shown.",
    )
    direction = right.selectbox("Direction", list(data.seebeck))
    temperatures = [f"{value:g}" for value in data.temperatures]
    nearest = int(np.abs(data.temperatures - 300).argmin())
    chosen = st.multiselect("Temperatures (K)", temperatures, [temperatures[nearest]],
                            max_selections=8)
    kind = st.selectbox("Property", list(LABELS))
    if not chosen:
        st.info("Choose at least one temperature.")
        return
    energy = data.chemical_potential - zero
    curves = {t: transport.coefficients(data, direction, temperatures.index(t), tau * 1e-15)
              for t in chosen}
    key, label = LABELS[kind]
    edges = float(energy.min()), float(energy.max())
    low, high = st.slider("Chemical potential range (eV)", *edges, edges)
    axis = "Chemical potential − E_F (eV)" if zero else "Chemical potential in the file (eV)"
    inside = (energy >= low) & (energy <= high)
    values = np.concatenate([curve[key][inside] for curve in curves.values()])
    margin = 0.05 * ((values.max() - values.min()) or 1.0) if values.size else 1.0
    limits = (float(values.min() - margin), float(values.max() + margin)) if values.size else None
    show(Plot(axis, label, [Line(f"{t} K", energy, curve[key], i)
                            for i, (t, curve) in enumerate(curves.items())],
              (low, high), limits, zero_x=bool(zero)), "transport")
    at = st.number_input("Read values at chemical potential (eV, as in the plot)",
                         value=float(np.clip(0.0, *edges)), format="%.4f")
    values_at = None
    if edges[0] <= at <= edges[1]:
        values_at = {t: {k: float(np.interp(at, energy, v)) for k, v in curve.items()}
                     for t, curve in curves.items()}
        st.dataframe(
            [{"Temperature (K)": t, **{text: row[k] for k, text in LABELS.values()}}
             for t, row in values_at.items()], hide_index=True)
    else:
        st.info("This chemical potential is outside the file's range.")
    show_method(
        "Boltzmann transport with a constant relaxation time $\\tau$: "
        "$\\sigma = (\\sigma/\\tau)\\,\\tau$ and $\\kappa_e = (\\kappa_e/\\tau)\\,\\tau$. The power "
        "factor is $S^2\\sigma$. BoltzTraP 1 gives $\\kappa_0$ without electric field; here "
        "it is changed to zero current with $\\kappa_e = \\kappa_0 - T\\sigma S^2$ (diagonal parts "
        "only; for a .trace file this uses averages and is approximate). The lattice part of the "
        "thermal conductivity is not included."
    )
    finish(
        "transport_agent", "transport",
        {
            "calculation": name, "files_sha256": files, "source": data.source,
            "assumed_relaxation_time_fs": tau, "direction": direction,
            "energy_subtracted_eV": zero, "chemical_potential_eV": at,
            "values": values_at,
            "units": "seebeck uV/K, conductivity S/m, thermal W/(m K), power_factor mW/(m K^2)",
            "findings": [asdict(finding) for finding in findings],
        },
        "What do these transport results mean?",
    )


def _mobility() -> None:
    st.write("Estimates the mobility of a 2D **semiconductor** limited by acoustic phonons. It does "
             "not apply to metals. All inputs must come from your own calculations.")
    left, right = st.columns(2)
    stiffness = left.number_input("In-plane stiffness C (N/m)", 0.0, value=None)
    mass = left.number_input("Effective mass along transport (electron masses)", 0.0, value=None)
    other = left.number_input("Effective mass perpendicular to it", 0.0, value=None)
    deformation = right.number_input("Deformation potential E1 (eV)", value=None)
    temperature = right.number_input("Temperature (K)", 1.0, 2000.0, 300.0)
    if None in (stiffness, mass, other, deformation):
        st.info("Enter all values. Nothing is assumed for a missing value.")
        return
    try:
        value = transport.mobility_2d(stiffness, mass, (mass * other) ** 0.5, deformation, temperature)
    except ValueError as error:
        st.error(str(error))
        return
    show_values([("Mobility", value, "cm²/(V s)", 1),
                 ("Mobility with the factor 2/3", value * 2 / 3, "cm²/(V s)", 1)])
    if max(mass, other) > 1.5 * min(mass, other):
        st.warning("The two effective masses differ strongly. This formula uses the stiffness and "
                   "deformation potential of one direction only, so it exaggerates the difference "
                   "between the directions and can even name the wrong fast direction.")
    st.caption("Both forms are used in papers. State which one you report. Real mobility is often "
               "lower, because optical phonons and defects are left out.")
    show_method("$$\\mu = \\frac{e\\hbar^3 C_{2D}}{k_B T\\, m^* m_d\\, E_1^2},\\quad "
                "m_d = \\sqrt{m_x m_y}$$")
    finish(
        "transport_agent", "mobility",
        {"method": "2D deformation potential theory", "mobility_cm2_per_Vs": value,
         "with_factor_two_thirds": value * 2 / 3, "C_N_per_m": stiffness, "mass": mass,
         "mass_perpendicular": other, "E1_eV": deformation, "temperature_K": temperature},
        "How reliable is this mobility estimate?",
    )
