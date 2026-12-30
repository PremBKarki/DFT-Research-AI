"""Hubbard U: prepare and read the calculation, and use U in the form of Dudarev."""

from dataclasses import asdict
from pathlib import Path

import streamlit as st

from tools import hubbard, job_setup
from tools.job_setup import shell
from ui.components import (
    finish,
    pick_calculation,
    show_findings,
    show_method,
    show_values,
    storage_errors,
)
from ui.energy_inputs import ask_for_folders, folders
from ui.plots import Line, Plot, show

NEEDED = [
    ("Relaxed structure", "Relax first, then calculate U", "Relax first. hp.x refuses a run that follows "
     "vc-relax directly"),
    ("Magnetic order", "ISPIN = 2 and MAGMOM. Compare several orders with the same U",
     "nspin = 2 and starting_magnetization, with one label for each direction (Ni1, Ni2)"),
    ("Shell with U", "LDAUL = 2 for d, 3 for f, 1 for p, -1 for no U", "HUBBARD card: U Ni-3d 6.0"),
    ("Charge mixing", "LMAXMIX = 4 for d, 6 for f. Needed for bands and DOS", "Nothing to set"),
    ("Projection", "Fixed by POTCAR", "ortho-atomic (recommended) or atomic. U belongs to one of them"),
    ("Aspherical terms", "LASPH = .TRUE.", "Nothing to set"),
    ("Size test for U", "Larger supercells", "More q-points (nq1, nq2, nq3) and k-points"),
    ("Right electronic state", "Read the occupation matrices (LDAUPRINT = 1). Try other starting moments, "
     "or raise U in steps from the last WAVECAR", "Read the occupations in pw.out. Try "
     "starting_ns_eigenvalue"),
    ("Effect of U", "Repeat lattice, moment and gap for several U and show the change",
     "The same"),
    ("Energies", "Compare only runs with the same U on the same elements", "The same, and the same "
     "pseudopotentials and projection"),
    ("Alternatives", "Hybrid functional (HSE06) or cRPA as a check", "Hybrid functional, or DFT + U + V "
     "from hp.x"),
]


@storage_errors
def render() -> None:
    st.title("Hubbard U")
    prepare, results, use, needed = st.tabs(
        ["Prepare the calculation", "Read U", "Use U (Dudarev)", "What else is needed"])
    with prepare:
        _prepare()
    with results:
        _results()
    with use:
        _use()
    with needed:
        st.write("A correct DFT + U study needs more than a number for U.")
        st.table([{"Step": a, "VASP": b, "Quantum ESPRESSO": c} for a, b, c in NEEDED])


def _program(key: str) -> bool:
    """Return True for VASP."""
    return st.radio("Program", ["VASP", "Quantum ESPRESSO"], horizontal=True, key=key) == "VASP"


# Prepare ---------------------------------------------------------------------------------


def _prepare() -> None:
    vasp = _program("hubbard_program")
    st.write("Makes the input files and one `run.sh` that calculate U for your material. This app does "
             "not start the calculation.")
    picked = pick_calculation(
        "hubbard_job", ("CONTCAR", "POSCAR", "INCAR", "KPOINTS", "OUTCAR"), job_setup.from_folder,
        "Read settings", find=("CONTCAR", "POSCAR"),
    )
    st.caption("Use a relaxed structure. A folder or upload with only a POSCAR also works.")
    if picked is None:
        return
    name, files, (found, notes) = picked
    formula = found.structure.composition.reduced_formula
    st.header(f"{formula}: {name}")
    for note in notes:
        st.warning(note)
    if found.hubbard:
        st.info("The U of this run is left out: the response starts from the state without U."
                if vasp else "The U of this run belongs to VASP, so it is not used here.")
    key = f"hubbard_{'vasp' if vasp else 'qe'}_{hash(tuple(files.values()))}"
    try:
        package = (_vasp_form if vasp else _qe_form)(found, key)
    except ValueError as error:
        st.error(str(error))
        return
    st.subheader("Files")
    path = st.selectbox("Show", sorted(package, key=lambda p: ("/" in p, p)), key=f"{key}_show")
    st.code(package[path], language="bash" if path.endswith(".sh") else None)
    folder = f"{formula}_U_{'vasp' if vasp else 'qe'}"
    st.download_button("Download package (ZIP)", job_setup.to_zip(folder, package), f"{folder}.zip",
                       type="primary", key=f"{key}_download")
    st.info("POTCAR is licensed, so it is not in the package. run.sh joins your own files." if vasp else
            "Put your pseudopotentials into the folder pseudo next to run.sh, and set ecutwfc and ecutrho "
            "to the values advised for them.")


