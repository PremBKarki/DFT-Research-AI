"""Heat capacity, entropy and free energy from phonons."""

from dataclasses import asdict

import streamlit as st

from tools import thermodynamics_analysis as thermo
from ui.components import (
    finish,
    pick_calculation,
    show_findings,
    show_method,
    show_values,
    storage_errors,
)
from ui.plots import Line, Plot, show

CURVES = {
    "Heat capacity": ("heat_capacity", "C_v (J/(K mol))"),
    "Entropy": ("entropy", "S (J/(K mol))"),
    "Free energy": ("free_energy", "F (kJ/mol)"),
}


@storage_errors
def render() -> None:
    st.title("Thermodynamic Properties")
    st.write("Reads `thermal_properties.yaml` of [phonopy](https://phonopy.github.io/phonopy/), or "
             "calculates the values from `total_dos.dat`.")
    picked = pick_calculation(
        "thermo", ("thermal_properties.yaml", "total_dos.dat"), thermo.read_folder
    )
    if picked is None:
        return
    name, files, data = picked
    st.header(name)
    findings = thermo.assess(data)
    show_findings(findings)
    first, last = float(data.temperature[0]), float(data.temperature[-1])
    temperature = st.number_input("Temperature (K)", first, last, min(max(300.0, first), last))
    values = thermo.at(data, temperature)
    static = st.number_input(
        "Total energy of the same cell (eV, optional)", value=None, format="%.6f",
        help="From a static run of the cell that phonopy used. Adds the vibrations to it.",
    )
    combined = None if static is None else static + values["free_energy"] / thermo.KJ_PER_EV
    show_values([
        ("Heat capacity at constant volume", values["heat_capacity"], "J/(K mol)", 3),
        ("Vibrational entropy", values["entropy"], "J/(K mol)", 3),
        ("Vibrational free energy", values["free_energy"], "kJ/mol", 3),
        ("Zero-point energy", data.zero_point, "kJ/mol", 3),
        ("Total energy + vibrational free energy", combined, "eV per cell", 6),
    ])
    st.caption(f"Per mole of the cell in the file ({data.atoms:.3g} atoms). Source: {data.source}.")
    kind = st.selectbox("Curve", list(CURVES))
    key, label = CURVES[kind]
    lines = [Line(kind, data.temperature, getattr(data, key))]
    if key == "heat_capacity":
        limit = 3 * data.atoms * thermo.GAS
        lines.append(Line("Classical limit, 3R per atom", data.temperature[[0, -1]],
                          [limit, limit], 1, "dash"))
    show(Plot("Temperature (K)", label, lines, (first, last)), "thermodynamics")
    show_method(
        "Harmonic formulas, integrated over the phonon DOS $g(\\nu)$ with $x = h\\nu/k_BT$:\n\n"
        "$F = \\int g\\,[h\\nu/2 + k_BT\\ln(1-e^{-x})]\\,d\\nu$, "
        "$S = k_B\\int g\\,[x/(e^x-1) - \\ln(1-e^{-x})]\\,d\\nu$, "
        "$C_v = k_B\\int g\\,x^2e^x/(e^x-1)^2\\,d\\nu$."
    )
    finish(
        "thermodynamics_agent", "thermodynamics",
        {
            "calculation": name, "files_sha256": files, "source": data.source,
            "atoms_in_cell": data.atoms, "temperature_K": temperature,
            "values": values, "units": "free_energy kJ/mol, entropy and heat_capacity J/(K mol)",
            "zero_point_energy_kJ_per_mol": data.zero_point,
            "total_plus_vibrations_eV_per_cell": combined,
            "imaginary_share_of_DOS": data.imaginary_share,
            "findings": [asdict(f) for f in findings],
        },
        "What do these thermodynamic properties show?",
    )
