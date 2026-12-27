"""DFT packages, and support for ABINIT, GPAW, CP2K and WIEN2k files."""

from dataclasses import asdict, dataclass
from types import ModuleType

import streamlit as st

from core.software_registry import packages
from core.workflows import package_facts
from tools import abinit_reader, cp2k_reader, gpaw_reader, wien2k_reader
from tools.code_run import assess
from tools.structure_analyzer import to_cif
from ui.components import ask_agent, escape, pick_structure, show_findings, show_values


@dataclass(frozen=True)
class Code:
    reader: ModuleType
    agent: str
    output: str  # which file to upload
    cutoff: str  # label of the basis set size
    limits: tuple[float, float, float, float]  # lowest, highest, start, step
    file: str  # name of the template


CODES = {
    code.reader.NAME: code
    for code in (
        Code(abinit_reader, "abinit_agent", "Main output (.abo or .out)", "ecut (hartree)",
             (5.0, 200.0, 40.0, 5.0), "run.abi"),
        Code(cp2k_reader, "cp2k_agent", "Output (.out)", "CUTOFF of the density grid (Ry)",
             (100.0, 2000.0, 500.0, 50.0), "run.inp"),
        Code(gpaw_reader, "gpaw_agent", "Text output (the file given by txt=)",
             "Plane-wave cutoff (eV)", (200.0, 1500.0, 500.0, 50.0), "run.py"),
        Code(wien2k_reader, "wien2k_agent", "case.scf", "RKmax", (3.0, 12.0, 7.0, 0.5),
             "workflow.txt"),
    )
}


def render() -> None:
    st.title("DFT Software Center")
    overview, check, prepare = st.tabs(["Packages", "Check an output", "Prepare input"])
    with overview:
        _packages()
    with check:
        _check()
    with prepare:
        _prepare()


def _packages() -> None:
    rows = packages()
    found = [row for row in rows if row["found"]]
    if found:
        st.success("Found on this computer: " + ", ".join(row["name"] for row in found))
    else:
        st.info(
            "No DFT package was found on this computer. That is normal: most run on Linux "
            "workstations or HPC servers."
        )
    st.caption("Only commands in the search path (PATH) are found, not those inside WSL.")
    st.dataframe(
        [
            {
                "Package": row["name"], "Method": row["method"], "Access": row["access"],
                "Installed": "Yes" if row["found"] else "Not found", "Website": row["url"],
                "Documentation": row["documentation"],
            }
            for row in rows
        ],
        hide_index=True, height=425,
        column_config={
            "Package": st.column_config.TextColumn(width=145),
            "Website": st.column_config.LinkColumn(display_text="Open"),
            "Documentation": st.column_config.LinkColumn(display_text="Open"),
        },
    )
    chosen = st.selectbox("Details", rows, format_func=lambda row: row["name"], key="package")
    lines = [
        ("Properties", chosen["properties"]), ("Operating systems", chosen["systems"]),
        ("Installation", chosen["installation"]), ("Access", chosen["access"]),
        ("Input files", chosen["inputs"]), ("Output files", chosen["outputs"]),
        ("Command found", chosen["found"] or "no"),
    ]
    st.markdown("\n".join(f"- **{label}:** {escape(text)}" for label, text in lines))
    st.caption("Main points only. Access terms and requirements can change: confirm them on the "
               "official website.")
    ask_agent(
        "dft_software_agent",
        {"packages": package_facts()},
        "Which packages suit phonons of a magnetic MXene monolayer?",
    )


def _check() -> None:
    st.caption("VASP and Quantum ESPRESSO have their own pages.")
    name = st.selectbox("Program", CODES, key="check_code")
    code = CODES[name]
    upload = st.file_uploader(code.output, key=f"output_{name}")
    if upload is None:
        return
    try:
        run = code.reader.read_output(upload.getvalue().decode("utf-8", errors="replace"))
    except ValueError as error:
        st.error(str(error))
        return
    findings = assess(run)
    show_findings(findings)
    energy = run.energies[-1] if run.energies else None
    per_atom = energy / run.atoms if energy is not None and run.atoms else None
    st.write(f"**{name} {escape(run.version or '(version not stated)')}**")
    show_values([
        ("Total energy", energy, "eV", 6),
        ("Energy per atom", per_atom, "eV/atom", 6),
        ("Fermi energy", run.fermi, "eV", 4),
        ("Band gap stated by the program", run.gap, "eV", 3),
        ("Largest force", run.max_force, "eV/Å", 5),
        ("Pressure", run.pressure, "GPa", 3),
        ("Magnetic moment", run.magnetization, "μB per cell", 3),
        ("Atoms", run.atoms, "", 0),
    ])
    if run.metal:
        st.write("The program states that this is a metal, so there is no gap.")
    if len(run.energies) > 1:
        st.write(f"The file has {len(run.energies)} converged energies, for example relaxation "
                 "steps. The last one is shown.")
    if len(run.steps) > 1:
        with st.expander("All data sets or iterations"):
            st.dataframe(run.steps, hide_index=True)
    st.caption(code.reader.ABOUT + " Total energies of different programs cannot be compared.")
    ask_agent(
        code.agent,
        {
            "file": upload.name,
            "findings": [asdict(finding) for finding in findings],
            "run": {**asdict(run), "energies": run.energies[-10:], "steps": run.steps[-25:],
                    "notes": None},
            "units": "energies, fermi, gap eV; max_force eV/angstrom; pressure GPa; "
                     "magnetization Bohr magneton per cell",
        },
        "Can I use these results, and what should I do next?",
        f"check_{name}",
    )


def _prepare() -> None:
    st.write("Creates a template from a structure. Review every value. This app never runs it.")
    name = st.selectbox("Program", CODES, key="prepare_code")
    code = CODES[name]
    picked = pick_structure("software_structure")
    if picked is None:
        return
    _, structure = picked
    left, right = st.columns(2)
    kind = left.selectbox("Calculation type", list(code.reader.KINDS), key=f"kind_{name}")
    low, high, start, step = code.limits
    cutoff = left.number_input(code.cutoff, low, high, start, step, key=f"cutoff_{name}")
    spacing = left.number_input("K-point spacing (1/Å)", 0.05, 1.0, 0.2, 0.01,
                                key="software_spacing")
    metal = right.checkbox("Metal", value=True, key="software_metal",
                           help="Adds or widens smearing")
    spin = right.checkbox("Spin-polarized", key="software_spin")
    try:
        text = code.reader.make_input(structure, kind, cutoff, spacing, spin, metal)
    except ValueError as error:
        st.error(str(error))
        return
    st.code(text, language="python" if code.file.endswith(".py") else None)
    left, right = st.columns(2)
    left.download_button("Download", text, code.file, key=f"template_{name}")
    if name == "WIEN2k":
        right.download_button("Download case.cif", to_cif(structure), "case.cif")
    ask_agent(
        code.agent, {"template": text, "calculation": kind, "metal": metal, "spin": spin},
        "What should I check or change in this template before I run it?", f"prepare_{name}",
    )