def _whole(text: str, what: str) -> tuple[int, int, int]:
    words = text.split()
    if len(words) != 3 or not all(w.isdecimal() and 0 < int(w) < 200 for w in words):
        raise ValueError(f"{what} needs three whole numbers, for example 2 2 1.")
    return tuple(map(int, words))


def _common(found: job_setup.Setup, vasp: bool, key: str) -> job_setup.Setup:
    """Ask for the settings that both programs need."""
    left, right = st.columns(2)
    cutoff = left.number_input(
        "ENCUT (eV)" if vasp else "ecutwfc (Ry)", 10.0, 2000.0, float(found.cutoff) if vasp else 60.0,
        10.0, key=f"{key}_cutoff")
    grid = _whole(left.text_input("K-point grid of this cell", " ".join(map(str, found.grid)),
                                  key=f"{key}_grid"), "The k-point grid")
    metal = left.checkbox("Metal", found.metal, key=f"{key}_metal")
    text = left.text_input(
        "Starting moment of each atom (μB)", " ".join(f"{m:g}" for m in found.moments or []),
        key=f"{key}_moments", help="In the order of POSCAR; 3*0 means three zeros. Empty means no spin.")
    moments = job_setup.expand(text)
    if text.strip() and not moments:
        raise ValueError("The starting moments must be numbers.")
    if moments and len(moments) != len(found.structure):
        raise ValueError(f"{len(found.structure)} starting moments are needed, one for each atom.")
    potentials = {}
    for element in found.elements:
        label = f"{element}: " + ("folder of your POTCAR" if vasp else "pseudopotential file")
        default = found.potentials.get(element, element) if vasp else f"{element}.UPF"
        potentials[element] = right.text_input(label, default, key=f"{key}_pot_{element}").strip()
    columns = st.columns(3)
    cores = columns[0].number_input("Cores", 1, 4096, 8, key=f"{key}_cores")
    scheduler = columns[1].selectbox("Job system", job_setup.SCHEDULERS, key=f"{key}_scheduler")
    hours = columns[2].number_input("Time limit (hours)", 1, 720, 24, key=f"{key}_hours",
                                    disabled=scheduler == "None")
    return job_setup.Setup(found.structure, cutoff, grid, metal, moments or None, {}, potentials,
                           found.other, [], int(cores), scheduler, int(hours))


def _shells(elements: list[str]) -> list[str]:
    """Return the elements whose d or f shell usually gets a U."""
    return [e for e in elements if _shell(e)[-1:] in ("d", "f")]


def _shell(element: str) -> str:
    try:
        return shell(element)[1]
    except ValueError:
        return ""


