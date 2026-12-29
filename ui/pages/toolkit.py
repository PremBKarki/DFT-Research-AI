"""One place to get a crystal and work with it: diffraction, distances, defects, surfaces, inputs."""

import re
from dataclasses import asdict

import streamlit as st

from tools import job_setup, materials_database
from tools import materials_toolkit as toolkit
from tools.structure_analyzer import (
    StructureError, layer, read_structure, summarize, to_cif, to_poscar,
)
from tools.vasp_inputs import KINDS
from ui import plots
from ui.components import ask_agent, escape, pick_structure

EXAMPLES = "Examples: XRD of NaCl · surface of Cu (111) · vacancy in TiO2 · VASP inputs for ScN"

# Pages of this app for each kind of work.
MORE = {
    "Set up calculations": ("VASP Workspace", "Quantum ESPRESSO Workspace", "DFT Software Center"),
    "Analyse": ("Structure Analysis", "Electronic Properties", "Mechanical Properties",
                "Dynamical Properties"),
    "Plot": ("Material Comparison", "Optical Properties", "VESTA Visualization"),
    "Databases": ("Materials Database", "Literature Search", "Research Resources"),
    "Write": ("Scientific Writing", "Research Project Manager"),
}


def render() -> None:
    st.title("Materials Toolkit")
    st.write("Write what you need. The app finds the crystal in three databases and opens the tool.")
    with st.form("toolkit_command"):
        command = st.text_input("What do you need?", placeholder="e.g. XRD of NaCl")
        st.caption(EXAMPLES)
        submitted = st.form_submit_button("Go", type="primary")
    if submitted:
        _run(command)
    source = st.radio("Crystal from", ["Databases", "Upload"], horizontal=True, key="toolkit_source")
    picked = _from_database() if source == "Databases" else pick_structure("toolkit_file")
    # The tool stays on the page without a crystal, so that a command can choose it.
    tool = st.segmented_control(
        "Tool", toolkit.TOOLS, key="toolkit_tool", default=None if "toolkit_tool" in st.session_state
        else toolkit.DATABASE,
    )
    if picked is not None and tool:
        name, structure = picked
        try:
            facts = _TOOLS[tool](structure)
        except (StructureError, ValueError) as error:
            st.error(str(error))
        else:
            if facts:
                ask_agent("structure_agent", {"crystal": name, "tool": tool,
                                              "summary": asdict(summarize(structure)), **facts},
                          "What should I notice in this result?")
    elif picked is None:
        st.info("Search for a formula above, or upload a structure file.")
    _more()


def _run(command: str) -> None:
    """Search the crystal and choose the tool that the command names."""
    try:
        tool, formula, plane = toolkit.read_command(command)
        with st.spinner(f"Searching {formula} in three databases..."):
            result = materials_database.search(formula)
    except ValueError as error:
        st.error(str(error))
        return
    st.session_state["toolkit_result"] = (formula, result)
    st.session_state["toolkit_source"] = "Databases"
    st.session_state["toolkit_tool"] = tool
    st.session_state.pop("toolkit_entry", None)
    if plane:
        for axis, value in zip("hkl", plane, strict=True):
            st.session_state[f"toolkit_{axis}"] = value


def _from_database():
    if "toolkit_result" not in st.session_state:
        return None
    formula, result = st.session_state["toolkit_result"]
    for problem in result.problems:
        st.warning(problem)
    # Within one source, the most stable entry comes first. Energies of sources are not compared.
    entries = sorted(
        (entry for entry in result.materials if entry.cell),
        key=lambda e: e.hull_distance if e.hull_distance is not None else float("inf"),
    )
    entries.sort(key=lambda e: list(materials_database._SOURCES).index(e.source))
    entries = list({(e.source, e.entry): e for e in reversed(entries)}.values())[::-1]
    if not entries:
        st.info(f"No structure of {formula} was found in the databases that answered.")
        return None
    entry = st.selectbox("Entry", entries, format_func=_label, key="toolkit_entry")
    st.caption(
        f"[Open the entry]({entry.url}). Calculated structure at 0 K, so lattice constants differ "
        "a little from experiment. Choose the phase you study; the first entry is not always it."
    )
    try:
        return f"{formula}, {entry.source} {entry.entry}", toolkit.build(entry)
    except StructureError as error:
        st.error(str(error))
        return None


