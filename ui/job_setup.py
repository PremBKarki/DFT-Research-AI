"""Form for a complete VASP or Quantum ESPRESSO package. Nothing is started here."""

import streamlit as st

from tools import job_setup
from ui.components import pick_calculation, show_findings


def render(code: str) -> None:
    """Show the form; `code` is "vasp" or "qe"."""
    vasp = code == "vasp"
    st.write("Makes all input files and one `run.sh` for a computer that has "
             + ("VASP." if vasp else "Quantum ESPRESSO.")
             + " This app does not start the calculation.")
    st.caption("Structure and settings are taken from a VASP calculation. A folder or upload with "
               "only a POSCAR also works.")
    picked = pick_calculation(
        f"job_{code}", ("CONTCAR", "POSCAR", "INCAR", "KPOINTS", "OUTCAR"),
        job_setup.from_folder, "Read settings", find=("CONTCAR", "POSCAR"),
    )
    if picked is None:
        return
    name, files, (found, notes) = picked
    formula = found.structure.composition.reduced_formula
    st.header(f"{formula}: {name}")
    for note in notes:
        st.warning(note)
    for note in job_setup.kind_notes(found):
        st.info(note)
    # New files give a new form, so old answers are not kept for another structure.
    key = f"job_{code}_{hash(tuple(files.values()))}"
    try:
        setup, steps = _form(found, vasp, key)
        package = (job_setup.vasp_package if vasp else job_setup.qe_package)(setup, steps)
    except ValueError as error:
        st.error(str(error))
        return
    if vasp:
        _check(setup, package)
    else:
        for note in job_setup.qe_notes(setup):
            st.warning(note)
    st.subheader("Files")
    path = st.selectbox("Show", list(package), key=f"{key}_show")
    st.code(package[path], language="bash" if path.endswith(".sh") else None)
    folder = f"{formula}_{code}"
    st.download_button("Download package (ZIP)", job_setup.to_zip(folder, package), f"{folder}.zip",
                       type="primary", key=f"{key}_download")
    st.info(
        "POTCAR is licensed, so it is not in the package. run.sh joins your own files in the "
        "right order." if vasp else
        "Pseudopotentials are not in the package. Put them into the folder pseudo next to run.sh "
        "and set ecutwfc and ecutrho to the values advised for them."
    )
    st.caption("Unzip it on the other computer, check the first lines of run.sh and start "
               "`bash run.sh`. Then copy the finished folder into data/calculations and open "
               "Electronic Properties, Material Comparison, or AI Research Assistant > Workflows.")


def _form(found: job_setup.Setup, vasp: bool, key: str) -> tuple[job_setup.Setup, list[str]]:
    known = dict(job_setup.VASP_STEPS if vasp else job_setup.QE_STEPS)
    if vasp and not found.slab:
        del known["lattice"]
    if found.kind == "molecule":
        del known["bands"]
    steps = st.multiselect("Steps", list(known), [s for s in known if s not in ("optics", "converge")],
                           format_func=known.get, key=f"{key}_steps")
    if not vasp and "converge" not in steps:
        st.caption("For a new material or new pseudopotentials, add the convergence tests.")
    left, right = st.columns(2)
    if vasp:
        cutoff = left.number_input("ENCUT (eV)", 100.0, 2000.0, float(found.cutoff), 10.0,
                                   key=f"{key}_cutoff")
    else:
        cutoff = left.number_input(
            "ecutwfc (Ry)", 10.0, 300.0, 60.0, 5.0, key=f"{key}_cutoff",
            help="Depends on the pseudopotentials. The VASP value cannot be used.")
    grid = left.text_input("K-point grid", " ".join(map(str, found.grid)), key=f"{key}_grid")
    metal = left.checkbox("Metal", found.metal, key=f"{key}_metal")
    moments = left.text_input(
        "Starting moment of each atom (μB)",
        " ".join(f"{m:g}" for m in found.moments or []), key=f"{key}_moments",
        help="In the order of POSCAR; 3*0 means three zeros. Empty means no spin.")
    potentials, hubbard = elements(found.elements, found.potentials, found.hubbard, vasp, key, right)
    lattice = []
    if "lattice" in steps:
        a = found.structure.lattice.a
        columns = st.columns(3)
        first = columns[0].number_input("Smallest a (Å)", 1.0, 100.0, round(0.97 * a, 2), 0.01,
                                        key=f"{key}_first")
        last = columns[1].number_input("Largest a (Å)", 1.0, 100.0, round(1.02 * a, 2), 0.01,
                                       key=f"{key}_last")
        step = columns[2].number_input("Step (Å)", 0.005, 1.0, round(0.007 * a, 2) or 0.01, 0.005,
                                       format="%.3f", key=f"{key}_step")
        lattice = job_setup.scan_values(first, last, step)
        st.caption(f"{len(lattice)} sizes. b changes with a; c stays fixed.")
    cores, scheduler, hours = computer(key)
    numbers = read_grid(grid)
    values = job_setup.expand(moments)
    if moments.strip() and not values:
        raise ValueError("The starting moments must be numbers.")
    return job_setup.Setup(
        found.structure, cutoff, numbers, metal, values or None,
        {e: u for e, u in hubbard.items() if u}, potentials, found.other, lattice,
        cores, scheduler, hours,
    ), steps


def elements(names: list[str], known: dict[str, str], values: dict[str, float], vasp: bool, key: str,
             place) -> tuple[dict[str, str], dict[str, float]]:
    """Ask for the potential and U of each element. `known` and `values` are the ones that were found."""
    potentials, hubbard = {}, {}
    for element in names:
        label = f"{element}: " + ("folder of your POTCAR" if vasp else "pseudopotential file")
        default = known.get(element, element) if vasp else f"{element}.UPF"
        potentials[element] = place.text_input(label, default, key=f"{key}_pot_{element}").strip()
        try:
            shell = job_setup.shell(element)[1]
        except ValueError:
            continue
        if shell.endswith("p") and element not in values:
            continue
        hubbard[element] = place.number_input(
            f"{element}: U for {shell} (eV)", 0.0, 15.0, values.get(element, 0.0), 0.5,
            key=f"{key}_u_{element}")
    return potentials, hubbard


def computer(key: str) -> tuple[int, str, int]:
    """Ask for cores, job system and time limit."""
    columns = st.columns(3)
    cores = columns[0].number_input("Cores", 1, 4096, 8, key=f"{key}_cores")
    scheduler = columns[1].selectbox("Job system", job_setup.SCHEDULERS, key=f"{key}_scheduler")
    hours = columns[2].number_input("Time limit (hours)", 1, 720, 24, key=f"{key}_hours",
                                    disabled=scheduler == "None")
    return int(cores), scheduler, int(hours)


def read_grid(text: str) -> tuple[int, int, int]:
    numbers = text.split()
    if len(numbers) != 3 or not all(n.isdecimal() and 0 < int(n) < 200 for n in numbers):
        raise ValueError("The k-point grid needs three whole numbers, for example 12 12 1.")
    return tuple(int(n) for n in numbers)


def _check(setup: job_setup.Setup, package: dict[str, str]) -> None:
    from tools.vasp_inputs import check_inputs

    found = {}
    for path, text in package.items():
        if path.endswith("/INCAR"):
            step = path.split("/")[0]
            for finding in check_inputs(text, package[f"{step}/KPOINTS"], setup.structure, []):
                found.setdefault(str(finding), finding)
    show_findings(list(found.values()))