def _vasp_form(found: job_setup.Setup, key: str) -> dict[str, str]:
    atoms = [i for i, site in enumerate(found.structure) if _shell(site.specie.symbol)]
    if not atoms:
        raise ValueError("No element of this structure has a usual shell for U.")
    first = next((i for i in atoms if _shells([found.structure[i].specie.symbol])), atoms[0])
    atom = st.selectbox(
        "Atom that gets the potential", atoms, atoms.index(first), key=f"{key}_atom",
        format_func=lambda i: f"{i + 1}: {found.structure[i].specie.symbol} "
                              f"{_shell(found.structure[i].specie.symbol)}",
        help="Atoms at different sites can have different U. Make one package for each.")
    repeats = _whole(st.text_input(
        "Supercell", " ".join(map(str, hubbard.suggest_supercell(found.structure))),
        key=f"{key}_supercell"), "The supercell")
    text = st.text_input("Potentials α (eV)", " ".join(f"{a:g}" for a in hubbard.ALPHAS),
                         key=f"{key}_alphas")
    setup = _common(found, True, key)
    alphas = job_setup.expand(text)
    if not alphas:
        raise ValueError("The potentials must be numbers.")
    package = hubbard.vasp_package(setup, atom, repeats, alphas)
    cell = hubbard.isolate(setup, atom, repeats).structure
    distance = hubbard.image_distance(cell)
    st.caption(f"{len(cell)} atoms, {2 * len(set(alphas)) + 1} runs. Copies of the atom are "
               f"{distance:.1f} Å apart.")
    if distance < hubbard.IMAGE:
        st.warning(f"Copies of the atom are only {distance:.1f} Å apart. The example of the VASP wiki has "
                   "9.9 Å. Use a larger supercell.")
    return package


def _qe_form(found: job_setup.Setup, key: str) -> dict[str, str]:
    possible = [e for e in found.elements if _shell(e)]
    elements = st.multiselect("Elements that get a U", possible, _shells(possible),
                              format_func=lambda e: f"{e} {_shell(e)}", key=f"{key}_elements")
    if not elements:
        raise ValueError("Choose the elements that get a U.")
    qgrid = _whole(st.text_input("q-point grid", "2 2 1" if found.slab else "2 2 2", key=f"{key}_q",
                                 help="Takes the place of the supercell. Increase it until U stays the "
                                      "same."), "The q-point grid")
    start = {e: st.number_input(
        f"{e}: U to start from (eV)", 0.0, 15.0, 0.0, 0.1, key=f"{key}_start_{e}",
        help="0 for the first run. For a self-consistent U, enter the result of the last run.")
        for e in elements}
    return hubbard.qe_package(_common(found, False, key), elements, qgrid, start)


# Results ---------------------------------------------------------------------------------


def _results() -> None:
    if _program("hubbard_read"):
        _vasp_results()
    else:
        _qe_results()


@st.cache_data(show_spinner="Reading OUTCAR...", max_entries=200)
def _load(path: str, name: str, version: tuple) -> hubbard.Run:
    # `version` makes Streamlit read a file again after it changed.
    with open(path, encoding="utf-8", errors="replace") as lines:
        return hubbard.read_run(lines, name)