def _label(entry) -> str:
    parts = [entry.source, entry.entry, entry.space_group or "space group not stated",
             f"{entry.atoms} atoms" if entry.atoms else ""]
    if entry.kind:
        parts.append(entry.kind)
    if entry.hull_distance is not None:
        parts.append(f"{entry.hull_distance:.3f} eV/atom above hull")
    return " · ".join(filter(None, parts))


def _database(structure) -> dict | None:
    """Show the crystal, and all database values if it comes from a search."""
    s = summarize(structure)
    st.dataframe(
        [
            {"Property": "Formula", "Value": s.formula},
            {"Property": "Space group", "Value": f"{s.space_group} (No. {s.space_group_number})"},
            {"Property": "Crystal system", "Value": s.crystal_system},
            {"Property": "Atoms in cell", "Value": str(s.atoms)},
            {"Property": "a, b, c", "Value": f"{s.a:.4f}, {s.b:.4f}, {s.c:.4f} Å"},
            {"Property": "α, β, γ", "Value": f"{s.alpha:.2f}, {s.beta:.2f}, {s.gamma:.2f}°"},
        ],
        hide_index=True,
    )
    if st.session_state["toolkit_source"] == "Databases":
        number = st.column_config.NumberColumn
        st.dataframe(
            [vars(m) | {"cell": None} for m in st.session_state["toolkit_result"][1].materials],
            hide_index=True,
            column_order=["source", "entry", "kind", "method", "space_group", "formation_energy",
                          "hull_distance", "band_gap"],
            column_config={
                "source": "Source", "entry": "Entry", "kind": "Type", "method": "Method",
                "space_group": "Space group",
                "formation_energy": number("Formation energy (eV/atom)", format="%.3f"),
                "hull_distance": number("Hull distance (eV/atom)", format="%.3f"),
                "band_gap": number("Band gap (eV)", format="%.3f"),
            },
        )
        st.caption("Compare energies only within one source and method. These functionals usually "
                   "underestimate band gaps. Materials Project and OQMD: CC BY 4.0 (entries from "
                   "GNoME: non-commercial use only); JARVIS-DFT: NIST. Cite the source of a value.")
    _downloads("crystal", {s.formula: structure})
    return {}


def _xrd(structure) -> dict | None:
    left, right = st.columns(2)
    radiation = left.selectbox("Radiation", toolkit.RADIATION)
    width = right.number_input("Peak width for the plot (°)", 0.02, 2.0, 0.2, 0.02)
    first, last = st.slider("Range of 2θ (°)", 5, 150, (10, 90))
    if first == last:
        st.info("Choose a range.")
        return None
    peaks = toolkit.xrd(structure, toolkit.RADIATION[radiation], first, last)
    if not peaks:
        st.info("There is no peak in this range.")
        return None
    x, y = toolkit.broaden(peaks, width, first, last)
    plots.show(plots.Plot("2θ (°)", "Intensity (%)", [plots.Line(radiation, x, y)],
                          x_range=(first, last)), "xrd")
    number = st.column_config.NumberColumn
    rows = [{"hkl": " ".join(map(str, p.hkl)), "angle": p.angle, "spacing": p.spacing,
             "intensity": p.intensity, "planes": p.planes} for p in peaks]
    st.dataframe(rows, hide_index=True, column_config={
        "hkl": "h k l", "angle": number("2θ (°)", format="%.3f"),
        "spacing": number("d (Å)", format="%.4f"),
        "intensity": number("Intensity (%)", format="%.1f"), "planes": "Planes",
    })
    st.caption(
        "Powder of perfect crystals, without heat vibration, preferred orientation or background. "
        "Compare angles first; measured intensities can differ clearly. A calculated lattice "
        "constant shifts all peaks. Indices belong to the conventional cell."
    )
    return {"radiation": radiation, "strongest_peaks": sorted(
        rows, key=lambda row: -row["intensity"])[:15], "units": "degrees, angstrom, percent"}


