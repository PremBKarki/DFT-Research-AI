"""Check pw.x outputs and prepare input files."""

from dataclasses import asdict

import streamlit as st

from core.config import get_settings
from tools import qe_guide, qe_reader
from tools.job_setup import to_zip
from tools.vasp_reader import find_folders
from ui import job_setup
from ui.components import ask_agent, pick_structure, show_findings, storage_errors


@storage_errors
def render() -> None:
    st.title("Quantum ESPRESSO Workspace")
    check_tab, prepare_tab, setup_tab, guide_tab = st.tabs(
        ["Check an output", "Prepare input", "Complete setup", "Solving DFT"])
    with check_tab:
        _check()
    with prepare_tab:
        _prepare()
    with setup_tab:
        job_setup.render("qe")
    with guide_tab:
        _guide()


def _guide() -> None:
    st.write("How Quantum ESPRESSO solves density functional theory, in the order in which you work.")
    for number, step in enumerate(qe_guide.STEPS, 1):
        st.subheader(f"{number}. {step.title}")
        st.write(step.text)
        if step.latex:
            st.latex(step.latex)
        if step.keywords:
            st.markdown(f"**In Quantum ESPRESSO:** {step.keywords}")
        st.markdown(f"**In this app:** {step.here}")
    st.caption("Equations in Rydberg atomic units, as in Quantum ESPRESSO. "
               f"More about the theory: {qe_guide.THEORY}, chapters 7, 9, 12 and 13.")
    st.subheader("Practice: silicon")
    st.write("A complete calculation with known results: convergence tests, relaxation, static run, bands "
             "and DOS. You need Quantum ESPRESSO and a PBE pseudopotential for Si.")
    st.dataframe([{"Quantity": name, "Expected": value, "How": how} for name, value, how in qe_guide.SILICON],
                 hide_index=True)
    st.download_button("Download silicon package (ZIP)", to_zip("Si_practice", qe_guide.silicon_package()),
                       "Si_practice.zip", key="qe_silicon")
    st.subheader("When pw.x stops")
    st.dataframe([{"Message": part, "What helps": text} for part, text in qe_guide.REMEDIES.items()],
                 hide_index=True)
    st.caption(f"Order of the steps and silicon results: {qe_guide.BOOK}.")


def _check() -> None:
    root = get_settings().database_path.parent / "calculations"
    folders = find_folders(root, ("pw.out",)) if root.exists() else []
    folder = st.selectbox(
        "Calculation", folders, index=None, key="qe_folder", placeholder="Folder with pw.out",
        format_func=lambda path: str(path.relative_to(root)),
    ) if folders else None
    upload = st.file_uploader("Output file of pw.x", key="qe_output")
    if upload is None and folder is None:
        return
    data = upload.getvalue() if upload is not None else (folder / "pw.out").read_bytes()
    try:
        run = qe_reader.read_output(data.decode("utf-8", errors="replace"))
    except ValueError as error:
        st.error(str(error))
        return
    findings = qe_reader.assess(run)
    show_findings(findings)
    if run.error and (hint := qe_guide.remedy(run.error)):
        st.info(hint)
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
    try:
        text = qe_reader.make_input(structure, kind, int(cutoff), spacing, spin, metal)
    except ValueError as error:
        st.error(str(error))
        return
    st.code(text, language=None)
    st.download_button("Download input", text, "pw.in")
