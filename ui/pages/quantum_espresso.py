"""Check pw.x outputs and prepare input files."""

from dataclasses import asdict

import streamlit as st

from tools import qe_reader
from ui.components import ask_agent, pick_structure, show_findings


def render() -> None:
    st.title("Quantum ESPRESSO Workspace")
    check_tab, prepare_tab = st.tabs(["Check an output", "Prepare input"])
    with check_tab:
        _check()
    with prepare_tab:
        _prepare()


def _check() -> None:
    upload = st.file_uploader("Output file of pw.x", key="qe_output")
    if upload is None:
        return
    try:
        run = qe_reader.read_output(upload.getvalue().decode("utf-8", errors="replace"))
    except ValueError as error:
        st.error(str(error))
        return
    findings = qe_reader.assess(run)
    show_findings(findings)
    energy = run.energies[-1] if run.energies else None
    rows = [
        ("Total energy", energy, "eV", 6),
        ("Energy per atom", energy / run.atoms if energy and run.atoms else None, "eV/atom", 6),
        ("Fermi energy", run.fermi, "eV", 4),
        ("Gap between printed levels", run.gap, "eV", 4),
        ("Total force", run.total_force, "Ry/bohr", 6),
        ("Pressure", run.pressure, "kbar", 2),
        ("Magnetic moment", run.magnetization, "μB per cell", 4),
        ("Atoms", run.atoms, "", 0),
    ]
    st.dataframe(
        [
            {
                "Quantity": label,
                "Value": "Not available" if value is None else f"{value:.{digits}f}",
                "Unit": unit,
            }
            for label, value, unit, digits in rows
        ],
        hide_index=True,
    )
    st.caption(
        "With smearing, the total energy includes the -TS term. The gap uses only the "
        "k-points of this run. Total energies of different codes cannot be compared."
    )
    ask_agent(
        "quantum_espresso_agent",
        {
            "findings": [asdict(finding) for finding in findings],
            "run": {**asdict(run), "energies": run.energies[-10:]},
            "units": "energies, fermi, gap eV; cutoff Ry; total_force Ry/bohr; pressure kbar",
        },
        "Can I use these results, and what should I do next?",
    )


def _prepare() -> None:
    st.write("Creates a template. Review every value before you run pw.x.")
    picked = pick_structure("qe_structure")
    if picked is None:
        return
    _, structure = picked
    left, right = st.columns(2)
    kind = left.selectbox("Calculation type", ["scf", "relax", "vc-relax"])
    cutoff = left.number_input("ecutwfc (Ry)", 10, 300, 60, 5)
    spacing = left.number_input("K-point spacing (1/Å)", 0.05, 1.0, 0.2, 0.01)
    metal = right.checkbox("Metal", value=True, help="Adds smearing")
    spin = right.checkbox("Spin-polarized")
    text = qe_reader.make_input(structure, kind, int(cutoff), spacing, spin, metal)
    st.code(text, language=None)
    st.download_button("Download input", text, "pw.in")