def _rdf(structure) -> dict | None:
    left, right = st.columns(2)
    cutoff = left.slider("Largest distance (Å)", 3.0, 12.0, 8.0, 0.5)
    step = right.select_slider("Shell thickness (Å)", [0.02, 0.05, 0.1, 0.2], value=0.1)
    r, g, inside = toolkit.rdf(structure, cutoff, step)
    plots.show(plots.Plot("Distance (Å)", "g(r)", [plots.Line("g(r)", r, g)]), "rdf")
    rows = [{"Distance (Å)": round(float(d), 3), "Atoms closer than the shell end": float(n)}
            for d, value, n in zip(r, g, inside, strict=True) if value > 0]
    st.dataframe(rows, hide_index=True)
    st.caption("Mean over all atoms, at rest. In a perfect crystal the peaks are sharp, so their "
               "height depends on the shell thickness. The number of atoms does not.")
    return {"shells": rows[:15], "units": "distance angstrom, centre of each shell"}


def _defect(structure) -> dict | None:
    elements = [element.symbol for element in structure.composition.elements]
    left, right = st.columns(2)
    element = left.selectbox("Atom to change", elements)
    replacement = right.text_input(
        "Replace with (leave empty for a vacancy)", max_chars=2, placeholder="e.g. N"
    ).strip() or None
    columns = st.columns(3)
    repeats = tuple(
        int(column.number_input(f"Repeat along {axis}", 1, 10, value))
        for column, axis, value in zip(columns, "abc", toolkit.repeats_for(structure), strict=True)
    )
    st.caption("The suggested size keeps copies of the defect at least 10 Å apart. Test a larger "
               "cell: the energy of a defect converges slowly, above all if it is charged.")
    cells = toolkit.point_defects(structure, element, replacement, repeats)
    st.dataframe([{"Defect": cell.name, **cell.facts} for cell in cells], hide_index=True)
    st.caption("One defect for each kind of site. Magnetic order is not considered, although it can "
               "make equal sites different.")
    _downloads("defects", {cell.name: cell.structure for cell in cells})
    return {"defects": [{"name": cell.name, **cell.facts} for cell in cells], "repeats": repeats}


def _surface(structure) -> dict | None:
    columns = st.columns(3)
    for axis in "hkl":  # a command can set these before the fields exist
        st.session_state.setdefault(f"toolkit_{axis}", 1)
    plane = tuple(int(column.number_input(axis, -9, 9, key=f"toolkit_{axis}"))
                  for column, axis in zip(columns, "hkl", strict=True))
    left, right = st.columns(2)
    thickness = left.number_input("Smallest thickness (Å)", 3.0, 40.0, 10.0, 1.0)
    vacuum = right.number_input("Smallest vacuum (Å)", 10.0, 40.0, 15.0, 1.0)
    cells = toolkit.slabs(structure, plane, thickness, vacuum)
    number = st.column_config.NumberColumn
    st.dataframe([cell.facts for cell in cells], hide_index=True, column_config={
        name: number(name, format="%.2f") for name in ("Thickness (Å)", "Vacuum (Å)", "Area (Å²)")
    })
    if not all(cell.facts["Two equal surfaces"] for cell in cells):
        st.warning("At least one slab has two different surfaces. Its surface energy is only a mean of "
                   "both, and it can have a dipole: use LDIPOL and IDIPOL = 3.")
    st.caption("Thickness and vacuum are measured between atomic centres. Indices belong to the "
               "conventional cell. The surfaces are cut from the bulk without "
               "reconstruction. Test the energy with more layers.")
    _downloads("slabs", {cell.name: cell.structure for cell in cells})
    return {"plane": plane, "slabs": [cell.facts for cell in cells]}


