"""Prepare files for the VESTA program."""

from dataclasses import asdict
from pathlib import Path

import streamlit as st

from core.config import ROOT, get_settings
from ui.components import ask_agent, pick_structure, storage_errors


@storage_errors
def render() -> None:
    st.title("VESTA Visualization")
    st.write(
        "Prepare files here, then open them in [VESTA](https://jp-minerals.org/vesta/en/), a "
        "separate free program."
    )
    structure_tab, density_tab = st.tabs(["Structure", "Spin density"])
    with structure_tab:
        _structure()
    with density_tab:
        _density()


def _structure() -> None:
    picked = pick_structure("vesta_file")
    if picked is None:
        return
    from tools import structure_analyzer as analyzer

    _, structure = picked
    columns = st.columns(3)
    repeats = tuple(
        int(column.number_input(f"Cells along {axis}", 1, 10, 1, key=f"vesta_{axis}"))
        for column, axis in zip(columns, "abc", strict=True)
    )
    try:
        structure = analyzer.transform(structure, "supercell", repeats)
        summary = analyzer.summarize(structure)
        pairs = analyzer.neighbours(structure)
    except analyzer.StructureError as error:
        st.error(str(error))
        return
    name = summary.formula
    st.download_button("Download CIF for VESTA", analyzer.to_cif(structure), f"{name}.cif")
    st.download_button(
        "Download POSCAR for VESTA", analyzer.to_poscar(structure), f"{name}.vasp"
    )
    ask_agent(
        "vesta_agent",
        {"summary": asdict(summary), "neighbours": pairs, "units": "angstrom, degrees"},
        "How do I make a clear side view and top view for a paper?",
    )


def _density() -> None:
    st.write(
        "VESTA opens CHGCAR directly and shows the total charge. This tool writes the spin "
        "density (spin up minus spin down) to a new file. CHGCAR is not changed."
    )
    root = get_settings().database_path.parent / "calculations"
    sources = sorted(root.rglob("CHGCAR"))
    if not sources:
        st.info(f"Copy a calculation folder with CHGCAR into {root} and reload this page.")
        return
    source: Path = st.selectbox(
        "CHGCAR", sources, format_func=lambda path: str(path.relative_to(root))
    )
    if st.button("Write spin density", type="primary"):
        from tools.volumetric import write_spin_density

        label = "_".join(source.relative_to(root).parent.parts) or "calculation"
        target = ROOT / "outputs" / "exports" / f"{label}_spin_density.vasp"
        try:
            with st.spinner("Reading CHGCAR. Large files take a while..."):
                moment = write_spin_density(source, target)
        except ValueError as error:
            st.error(str(error))
        else:
            st.success(f"Saved {target}")
            st.write(
                f"Integrated moment: {moment:.3f} μB per cell. It should be close to the value "
                "in OUTCAR."
            )
