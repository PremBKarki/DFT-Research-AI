"""Phonon bands, phonon DOS and dynamical stability."""

from dataclasses import asdict

import numpy as np
import streamlit as st

from tools import phonon_analysis as phonon
from ui.components import (
    finish,
    pick_calculation,
    show_findings,
    show_method,
    show_values,
    storage_errors,
)
from ui.plots import Line, Plot, branches, show

UNITS = {"THz": 1.0, "cm⁻¹": phonon.THZ_TO_CM, "meV": phonon.THZ_TO_MEV}


@storage_errors
def render() -> None:
    st.title("Dynamical Properties")
    st.write("Reads `band.yaml` and `total_dos.dat` from "
             "[phonopy](https://phonopy.github.io/phonopy/).")
    picked = pick_calculation("phonon", ("band.yaml", "total_dos.dat"), phonon.read_folder)
    if picked is None:
        return
    name, files, report = picked
    bands, dos = report["bands"], report["dos"]
    findings = phonon.assess(report)
    st.header(name)
    show_findings(findings)
    unit = st.radio("Unit", list(UNITS), horizontal=True)
    factor = UNITS[unit]
    if bands is not None:
        st.subheader("Phonon bands")
        show_values(
            [
                ("Lowest frequency", bands.lowest * factor, unit, 3),
                ("Highest frequency", bands.frequencies.max() * factor, unit, 3),
                ("Largest acoustic frequency at Γ (should be 0)",
                 None if bands.gamma_acoustic is None else bands.gamma_acoustic * factor, unit, 3),
            ]
        )
        x, y = branches(bands.distances, bands.frequencies * factor, bands.breaks)
        show(Plot("", f"Frequency ({unit})", [Line("Bands", x, y)], ticks=bands.ticks, zero_y=True),
             "phonon_bands")
        st.caption("Imaginary frequencies are drawn below zero.")
    if dos is not None:
        st.subheader("Phonon DOS")
        frequency, density = dos
        show(Plot(f"Frequency ({unit})", f"DOS (states/{unit})",
                  [Line("Total", frequency * factor, density / factor)], zero_x=True),
             "phonon_dos")
    show_method(
        "phonopy solves $D(q)\\,e = \\omega^2 e$. A negative $\\omega^2$ gives an imaginary "
        f"frequency, which phonopy writes as a negative number. Values above −{phonon.NOISE} THz "
        "are treated as numerical noise. 1 THz = 33.356 cm⁻¹ = 4.1357 meV."
    )
    facts = {"calculation": name, "files_sha256": files, "frequency_unit": "THz"}
    if bands is not None:
        facts["bands"] = {
            "path": [label for _, label in bands.ticks], "atoms": bands.atoms,
            "lowest": bands.lowest, "lowest_at_q": bands.lowest_q,
            "highest": bands.frequencies.max(), "imaginary_q_points": bands.imaginary_points,
            "q_points": len(bands.qpoints), "imaginary_only_near_gamma": bands.near_gamma,
            "acoustic_at_gamma": bands.gamma_acoustic,
        }
    if dos is not None:
        facts["dos"] = {"lowest": dos[0].min(), "highest": dos[0][dos[1] > 1e-6].max(initial=np.nan)}
    facts["findings"] = [asdict(finding) for finding in findings]
    finish("phonon_agent", "phonon", facts, "Is this structure dynamically stable?")
