"""Forms for packages with many VASP runs: several compounds, and magnetic orders. Nothing is started here."""

from dataclasses import replace

import streamlit as st

from core.config import get_settings
from tools import job_sets, job_setup
from tools.structure_analyzer import StructureError, kpoint_grid, read_structure
from ui.components import pick_calculation, show_findings
from ui.job_setup import computer, elements, read_grid


def orders() -> None:
    st.write("Compares magnetic orders of one compound. The orders come from the symmetry of your structure, "
             "so this works for any compound with magnetic atoms.")
    st.caption("Use a relaxed structure. A folder or upload with only a POSCAR also works.")
    picked = pick_calculation("orders", ("CONTCAR", "POSCAR", "INCAR", "KPOINTS", "OUTCAR"),
                              job_setup.from_folder, "Read settings", find=("CONTCAR", "POSCAR"))
    if picked is None:
        return
    name, files, (found, notes) = picked
    formula = found.structure.composition.reduced_formula
    st.header(f"{formula}: {name}")
    for note in notes:
        if "MAGMOM" not in note:  # the moments are chosen here
            st.warning(note)
    if found.other.get("NUPDOWN", "-1").strip() != "-1":
        st.warning("NUPDOWN fixes the total moment, so it is left out here.")
    key = f"orders_{hash(tuple(files.values()))}"
    try:
        _orders(found, formula, key)
    except ValueError as error:
        st.error(str(error))


def _orders(found: job_setup.Setup, formula: str, key: str) -> None:
    names = found.elements
    usual = job_sets.start_moments(names)
    st.subheader("Magnetic atoms")
    sizes = {}
    for element, column in zip(names, st.columns(len(names)), strict=True):
        sizes[element] = column.number_input(f"{element}: moment (μB)", 0.0, 10.0, usual[element], 0.5,
                                             key=f"{key}_m_{element}")
    st.caption("Starting values, a little larger than the expected moment. 0 means not magnetic.")
    left, right = st.columns(2)
    magnetic = [e for e in names if sizes[e]]
    repeats = left.text_input(
        "Repeat the cell", " ".join(map(str, job_sets.suggest_repeats(found.structure, magnetic))),
        key=f"{key}_repeats", help="Orders that alternate from cell to cell need a repeated cell.")
    most = right.number_input("Largest number of orders", 3, 40, 6, key=f"{key}_most",
                              help="With NM (no moments) and FM. Each order needs two runs.")
    cell = job_sets.supercell(found, read_grid(repeats))
    # Found before the settings are asked, so that a cell that is too large is reported at once.
    listed, left_out = job_sets.find_orders(cell.structure, sizes, int(most))
    st.dataframe([{
        "Order": o.name,
        "Nearest neighbours opposite": "-" if o.opposite is None else f"{o.opposite:.0%}",
        "Moments of the magnetic atoms (order of POSCAR)": "none" if not any(o.moments) else " ".join(
            f"{m:g}" for m, site in zip(o.moments, cell.structure, strict=True) if sizes[site.specie.symbol]),
    } for o in listed], hide_index=True)
    if left_out:
        st.warning(f"{left_out} further orders fit into this cell. Simple ones were taken first, but the "
                   "lowest one can be among the others.")
    chosen = st.multiselect("Orders to calculate", [o.name for o in listed], [o.name for o in listed],
                            key=f"{key}_chosen_{repeats}_{most}")
    left, right = st.columns(2)
    cutoff = left.number_input("ENCUT (eV)", 100.0, 2000.0, float(found.cutoff), 10.0, key=f"{key}_cutoff")
    grid = left.text_input("K-point grid of the repeated cell", " ".join(map(str, cell.grid)),
                           key=f"{key}_grid_{repeats}")
    metal = left.checkbox("Metal", found.metal, key=f"{key}_metal")
    change = found.kind == "crystal" and left.checkbox(
        "Relax the cell in each order", key=f"{key}_cell",
        help="Without this, only the atoms move.")
    potentials, hubbard = elements(names, found.potentials, found.hubbard, True, key, right)
    cores, scheduler, hours = computer(key)
    setup = replace(cell, cutoff=cutoff, grid=read_grid(grid), metal=metal, potentials=potentials,
                    hubbard={e: u for e, u in hubbard.items() if u}, cores=cores, scheduler=scheduler, hours=hours)
    package = job_sets.orders_package(setup, [o for o in listed if o.name in chosen], change)
    st.write(f"{len(setup.structure)} atoms, {2 * len(chosen)} runs.")
    _show(package, {name: setup.structure for name in chosen}, f"{formula}_orders", key)


def compounds() -> None:
    st.write("Relaxes several compounds with the same settings, so that their results can be compared. "
             "Crystals, layers, wires and molecules can be mixed.")
    try:
        _compounds()
    except ValueError as error:
        st.error(str(error))


