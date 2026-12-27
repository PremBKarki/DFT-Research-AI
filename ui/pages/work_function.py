"""Work function from LOCPOT."""

from dataclasses import asdict

import streamlit as st

from tools import work_function
from ui.components import (
    finish,
    pick_calculation,
    show_findings,
    show_method,
    show_values,
    storage_errors,
)
from ui.plots import Line, Plot, show


@storage_errors
def render() -> None:
    st.title("Work Function")
    picked = pick_calculation(
        "work_function", ("LOCPOT", "OUTCAR"), work_function.read_potential, find=("LOCPOT",)
    )
    if picked is None:
        return
    name, files, data = picked
    st.header(f"{data.formula}: {name}")
    findings = work_function.assess(data)
    show_findings(findings)
    fermi = data.fermi
    if fermi is None:
        st.info("OUTCAR was not found, so the Fermi energy is not known.")
        fermi = st.number_input("Fermi energy of the same run (eV)", value=None, format="%.4f")
    clear = data.variation <= work_function.FLAT
    above = data.above - fermi if fermi is not None and clear else None
    below = data.below - fermi if fermi is not None and clear else None
    show_values([
        ("Work function, upper surface", above, "eV", 3),
        ("Work function, lower surface", below, "eV", 3),
        ("Vacuum level, upper side", data.above, "eV", 3),
        ("Vacuum level, lower side", data.below, "eV", 3),
        ("Fermi energy", fermi, "eV", 3),
        ("Vacuum thickness", data.vacuum, "Å", 2),
    ])
    if not clear:
        st.caption("No work function is given, because the vacuum level is not clear.")
    lines = [Line("Planar average", data.height, data.average)]
    if fermi is not None:
        lines.append(Line("Fermi energy", data.height[[0, -1]], [fermi, fermi], 1, "dash"))
    show(Plot("Height along c (Å)", "Potential (eV)", lines), "work_function")
    show_method(
        "$$\\Phi = V_{vacuum} - E_F$$\n\n$V_{vacuum}$ is the average of the potential over a-b planes, "
        "taken in the vacuum. Each side is read separately, close to the middle of the vacuum but "
        "not at the middle, where a dipole correction makes a step."
    )
    finish(
        "work_function_agent", "work_function",
        {
            "calculation": name, "files_sha256": files, "formula": data.formula,
            "work_function_upper_eV": above, "work_function_lower_eV": below,
            "vacuum_level_upper_eV": data.above, "vacuum_level_lower_eV": data.below,
            "potential_change_in_vacuum_eV": data.variation, "fermi_eV": fermi,
            "fermi_source": "OUTCAR" if data.fermi is not None else "typed by user",
            "vacuum_angstrom": data.vacuum, "findings": [asdict(f) for f in findings],
        },
        "Is this work function reliable, and what does it mean?",
    )