def _vasp_results() -> None:
    source = st.radio("Electrons from", ["Folder", "Upload", "Typed values"], horizontal=True,
                      key="hubbard_source")
    name = source
    try:
        if source == "Typed values":
            text = st.text_area(
                "α (eV), d electrons with fixed charge density, d electrons with free charge density",
                placeholder="0 8.438\n0.1 8.488 8.452", key="hubbard_text",
                help="One line for each potential. The numbers are in the table 'total charge' at the end "
                     "of OUTCAR.")
            if not text.strip():
                return
            result = hubbard.from_text(text)
        elif source == "Upload":
            files = st.file_uploader("All OUTCAR files of one response calculation",
                                     accept_multiple_files=True, key="hubbard_files")
            st.caption("The names do not matter: the potential is read from each file.")
            if not files:
                return
            result = hubbard.from_runs([
                hubbard.read_run(f.getvalue().decode("utf-8", errors="replace").splitlines(),
                                 f"File {i} ({f.name})") for i, f in enumerate(files, 1)])
        else:
            groups: dict[str, list[tuple[str, Path]]] = {}
            for run, folder in folders().items():
                # The package of this page, or any folder with a run for each potential
                if folder.name.startswith(("ground", "fixed_", "relaxed_")):
                    groups.setdefault(str(Path(run).parent), []).append((run, folder))
            if not groups:
                ask_for_folders("the runs ground, fixed_* and relaxed_* of this page")
                return
            name = st.selectbox("Calculation", list(groups), key="hubbard_folder")
            runs = []
            for run, folder in groups[name]:
                stat = (folder / "OUTCAR").stat()
                runs.append(_load(str(folder / "OUTCAR"), run, (stat.st_mtime_ns, stat.st_size)))
            result = hubbard.from_runs(runs)
    except ValueError as error:
        st.error(str(error))
        return
    show_findings(result.findings)
    show_values([
        ("U (effective, for Dudarev)", result.u if result.u > 0 else None, "eV", 2),
        ("Uncertainty of the fit", result.error, "eV", 2),
        ("Response χ₀, fixed charge density", result.slopes["fixed"], "1/eV", 4),
        ("Response χ, free charge density", result.slopes["relaxed"], "1/eV", 4),
    ])
    lines = []
    for color, (kind, label) in enumerate((("fixed", "Fixed charge density"),
                                           ("relaxed", "Free charge density"))):
        x = result.alphas[kind]
        ends = [min(x), max(x)]
        lines += [Line(label, x, result.electrons[kind], color, marks="markers"),
                  Line(f"{label}: fit", ends,
                       [result.slopes[kind] * a + result.offsets[kind] for a in ends], color, "dash")]
    show(Plot("Potential α (eV)", "Electrons in the shell", lines), "hubbard_response")
    show_method(
        "$$U = \\frac{1}{|\\chi|} - \\frac{1}{|\\chi_0|}, \\qquad \\chi = \\frac{dn}{d\\alpha}$$\n\n"
        "$n$ is the number of electrons in the shell of the atom that has the potential $\\alpha$. "
        "$\\chi_0$ comes from runs with fixed charge density and $\\chi$ from runs with free charge "
        "density, each by a straight line through all points. Only the response of the atom itself is "
        "used, as in the VASP wiki. Method: Cococcioni and de Gironcoli, Phys. Rev. B 71, 035105 (2005)."
    )
    finish("hubbard_agent", "hubbard_vasp", {
        "program": "VASP", "calculation": name, "U_effective_eV": result.u,
        "uncertainty_of_fit_eV": result.error, "response_chi0_per_eV": result.slopes["fixed"],
        "response_chi_per_eV": result.slopes["relaxed"], "alpha_eV": result.alphas,
        "electrons_in_shell": result.electrons, "findings": [asdict(f) for f in result.findings],
    }, "Can I use this U, and what should I check next?")


def _read_hp(folder: Path) -> list[hubbard.Site]:
    paths = sorted(folder.glob("*.Hubbard_parameters.dat"))
    if len(paths) != 1:
        raise ValueError("One *.Hubbard_parameters.dat file of hp.x is needed.")
    scf = folder / "scf.in"
    return hubbard.read_hp(
        paths[0].read_text(encoding="utf-8", errors="replace"),
        scf.read_text(encoding="utf-8", errors="replace") if scf.is_file() else "")


def _qe_results() -> None:
    picked = pick_calculation("hubbard_hp", ("*.Hubbard_parameters.dat", "scf.in"), _read_hp, "Read U",
                              find=("*.Hubbard_parameters.dat",))
    if picked is None:
        return
    name, files, sites = picked
    st.header(name)
    findings = hubbard.assess_hp(sites)
    show_findings(findings)
    st.dataframe([
        {"Atom": site.number, "Label": site.label, "Shell": site.shell or "Not in the file",
         "U (eV)": f"{site.u:.4f}",
         "U before (eV)": "Not available" if site.start is None else f"{site.start:g}"}
        for site in sites], hide_index=True)
    show_method("hp.x calculates the same response as a supercell, with density-functional perturbation "
                "theory and a grid of q-points: $U = (\\chi_0^{-1} - \\chi^{-1})_{II}$. Method: Timrov, "
                "Marzari and Cococcioni, Phys. Rev. B 98, 085127 (2018) and 103, 045141 (2021).")
    finish("hubbard_agent", "hubbard_qe", {
        "program": "Quantum ESPRESSO hp.x", "calculation": name, "files_sha256": files,
        "sites_U_in_eV": [asdict(site) for site in sites], "findings": [asdict(f) for f in findings],
    }, "Can I use this U, and what should I check next?")