def _compounds() -> None:
    from tools.vasp_reader import find_folders

    root = get_settings().database_path.parent / "calculations"
    source = st.radio("Structures", ["Folders", "Upload"], horizontal=True, key="sets_source")
    found, names = [], []
    if source == "Folders":
        folders = find_folders(root, ("CONTCAR", "POSCAR")) if root.exists() else []
        if not folders:
            st.info(f"Copy folders with a POSCAR or CONTCAR into {root} and reload this page.")
            return
        for folder in st.multiselect("Calculations", folders, key="sets_folders",
                                     format_func=lambda path: str(path.relative_to(root))):
            found.append(job_setup.from_folder(folder)[0])
            names.append(str(folder.relative_to(root)))
    else:
        uploads = st.file_uploader("One POSCAR or CIF file for each compound", accept_multiple_files=True,
                                   key="sets_files")
        for file in uploads or []:
            try:
                structure = read_structure(file.name, file.getvalue().decode("utf-8", errors="replace"))
            except StructureError as error:
                raise ValueError(f"{file.name}: {error}") from error
            found.append(job_setup.Setup(structure, 520, kpoint_grid(structure, 0.2)))
            names.append(file.name)
    if len(found) < 2:
        st.info("Choose at least two compounds.")
        return
    shared, different = job_sets.same_settings(found)
    if different:
        st.warning("These INCAR tags are not the same in all runs, so they are left out: "
                   f"{', '.join(different)}. Add them to every INCAR if you need them.")
    if any(tag in setup.other for setup in found for tag in ("NELECT", "NUPDOWN")):
        st.warning("NELECT and NUPDOWN belong to one compound and are left out: the cells are neutral here.")
    for name, setup in zip(names, found, strict=True):
        for note in job_setup.kind_notes(setup):
            st.info(f"{name}: {note}")
    known, values = {}, {}
    for setup in found:
        for element in setup.elements:
            known.setdefault(element, setup.potentials.get(element, element))
            values.setdefault(element, set()).add(setup.hubbard.get(element, 0.0))
    if unlike := [e for e, u in values.items() if len(u) > 1]:
        st.warning(f"U is not the same in all runs for {', '.join(unlike)}. Check the value below.")
    key = f"sets_{hash(tuple(names))}"
    left, right = st.columns(2)
    cutoff = left.number_input("ENCUT (eV)", 100.0, 2000.0, float(max(s.cutoff for s in found)), 10.0,
                               key=f"{key}_cutoff", help="Must be high enough for every element.")
    spacing = left.number_input("K-point spacing (1/Å)", 0.05, 1.0, 0.2, 0.01, key=f"{key}_spacing",
                                help="Gives every cell the same density of k-points.")
    metal = left.checkbox("Metals", any(s.metal for s in found), key=f"{key}_metal",
                          help="Off: small Gaussian smearing, which is safe for semiconductors and insulators.")
    spin = left.checkbox("Spin", True, key=f"{key}_spin")
    potentials, hubbard = elements(list(known), known, {e: max(u) for e, u in values.items() if max(u)},
                                   True, key, right)
    cores, scheduler, hours = computer(key)
    found = [replace(s, cores=cores, scheduler=scheduler, hours=hours) for s in found]
    package = job_sets.compounds_package(found, cutoff, spacing, metal, spin, hubbard, potentials, shared)
    folders = list(dict.fromkeys(path.split("/")[0] for path in package if "/" in path))
    st.dataframe([{
        "Folder": folder, "From": name, "Kind": setup.kind.capitalize(), "Atoms": len(setup.structure),
        "K-points": package[f"{folder}/01_{'lattice' if setup.slab else 'relax'}/KPOINTS"].splitlines()[3],
    } for folder, name, setup in zip(folders, names, found, strict=True)], hide_index=True)
    _show(package, {f: s.structure for f, s in zip(folders, found, strict=True)}, "compounds", key)


def _show(package: dict[str, str], structures: dict, name: str, key: str) -> None:
    from tools.vasp_inputs import check_inputs

    findings = {}
    for path, text in package.items():
        if path.endswith("/INCAR"):
            structure = structures[path.split("/")[0]]
            for finding in check_inputs(text, package[path.replace("INCAR", "KPOINTS")], structure, []):
                findings.setdefault(str(finding), finding)
    show_findings(list(findings.values()))
    st.subheader("Files")
    path = st.selectbox("Show", ["README.txt", *(p for p in package if p != "README.txt")], key=f"{key}_show")
    st.code(package[path], language="bash" if path.endswith(".sh") else None)
    st.download_button("Download package (ZIP)", job_setup.to_zip(name, package), f"{name}.zip",
                       type="primary", key=f"{key}_download")
    st.info("POTCAR is licensed, so it is not in the package. run.sh joins your own files in the right order.")