def _inputs(structure) -> dict | None:
    uploads = st.file_uploader(
        "More structures for the same settings (POSCAR, CONTCAR or CIF)",
        accept_multiple_files=True, key="toolkit_more",
    )
    structures = {_folder(summarize(structure).formula, {}): structure}
    for upload in uploads[:50]:
        text = upload.getvalue().decode("utf-8", errors="replace")
        try:
            other = read_structure(upload.name, text)
        except StructureError as error:
            st.error(f"{escape(upload.name)}: {error}")
            continue
        structures[_folder(other.composition.reduced_formula, structures)] = other
    if len(uploads) > 50:
        st.warning("Only the first 50 files are used.")
    _package("inputs", structures)
    return None


def _folder(name: str, used) -> str:
    """Return a safe folder name that is not used yet."""
    name = re.sub(r"[^A-Za-z0-9_-]", "", name) or "structure"
    number, free = 1, name
    while free in used:
        number += 1
        free = f"{name}_{number}"
    return free


def _package(key: str, structures: dict) -> None:
    left, right = st.columns(2)
    kind = left.selectbox("Calculation type", KINDS, key=f"{key}_kind")
    encut = left.number_input("ENCUT (eV)", 100, 2000, 520, 10, key=f"{key}_encut")
    spacing = left.number_input("K-point spacing (1/Å)", 0.05, 1.0, 0.2, 0.01, key=f"{key}_k")
    metal = right.checkbox("Metal", key=f"{key}_metal")
    spin = right.checkbox("Spin-polarized", value=True, key=f"{key}_spin")
    vdw = right.checkbox("Van der Waals correction (DFT-D3)", key=f"{key}_vdw")
    files = toolkit.vasp_files(structures, kind, int(encut), spacing, spin, metal, vdw)
    with st.expander(f"Files: {len(files)}, folders: {len(structures)}"):
        shown = st.selectbox("Show", files, key=f"{key}_show")
        st.code(files[shown], language=None)
    st.download_button("Download VASP inputs (ZIP)", job_setup.to_zip("vasp_inputs", files),
                       "vasp_inputs.zip", "application/zip", key=f"{key}_zip", type="primary")
    st.caption("These are templates. Review every value, and add POTCAR from your own VASP files. For "
               "a workflow with several steps, use VASP Workspace > Complete setup.")


def _downloads(key: str, structures: dict) -> None:
    name = st.selectbox("Structure", structures, key=f"{key}_name") if len(structures) > 1 else (
        next(iter(structures)))
    chosen = structures[name]
    if (gap := layer(chosen)[1]) is not None:
        st.caption(f"Vacuum along c: {gap:.1f} Å.")
    with st.container(horizontal=True):
        st.download_button("POSCAR", to_poscar(chosen), f"{name}.vasp", key=f"{key}_poscar")
        st.download_button("CIF", to_cif(chosen), f"{name}.cif", key=f"{key}_cif")
    if key != "crystal" and st.toggle("VASP inputs for all of them", key=f"{key}_package"):
        _package(key, {_folder(label, {}): cell for label, cell in structures.items()})


def _more() -> None:
    with st.expander("More tools in this app"):
        pages = st.session_state.get("pages", {})
        for column, (group, titles) in zip(st.columns(len(MORE)), MORE.items(), strict=True):
            column.markdown(f"**{group}**")
            for title in titles:
                if title in pages:
                    column.page_link(pages[title])
                else:
                    column.write(title)
        st.caption(
            "The idea of one toolkit for these tasks comes from "
            "[JARVIS-Tools](https://github.com/atomgptlab/jarvis-tools) (K. Choudhary et al., "
            "npj Comput. Mater. 6, 173 (2020)). This page is separate work and contains none of its "
            "code. Use JARVIS-Tools itself for machine learning, STM images, LAMMPS and Wannier models."
        )


_TOOLS = {
    toolkit.DATABASE: _database, toolkit.XRD: _xrd, toolkit.RDF: _rdf, toolkit.DEFECT: _defect,
    toolkit.SURFACE: _surface, toolkit.INPUTS: _inputs,
}