# Dudarev -----------------------------------------------------------------------------------


def _use() -> None:
    st.write("In the form of Dudarev only U − J counts. A U from linear response is already this "
             "effective value: leave J at 0. Enter J only if your U is a full Coulomb U, for example from "
             "cRPA.")
    text = st.text_input("Elements in the order of POSCAR", placeholder="Ni O", key="dudarev_elements")
    elements = text.replace(",", " ").split()
    if not elements:
        return
    try:
        values = _dudarev_values(elements)
        incar, card = hubbard.input_blocks(elements, values)
    except ValueError as error:
        st.info(str(error))
        return
    left, right = st.columns(2)
    left.subheader("VASP: INCAR")
    left.code(incar, language=None)
    right.subheader("Quantum ESPRESSO 7.1+")
    right.code(card, language=None)
    st.warning("Do not use one U in both programs without a test. Their projections differ, so each needs "
               "its own value. In pw.x, write the labels of ATOMIC_SPECIES, such as Ni1 and Ni2.")
    st.caption("For complete job files with this U, open VASP Workspace or Quantum ESPRESSO Workspace, tab "
               "Complete setup.")
    known = [f"{e} {hubbard.MATERIALS_PROJECT[e]:g} eV" for e in elements if e in hubbard.MATERIALS_PROJECT]
    if known:
        st.caption(f"For comparison, the Materials Project uses {', '.join(known)}, only in oxides and "
                   "fluorides. These values were fitted to reaction energies, not calculated.")
    _energy({e: u for e, u in values.items() if u})


def _dudarev_values(elements: list[str]) -> dict[str, float]:
    if len(set(elements)) < len(elements):
        raise ValueError("Write each element once.")
    values = {}
    for element in elements:
        try:
            label = shell(element)[1]
        except ValueError as error:
            if "No usual U shell" not in str(error):
                raise ValueError(f"{element} is not an element.") from None
            continue
        left, middle, right = st.columns(3)
        u = left.number_input(f"{element} {label}: U (eV)", 0.0, 20.0, 0.0, 0.1, key=f"dudarev_u_{element}")
        j = middle.number_input(f"{element} {label}: J (eV)", 0.0, 5.0, 0.0, 0.1,
                                key=f"dudarev_j_{element}")
        values[element] = hubbard.effective(u, j)
        right.metric(f"{element}: U − J", f"{values[element]:.2f} eV")
    return values


def _energy(values: dict[str, float]) -> None:
    st.subheader("Energy and shift of the orbitals")
    element = st.selectbox("Element", list(values), key="dudarev_element")
    text = st.text_input(
        "Occupations of the orbitals (0 to 1)", placeholder="1 1 1 1 1 1 1 1 0.2 0.2",
        key="dudarev_occupations",
        help="Eigenvalues of the occupation matrix of one atom, for both spins: 10 numbers for d. VASP "
             "prints them with LDAUPRINT = 1, pw.x in pw.out.")
    if text.strip():
        try:
            occupations = job_setup.expand(text)
            energy, shifts = hubbard.dudarev(values[element], occupations)
        except ValueError as error:
            st.error(str(error))
            return
        show_values([("Energy of the correction for this atom", energy, "eV", 4)])
        st.dataframe([{"Orbital": i, "Occupation": f"{n:.3f}", "Shift (eV)": f"{shift:+.3f}"}
                      for i, (n, shift) in enumerate(zip(occupations, shifts, strict=True), 1)],
                     hide_index=True)
    show_method(
        "$$E_U = \\frac{U-J}{2} \\sum_i (n_i - n_i^2), \\qquad V_i = (U-J)\\left(\\tfrac12 - n_i\\right)$$"
        "\n\n$n_i$ are the eigenvalues of the occupation matrix for each orbital and spin. A full orbital "
        "goes down by $(U-J)/2$ and an empty one goes up by the same, which opens the gap. Whole "
        "occupations cost no energy. Method: Dudarev et al., Phys. Rev. B 57, 1505 (1998)."
    )
