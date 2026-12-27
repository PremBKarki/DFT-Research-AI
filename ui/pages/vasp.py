"""Check VASP calculations and prepare input files."""

import tempfile
from dataclasses import asdict
from pathlib import Path

import streamlit as st

from core.config import get_settings
from tools import vasp_reader
from tools.vasp_inputs import KINDS, make_incar, make_kpoints
from ui.components import ask_agent, pick_structure, show_findings, storage_errors


@storage_errors
def render() -> None:
    st.title("VASP Workspace")
    check_tab, prepare_tab = st.tabs(["Check a calculation", "Prepare inputs"])
    with check_tab:
        _check()
    with prepare_tab:
        _prepare()


def _check() -> None:
    root = get_settings().database_path.parent / "calculations"
    folders = vasp_reader.find_folders(root) if root.exists() else []
    source = st.radio("Files", ["Folder", "Upload"], horizontal=True)
    if source == "Folder":
        if not folders:
            st.info(f"Copy a calculation folder into {root} and reload this page.")
            return
        folder = st.selectbox(
            "Calculation", folders, format_func=lambda path: str(path.relative_to(root))
        )
        if st.button("Check", type="primary"):
            _run_check(folder.name, folder)
    else:
        uploads = st.file_uploader(
            "VASP files of one calculation", accept_multiple_files=True, key="vasp_files"
        )
        st.caption("Keep the original names: " + ", ".join(vasp_reader.FILES))
        if uploads and st.button("Check", type="primary"):
            known = [file for file in uploads if file.name in vasp_reader.FILES]
            if len(known) < len(uploads):
                st.warning("Files with other names were ignored.")
            with tempfile.TemporaryDirectory() as temporary:
                for file in known:
                    (Path(temporary) / file.name).write_bytes(file.getvalue())
                _run_check("Uploaded files", Path(temporary))
    if "vasp_report" in st.session_state:
        _show(*st.session_state["vasp_report"])


def _run_check(name: str, folder: Path) -> None:
    with st.spinner("Reading files..."):
        report = vasp_reader.check_folder(folder)
        incar = folder / "INCAR"
        text = incar.read_text(encoding="utf-8", errors="replace") if incar.is_file() else None
    st.session_state["vasp_report"] = (name, report, text)


def _show(name: str, report: dict, incar: str | None) -> None:
    st.header(name)
    st.caption("Files read: " + (", ".join(report["files"]) or "none"))
    show_findings(report["findings"])
    runs = report["runs"]
    if runs:
        _values(runs)
    ask_agent(
        "vasp_agent",
        {
            "findings": [asdict(finding) for finding in report["findings"]],
            "runs": [{**asdict(r), "energies": r.energies[-10:],
                      "electronic_steps": r.electronic_steps[-10:]} for r in runs],
            "units": "energies eV (sigma to 0), force eV/angstrom, pressure kB, "
                     "magnetization Bohr magneton per cell, elapsed s",
            "INCAR": incar,
            "potentials": report["potentials"],
            "structures": {k: s.formula for k, s in report["structures"].items()},
        },
        "Can I use these results, and what should I do next?",
    )


def _values(runs: list) -> None:
    def first(attribute: str):
        """Take a value from the first file that states it."""
        for run in runs:
            if (value := getattr(run, attribute)) is not None:
                return value, run.source
        return None, "Not found"

    energy, energy_source = first("energy")
    atoms, _ = first("atoms")
    rows = [("Total energy (sigma to 0)", energy, "eV", 6, energy_source)]
    if energy is not None and atoms:
        rows.append(("Energy per atom", energy / atoms, "eV/atom", 6, energy_source))
    for label, attribute, unit, digits in (
        ("Fermi energy", "fermi", "eV", 4),
        ("Largest force", "max_force", "eV/Å", 4),
        ("Pressure", "pressure", "kB", 2),
        ("Magnetic moment", "magnetization", "μB per cell", 4),
        ("Atoms", "atoms", "", 0),
        ("Elapsed time", "elapsed", "s", 0),
    ):
        value, source = first(attribute)
        rows.append((label, value, unit, digits, source))
    st.subheader("Values")
    st.dataframe(
        [
            {
                "Quantity": label,
                "Value": "Not available" if value is None else f"{value:.{digits}f}",
                "Unit": unit,
                "Source": source,
            }
            for label, value, unit, digits, source in rows
        ],
        hide_index=True,
    )
    st.caption("The Fermi energy of this run is not aligned to the vacuum level.")
    energies = max((run.energies for run in runs), key=len)
    if len(energies) > 1:
        st.subheader("Energy during the relaxation")
        st.line_chart(
            {
                "Ionic step": list(range(1, len(energies) + 1)),
                "Energy relative to the last step (meV)": [
                    1000 * (value - energies[-1]) for value in energies
                ],
            },
            x="Ionic step",
            y="Energy relative to the last step (meV)",
        )


def _prepare() -> None:
    st.write("Creates templates. Review every value before you run VASP.")
    picked = pick_structure("vasp_structure")
    if picked is None:
        return
    from tools.structure_analyzer import layer, to_poscar

    _, structure = picked
    left, right = st.columns(2)
    kind = left.selectbox("Calculation type", KINDS)
    encut = left.number_input("ENCUT (eV)", 100, 2000, 520, 10)
    spacing = left.number_input("K-point spacing (1/Å)", 0.05, 1.0, 0.2, 0.01)
    metal = right.checkbox("Metal")
    spin = right.checkbox("Spin-polarized", value=True)
    vdw = right.checkbox("Van der Waals correction (DFT-D3)")
    vacuum = layer(structure)[1]
    if vacuum is not None:
        st.info(f"Slab with {vacuum:.1f} Å vacuum along c: one k-point along c, fixed cell.")
    files = {
        "INCAR": make_incar(structure, kind, int(encut), spin, metal, vdw),
        "KPOINTS": make_kpoints(structure, spacing),
        "POSCAR": to_poscar(structure),
    }
    for name, text in files.items():
        st.subheader(name)
        st.code(text, language=None)
        st.download_button(f"Download {name}", text, name)
    elements = " ".join(dict.fromkeys(site.specie.symbol for site in structure))
    st.info(
        f"POTCAR is licensed, so this app does not create it. Build it from your own VASP "
        f"files in this order: {elements}"
    )
