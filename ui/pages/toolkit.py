"""One place to get a crystal and work with it, by voice, by a written command or by hand."""

import re
from dataclasses import asdict
from pathlib import Path

import numpy as np
import streamlit as st

from core.agent_manager import load_agent
from core.config import get_settings
from core.llm import LLMError, get_provider
from tools import (
    jarvis_table,
    commands, job_setup, literature_search, materials_database, materials_search, steps, units, xrd_match,
)
from tools import materials_toolkit as toolkit
from tools.structure_analyzer import (
    StructureError, layer, read_structure, summarize, to_cif, to_poscar, transform,
)
from tools.vasp_inputs import KINDS
from tools.web import ServiceError
from ui import plots, voice
from ui.components import ask_agent, choose_ai, escape, pick_structure

EXAMPLES = (
    "GaN, 2x2x1 supercell, remove one Ga, then XRD",
    "XRD of sodium chloride", "surface of copper 111", "oxygen vacancy in TiO2",
    "interface of GaN and AlN", "stiffest material with Si and O",
    "materials with Ga and N and band gap above 1", "compare band gaps of BN, AlN, GaN and InN",
    "XRD of JVASP-1002", "phase diagram of nickel and aluminum",
    "2x2x2 supercell of silicon", "papers about ScN monolayers", "convert 5 eV to kJ/mol",
)
_HISTORY = 10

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
    st.write("Say or write what you need. The app finds the crystal, opens the tool and tells you the result.")
    speaker = st.container()
    with st.form("toolkit_command"):
        command = st.text_input("What do you need?", placeholder="e.g. XRD of NaCl")
        submitted = st.form_submit_button("Go", type="primary")
    with st.expander("Examples and voice"):
        st.markdown("\n".join(f"- {example}" for example in EXAMPLES))
        st.caption("Commands are found by fixed words, not by an AI. Spell a formula that is not recognised, "
                   "for example \"S C 2 C\", or use the name of the compound. " + voice.PRIVACY)
    if not get_settings().demo:
        _planner()
    heard = st.session_state.pop("toolkit_heard", "")
    planned = st.session_state.pop("toolkit_planned", "")
    if heard:
        _run(heard, spoken=True)
    elif planned:
        _run(planned)
    elif submitted:
        _run(command)

    reply = st.container()
    # Tools stay on the page without a crystal, so that a command can choose one.
    st.session_state.setdefault("toolkit_tool", commands.DATABASE)
    tool = st.pills("Tool", commands.TOOLS, key="toolkit_tool")
    if tool in commands.FREE_TOOLS:
        answer = _show(lambda: _FREE[tool]())
    else:
        answer = _crystal(tool)
    _answer(speaker, reply, answer)
    _more()


def _planner() -> None:
    """Let an AI write commands. The app checks them, and the user starts each one."""
    with st.expander("Let the AI plan it", expanded="toolkit_plan" in st.session_state):
        st.write("Describe a goal in your own words. The AI only writes commands for this page; all results still "
                 "come from the databases and the tools.")
        choose_ai("toolkit_planner")
        with st.form("toolkit_planner"):
            goal = st.text_area("Goal", max_chars=1000, placeholder=(
                "e.g. I want to see how a gallium vacancy changes the diffraction pattern of gallium nitride"))
            asked = st.form_submit_button("Plan")
        if asked and goal.strip():
            st.session_state.pop("toolkit_plan", None)
            try:
                provider = get_provider(get_settings())
                with st.spinner("Planning..."):
                    planner = load_agent("toolkit_planner")
                    plan = planner.plan(provider, goal.strip())
                    st.session_state["toolkit_plan"] = (*plan, planner.left_out(plan[0], goal))
            except (LLMError, ValueError) as error:
                st.error(escape(str(error)))
        if "toolkit_plan" not in st.session_state:
            return
        planned, _, model, missing = st.session_state["toolkit_plan"]
        if not planned:
            # Its note is not shown: a small AI writes answers from memory there.
            st.info("The AI found no command of this page for your goal. Name the materials or the property, or "
                    "write a command yourself.")
        if missing:
            st.warning(f"The plan leaves out a part of your goal: {', '.join(missing)}.")
        for number, command in enumerate(planned):
            left, right = st.columns([5, 1], vertical_alignment="center")
            left.markdown(f"**{number + 1}. {escape(command.text)}**")
            if command.problem:
                left.caption(f"The app cannot run this: {escape(command.problem)}")
                continue
            if command.corrected:
                left.caption(f"Corrected by the app to fit your goal: {escape(command.corrected)}.")
            if command.added:
                left.caption(f"Chosen by the AI, not by you: {escape(', '.join(command.added))}. Please check.")
            right.button("Run", key=f"toolkit_plan_{number}", on_click=_run_planned, args=(command.text,))
        st.caption(f"Planned by {escape(model)}. Check that the commands fit your goal: a small AI can miss a "
                   "part of it.")


def _run_planned(text: str) -> None:
    st.session_state["toolkit_planned"] = text


def _crystal(tool: str | None) -> str:
    source = st.radio("Crystal from", ["Databases", "Upload"], horizontal=True, key="toolkit_source")
    picked = _from_database() if source == "Databases" else pick_structure("toolkit_file")
    if picked is None:
        st.info("Search for a formula above, or upload a structure file.")
        result = st.session_state.get("toolkit_result")
        if source == "Databases" and result and not _entries(result[1]):
            return (f"No structure of {result[0]} was found in the databases that answered. If you have your own file, "
                    "choose Upload below. The tool then uses it.")
        return ""
    if not tool:
        return ""
    name, structure = picked
    facts = _show(lambda: _TOOLS[tool](structure))
    if not facts:
        return ""
    answer = facts.pop("answer", "")
    if answer:  # the crystal is always named, so that a wrong one is noticed
        formula = structure.composition.reduced_formula
        answer = f"{name if source == 'Databases' else f'{formula}, {name}'}: {answer}"
    if facts:
        ask_agent("structure_agent", {"crystal": name, "tool": tool,
                                      "summary": asdict(summarize(structure)), **facts},
                  "What should I notice in this result?")
    return answer


def _show(action):
    """Run a tool and explain its problems."""
    try:
        return action()
    except (StructureError, ServiceError, ValueError) as error:
        st.error(escape(str(error)))
        return None


def _answer(speaker, reply, answer: str | None) -> None:
    """Show the answer to the last command, and read it aloud if the user wants that."""
    new = st.session_state.pop("toolkit_new", None)
    problem = st.session_state.get("toolkit_problem", "")
    say = problem or answer or ""
    history = st.session_state.setdefault("toolkit_history", [])
    if new:
        say = say or "There is no result. Please look at the messages on the page."
        history.insert(0, (new, say))
        del history[_HISTORY:]
        st.session_state["toolkit_turn"] = st.session_state.get("toolkit_turn", 0) + 1
    with reply:
        if history:
            st.chat_message("user").write(escape(history[0][0]))
        if say:
            st.chat_message("assistant").write(escape(say))
        if len(history) > 1:
            with st.expander("Earlier commands"):
                for command, result in history[1:]:
                    st.markdown(f"**{escape(command)}**  \n{escape(result)}")
    with speaker, st.container(horizontal=True, vertical_alignment="center"):
        aloud = st.toggle("Read answers aloud", key="toolkit_aloud")
        voice.bar("toolkit_voice", say, st.session_state.get("toolkit_turn", 0), aloud, _on_heard)


def _on_heard() -> None:
    st.session_state["toolkit_heard"] = voice.heard("toolkit_voice")


def _run(text: str, spoken: bool = False) -> None:
    """Read the command, search its crystals and fill in the settings of the tool."""
    st.session_state["toolkit_new"] = text or "(empty)"
    st.session_state["toolkit_problem"] = ""
    try:
        command = commands.read(text, spoken)
        named = None  # the crystal of a JARVIS ID
        if command.entry:
            with st.spinner(f"Searching {command.entry} in JARVIS-DFT..."):
                named = materials_database.by_id(command.entry)
            command = commands.read(text, spoken, named[0])
        crystals = command.formulas if command.tool in commands.CRYSTAL_TOOLS else ()
        own = bool(crystals) and not named and _is_uploaded(crystals[0])
        if crystals:
            with st.spinner(f"Searching {' and '.join(crystals)}..."):
                for formula, key in zip(crystals, ("toolkit_result", "toolkit_second"), strict=False):
                    if own and key == "toolkit_result":
                        continue  # the file of the user has this formula
                    if named and formula == named[0]:
                        found, named = named[1], None
                    else:
                        found = materials_database.search(formula)
                    st.session_state[key] = (formula, found)
                    st.session_state.pop(f"{key}_entry", None)
    except (ValueError, ServiceError) as error:
        st.session_state["toolkit_problem"] = str(error)
        return
    state = st.session_state
    state["toolkit_tool"] = command.tool
    if crystals and not own:
        state["toolkit_source"] = "Databases"
    # Without a plane in the command, the usual one is set, not the one of the command before.
    places = {commands.SURFACE: [("toolkit", (1, 1, 1))],
              commands.INTERFACE: [("toolkit_film", (0, 0, 1)), ("toolkit_substrate", (0, 0, 1))]}
    for number, (name, usual) in enumerate(places.get(command.tool, [])):
        plane = command.planes[number] if number < len(command.planes) else usual
        for axis, value in zip("hkl", plane, strict=True):
            state[f"{name}_{axis}"] = value
    if command.tool == commands.DEFECT:
        state["toolkit_element"], state["toolkit_replacement"] = command.element, command.replacement or ""
        state["toolkit_guessed"] = None
    if command.tool == commands.STEPS:
        state["steps_text"] = steps.text(command.steps)
        for key in [key for key in state if re.fullmatch(r"steps_\d+_cell", str(key))]:
            del state[key]
    if command.tool == commands.VIEW:
        state["toolkit_repeats"] = command.repeats
    if command.tool == commands.FIND:
        state["find_elements"] = " ".join(command.elements)
        state["find_without"] = " ".join(command.excluded)
        state["find_quantity"] = command.quantity
        state["find_low"], state["find_high"] = command.low, command.high
        state["find_order"] = "Highest first" if command.highest_first else "Lowest first"
        state["find_go"] = True
    if command.tool == commands.COMPARE:
        state["compare_names"], state["compare_quantity"] = " ".join(command.formulas), command.quantity
        state["compare_go"] = True
    if command.tool == commands.HULL:
        state["hull_elements"], state["hull_go"] = " ".join(command.elements), True
    if command.tool == commands.PAPERS:
        state["papers_topic"], state["papers_go"] = command.text, True
    if command.tool == commands.UNITS:
        state["units_value"] = command.value
        state["units_from"], state["units_to"] = command.units


def _is_uploaded(formula: str) -> bool:
    """Whether the user works with an uploaded crystal of this formula. A command must not replace it."""
    upload = st.session_state.get("toolkit_file")
    if st.session_state.get("toolkit_source") != "Upload" or upload is None:
        return False
    try:
        structure = read_structure(upload.name, upload.getvalue().decode("utf-8", errors="replace"))
        return materials_database.reduced_formula(structure.composition.reduced_formula) == (
            materials_database.reduced_formula(formula))
    except (StructureError, ValueError):
        return False


def _entries(result) -> list:
    # Within one source, the most stable entry comes first. Energies of sources are not compared.
    entries = sorted(
        (entry for entry in result.materials if entry.cell),
        key=lambda e: e.hull_distance if e.hull_distance is not None else float("inf"),
    )
    entries.sort(key=lambda e: list(materials_database._SOURCES).index(e.source))
    return list({(e.source, e.entry): e for e in reversed(entries)}.values())[::-1]


def _from_database(key: str = "toolkit_result", label: str = "Entry"):
    if key not in st.session_state:
        return None
    formula, result = st.session_state[key]
    for problem in result.problems:
        st.warning(problem)
    entries = _entries(result)
    if not entries:
        st.info(f"No structure of {formula} was found in the databases that answered.")
        return None
    entry = st.selectbox(label, entries, format_func=_label, key=f"{key}_entry")
    st.caption(
        f"[Open the entry]({entry.url}). Calculated structure at 0 K, so lattice constants differ "
        "a little from experiment. Choose the phase you study; the first entry is not always it."
    )
    try:
        structure = toolkit.build(entry)
        return f"{structure.composition.reduced_formula}, {entry.source} {entry.entry}", structure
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
                          "hull_distance", "band_gap", "mbj_gap"],
            column_config={
                "source": "Source", "entry": "Entry", "kind": "Type", "method": "Method",
                "space_group": "Space group",
                "formation_energy": number("Formation energy (eV/atom)", format="%.3f"),
                "hull_distance": number("Hull distance (eV/atom)", format="%.3f"),
                "band_gap": number("Band gap (eV)", format="%.3f"),
                "mbj_gap": number("Band gap, MBJ (eV)", format="%.3f"),
            },
        )
        st.caption("Compare energies only within one source and method. These functionals usually "
                   "underestimate band gaps; MBJ (Tran-Blaha modified Becke-Johnson) is usually closer to "
                   "experiment, but JARVIS-DFT does not have it for every entry. Materials Project and OQMD: CC BY 4.0 (entries from "
                   "GNoME: non-commercial use only); JARVIS-DFT: NIST. Cite the source of a value.")
    _downloads("crystal", {s.formula: structure})
    answer = (f"{s.formula} is {s.crystal_system}, space group {s.space_group}, with {s.atoms} atoms in the cell. "
              f"The lattice constants are {s.a:.3f}, {s.b:.3f} and {s.c:.3f} angstrom.")
    entry = st.session_state.get("toolkit_result_entry")
    if st.session_state["toolkit_source"] == "Databases" and entry and entry.band_gap is not None:
        answer += (f" The calculated band gap is {entry.band_gap:.2f} electron volts with {entry.method}, which is "
                   "usually too small.")
        if entry.mbj_gap is not None:
            answer += f" With MBJ, which is usually closer to experiment, it is {entry.mbj_gap:.2f} electron volts."
    return {"answer": answer}


def _view(structure) -> dict | None:
    wanted = st.session_state.pop("toolkit_repeats", None)
    if wanted:
        for axis, value in zip("abc", wanted, strict=True):
            st.session_state[f"view_{axis}"] = value
    cell = st.segmented_control("Cell", ["original", "primitive", "conventional"], default="original",
                                key="view_cell") or "original"
    columns = st.columns(3)
    for axis in "abc":
        st.session_state.setdefault(f"view_{axis}", 1)
    repeats = tuple(int(column.number_input(f"Repeat along {axis}", 1, 10, key=f"view_{axis}"))
                    for column, axis in zip(columns, "abc", strict=True))
    built = transform(transform(structure, cell), "supercell", repeats)
    formula = structure.composition.reduced_formula
    _downloads("view", {f"{formula}_{'x'.join(map(str, repeats))}": built}, drawn=True)
    a, b, c = built.lattice.abc
    return {"answer": f"This cell of {formula} has {len(built)} atoms. It measures {a:.2f} by {b:.2f} by "
                      f"{c:.2f} angstrom."}


def _xrd(structure, key: str = "xrd") -> dict | None:
    left, right = st.columns(2)
    radiation = left.selectbox("Radiation", toolkit.RADIATION, key=f"{key}_radiation")
    width = right.number_input("Peak width for the plot (°)", 0.02, 2.0, 0.2, 0.02, key=f"{key}_width")
    first, last = st.slider("Range of 2θ (°)", 5, 150, (10, 90), key=f"{key}_range")
    if first == last:
        st.info("Choose a range.")
        return None
    peaks = toolkit.xrd(structure, toolkit.RADIATION[radiation], first, last)
    if not peaks:
        st.info("There is no peak in this range.")
        return None
    x, y = toolkit.broaden(peaks, width, first, last)
    plots.show(plots.Plot("2θ (°)", "Intensity (%)", [plots.Line(radiation, x, y)],
                          x_range=(first, last)), key)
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
    strongest = max(peaks, key=lambda p: p.intensity)
    return {"answer": f"The pattern has {len(peaks)} peaks between {first} and {last} degrees. The strongest is "
                      f"{' '.join(map(str, strongest.hkl))} at {strongest.angle:.2f} degrees for {radiation}.",
            "radiation": radiation, "strongest_peaks": sorted(
        rows, key=lambda row: -row["intensity"])[:15], "units": "degrees, angstrom, percent"}


def _rdf(structure, key: str = "rdf") -> dict | None:
    left, right = st.columns(2)
    cutoff = left.slider("Largest distance (Å)", 3.0, 12.0, 8.0, 0.5, key=f"{key}_cutoff")
    step = right.select_slider("Shell thickness (Å)", [0.02, 0.05, 0.1, 0.2], value=0.1, key=f"{key}_shell")
    r, g, inside = toolkit.rdf(structure, cutoff, step)
    plots.show(plots.Plot("Distance (Å)", "g(r)", [plots.Line("g(r)", r, g)]), key)
    rows = [{"Distance (Å)": round(float(d), 3), "Atoms closer than the shell end": float(n)}
            for d, value, n in zip(r, g, inside, strict=True) if value > 0]
    st.dataframe(rows, hide_index=True)
    st.caption("Mean over all atoms, at rest. In a perfect crystal the peaks are sharp, so their "
               "height depends on the shell thickness. The number of atoms does not.")
    answer = (f"The nearest atoms are about {rows[0]['Distance (Å)']:.2f} angstrom apart. On average, an atom has "
              f"{rows[0]['Atoms closer than the shell end']:g} neighbours in this first shell." if rows
              else f"There are no atoms within {cutoff:g} angstrom.")
    return {"answer": answer, "shells": rows[:15], "units": "distance angstrom, centre of each shell"}


def _defect(structure) -> dict | None:
    elements = [element.symbol for element in structure.composition.elements]
    left, right = st.columns(2)
    if st.session_state.get("toolkit_element") not in elements:
        guess = toolkit.likely_site(elements, st.session_state.get("toolkit_replacement", ""))
        st.session_state["toolkit_element"] = st.session_state["toolkit_guessed"] = guess
    element = left.selectbox("Atom to change", elements, key="toolkit_element")
    replacement = right.text_input(
        "Replace with (leave empty for a vacancy)", max_chars=2, placeholder="e.g. N",
        key="toolkit_replacement",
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
    kinds = "is one kind of site" if len(cells) == 1 else f"are {len(cells)} kinds of sites"
    what = f"{element} replaced by {replacement}" if replacement else f"{element} vacancy"
    if len(elements) > 1 and st.session_state.get("toolkit_guessed") == element:
        what += f" (you did not name the atom to change, so I chose {element})"
    return {"answer": f"{what}: there {kinds}. The cell has {len(cells[0].structure)} atoms after the change. "
                      "It is not relaxed.",
            "defects": [{"name": cell.name, **cell.facts} for cell in cells], "repeats": repeats}


def _surface(structure) -> dict | None:
    plane = _plane("toolkit", (1, 1, 1))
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
    count = "one slab" if len(cells) == 1 else f"{len(cells)} slabs with different surfaces"
    return {"answer": f"I cut {count} of {structure.composition.reduced_formula} along the plane "
                      f"{' '.join(map(str, plane))}. The first has "
                      f"{cells[0].facts['Atoms']} atoms and is {cells[0].facts['Thickness (Å)']:.1f} angstrom thick. "
                      "It is not relaxed.",
            "plane": plane, "slabs": [cell.facts for cell in cells]}


def _plane(key: str, start: tuple[int, int, int], label: str = "") -> tuple[int, int, int]:
    columns = st.columns(3)
    for axis, value in zip("hkl", start, strict=True):  # a command can set these before the fields exist
        st.session_state.setdefault(f"{key}_{axis}", value)
    return tuple(int(column.number_input(f"{label}{axis}", -9, 9, key=f"{key}_{axis}"))
                 for column, axis in zip(columns, "hkl", strict=True))


def _interface(film) -> dict | None:
    st.caption("The crystal above is the film. It is strained to fit on the substrate.")
    with st.form("toolkit_substrate_search", border=False):
        formula = st.text_input("Formula of the substrate", placeholder="e.g. AlN")
        if st.form_submit_button("Search the substrate"):
            st.session_state["toolkit_second"] = (formula, materials_database.search(formula))
            st.session_state.pop("toolkit_second_entry", None)
    picked = _from_database("toolkit_second", "Substrate")
    if picked is None:
        return None
    film_plane = _plane("toolkit_film", (0, 0, 1), "Film ")
    substrate_plane = _plane("toolkit_substrate", (0, 0, 1), "Substrate ")
    first, second, third, fourth = st.columns(4)
    misfit = first.number_input("Largest misfit (%)", 0.5, 10.0, 5.0, 0.5)
    area = second.number_input("Largest area (Å²)", 20, 400, 200, 20)
    thickness = third.number_input("Thickness of each (Å)", 3.0, 30.0, 8.0, 1.0)
    gap = fourth.number_input("Distance between them (Å)", 1.0, 5.0, 2.5, 0.1)
    with st.spinner("Searching a common cell..."):
        cells = toolkit.interfaces(film, picked[1], film_plane, substrate_plane, misfit, gap, thickness,
                                   max_area=float(area))
    number = st.column_config.NumberColumn
    st.dataframe([cell.facts for cell in cells], hide_index=True, column_config={
        name: number(name, format="%.2f")
        for name in ("Area (Å²)", "Smallest film strain (%)", "Largest film strain (%)")})
    st.caption("Smallest common cell, by the method of Zur and McGill. The distance and the sideways position are "
               "only a start: test several and relax the atoms. Slabs cut from polar crystals need extra care.")
    _downloads("interface", {cell.name: cell.structure for cell in cells})
    facts = cells[0].facts
    strain = max(abs(facts["Smallest film strain (%)"]), abs(facts["Largest film strain (%)"]))
    return {"answer": f"This film, plane {' '.join(map(str, film_plane))}, is on {picked[0]}, plane "
                      f"{' '.join(map(str, substrate_plane))}. The smallest common cell has "
                      f"{facts['Atoms']} atoms, and the film is strained by {strain:.1f} percent. Ways to combine the surfaces: {len(cells)}. "
                      "Nothing is relaxed.",
            "substrate": picked[0], "film_plane": film_plane, "substrate_plane": substrate_plane,
            "interfaces": [cell.facts for cell in cells]}


def _match(structure) -> dict | None:
    upload = st.file_uploader("Measured pattern: two columns, 2θ and intensity", type=["xy", "txt", "csv", "dat"],
                              key="match_file")
    left, right = st.columns(2)
    radiation = left.selectbox("Radiation", toolkit.RADIATION, key="match_radiation")
    width = right.number_input("Peak width (°)", 0.05, 2.0, 0.3, 0.05, key="match_width")
    if upload is None:
        st.info("Upload your measured pattern. All entries of the formula are compared with it.")
        return {"answer": "Please upload your measured pattern. I will compare it with all entries of the formula."}
    x, y = xrd_match.remove_background(
        *xrd_match.read_pattern(upload.getvalue().decode("utf-8", errors="replace")))
    candidates = {structure.composition.reduced_formula: structure}
    if st.session_state["toolkit_source"] == "Databases":
        candidates = {}
        for entry in _entries(st.session_state["toolkit_result"][1]):
            try:
                candidates[f"{entry.source} {entry.entry}, {entry.space_group or 'unknown space group'}"] = (
                    toolkit.build(entry))
            except StructureError:
                continue
    with st.spinner("Comparing..."):
        found, left_out = xrd_match.match(x, y, candidates, toolkit.RADIATION[radiation], width)
    if not found:
        st.info("No crystal could be compared with this pattern.")
        return {"answer": "No crystal could be compared with this pattern."}
    best = found[0]
    plots.show(plots.Plot("2θ (°)", "Intensity (%)", [
        plots.Line("Measured, without background", x, y), plots.Line(best.name, best.x, best.y, color=1)]), "match")
    number = st.column_config.NumberColumn
    rows = [{"Crystal": m.name, "Similarity": m.similarity, "Change of lattice constants (%)": 100 * (m.scale - 1)}
            for m in found]
    st.dataframe(rows, hide_index=True, column_config={
        "Similarity": number(format="%.3f"), "Change of lattice constants (%)": number(format="%+.2f")})
    for name, reason in left_out.items():
        st.caption(f"Not compared: {name}. {reason}")
    st.caption("Similarity is 1 for equal patterns. It compares whole patterns, with the same change of all lattice "
               "constants (up to 3 %). It is a first look, not a Rietveld refinement: preferred orientation, "
               "mixtures and other formulas can mislead it. Entries with nearly equal values cannot be told apart.")
    return {"answer": f"The best match is {best.name}, with a similarity of {best.similarity:.2f} out of 1. "
                      "This is a first look, not a proof.", "radiation": radiation, "matches": rows[:15]}


def _find() -> str | None:
    with st.form("find_form"):
        left, right = st.columns(2)
        elements = left.text_input("Elements", key="find_elements", placeholder="e.g. Ga N", help=(
            "Without elements, all of OQMD is searched. This works for band gap, formation energy and hull "
            "distance, and needs a limit."))
        quantity = right.selectbox("Property", commands.PROPERTIES, key="find_quantity",
                                   index=None if "find_quantity" in st.session_state else
                                   commands.PROPERTIES.index(commands.BAND_GAP))
        low = left.number_input("At least", value=None, key="find_low")
        high = right.number_input("At most", value=None, key="find_high")
        order = left.radio("Order", ["Highest first", "Lowest first"], horizontal=True, key="find_order")
        only = right.checkbox("Only these elements", key="find_only")
        without = left.text_input("Leave out", key="find_without", placeholder="e.g. O F", help=(
            "Compounds with one of these elements are not shown."))
        go = st.form_submit_button("Find")
    settings = get_settings()
    table = jarvis_table.path(settings.database_path.parent)
    if not table.is_file() and not settings.demo:
        _offer_table(table)
    if go or st.session_state.pop("find_go", False):
        with st.spinner("Searching..."):
            result = materials_search.find(tuple(re.findall(r"[A-Za-z]+", elements)), quantity, low, high,
                                           order == "Highest first", only,
                                           tuple(re.findall(r"[A-Za-z]+", without)), table)
        st.session_state["find_result"] = (quantity, order, result)
    if "find_result" not in st.session_state:
        return None
    quantity, order, result = st.session_state["find_result"]
    number = st.column_config.NumberColumn
    st.dataframe([vars(m) for m in result.materials], hide_index=True, column_config={
        "formula": "Formula", "entry": "Entry", "kind": "Type", "space_group": "Space group",
        "url": st.column_config.LinkColumn("Page", display_text="Open"), "value": number(quantity, format="%.3f"),
        "hull_distance": number("Hull distance (eV/atom)", format="%.3f")})
    if result.source == "OQMD":
        return _found_in_oqmd(quantity, order, result)
    st.caption(f"JARVIS-DFT (NIST), {'MBJ' if quantity == commands.MBJ_GAP else 'OptB88vdW'}. {result.read} entries were read; {result.without_value} of them have no "
               "value for this property and are not shown. Entries far above the hull may not exist. Band gaps "
               "of OptB88vdW are usually too small; those of MBJ are usually closer to experiment.")
    if not result.complete:
        st.warning("Only compounds with exactly these elements were searched, because the online service of JARVIS-DFT "
                   "cannot list the others. For Si, for example, SiC is missing. So the best one may be missing too."
                   + (" The JARVIS file cannot help here: its hull distances are wrong. A phase diagram shows all compounds."
                      if quantity == commands.ABOVE_HULL else "" if settings.demo or table.is_file() else
                      " The JARVIS file, offered above, makes the search complete."))
    elif result.total is None:
        st.caption("All 3D entries of the JARVIS file of 24 September 2025 were searched. Single layers are not in it. "
                   f"Hull distances come from the online service, for the first {materials_search.CHECKED} results only: those "
                   "in the file are wrong. An empty one is unknown.")
    if result.total and result.total > materials_search.PAGES * 20:
        st.warning(f"The database has {result.total} entries with these elements, and only the first "
                   f"{materials_search.PAGES * 20} were read. The best one may be missing. Add an element or choose "
                   "\"Only these elements\".")
    if not result.materials:
        return f"None of the {result.read} entries that I read fits."
    best = result.materials[0]
    count = "1 entry" if len(result.materials) == 1 else f"{len(result.materials)} entries"
    return (f"I found {count}. The {order.split()[0].lower()} is {best.formula}, "
            f"{quantity[0].lower()}{quantity.split(' (')[0][1:]} {best.value:.3g} {quantity.split('(')[1].rstrip(')')}, "
            f"entry {best.entry}.")


def _offer_table(table: Path) -> None:
    st.info("For complete searches with elements, the app needs the official file of JARVIS-DFT. Without it, compounds "
            "with further elements are not found.")
    if st.button("Download the JARVIS file (48 MB)", key="find_download", help=(
            f"{jarvis_table.NAME} from figshare.com. It is downloaded once. A table of about 10 MB stays in your data folder.")):
        with st.spinner("Downloading the file and making the table. This can take a few minutes..."):
            jarvis_table.download(table)
        st.session_state["find_go"] = "find_result" in st.session_state
        st.rerun()


def _found_in_oqmd(quantity: str, order: str, result) -> str:
    near = quantity == commands.BAND_GAP
    st.caption("OQMD (PBE / PBE+U), CC BY 4.0, because no elements were named. "
               + (f"Only entries up to {materials_search.NEAR_HULL} eV/atom above the hull are searched, because others "
                  "may not exist. " if near else "") + "Band gaps of PBE are usually too small.")
    if not result.materials:
        return "OQMD has no entry that fits."
    best, extreme = result.materials[0], order.split()[0].lower()
    value = f"{best.formula}, {best.value:.3g} {quantity.split('(')[1].rstrip(')')}, entry {best.entry}"
    # Sorted by OQMD itself, the first entries are the extreme ones. It cannot sort by band gap.
    if near and result.total and result.total > result.read:
        st.warning(f"{result.total} entries fit, and only {result.read} of them were read. The {extreme} one may be "
                   "missing. Use a narrower range or name an element.")
        return (f"{result.total} entries of OQMD fit, but I read only {result.read}. Among these, the {extreme} is "
                f"{value}. Use a narrower range to see all.")
    if result.total and result.total > result.read:
        st.caption(f"{result.total} entries fit; the {result.read} with the {extreme} values were read.")
    return f"{result.total or len(result.materials)} entries of OQMD fit. The {extreme} is {value}."


def _compare() -> str | None:
    with st.form("compare_form"):
        left, right = st.columns(2)
        names = left.text_input("Formulas or JARVIS IDs", key="compare_names", placeholder="e.g. GaN AlN JVASP-30")
        quantity = right.selectbox("Property", commands.PROPERTIES, key="compare_quantity",
                                   index=None if "compare_quantity" in st.session_state else
                                   commands.PROPERTIES.index(commands.BAND_GAP))
        go = st.form_submit_button("Compare")
    if go or st.session_state.pop("compare_go", False):
        st.session_state.pop("compare_result", None)
        with st.spinner("Reading JARVIS-DFT..."):
            wanted = tuple(dict.fromkeys(re.findall(r"[^\s,;]+", names)))
            st.session_state["compare_result"] = (quantity, materials_search.compare(wanted, quantity))
    if "compare_result" not in st.session_state:
        return None
    quantity, results = st.session_state["compare_result"]
    number = st.column_config.NumberColumn
    st.dataframe([{"name": r.name, "entries": r.entries} | (vars(r.chosen) if r.chosen else {}) for r in results],
                 hide_index=True, column_order=["name", "formula", "value", "entry", "kind", "space_group",
                                                "hull_distance", "entries", "url"], column_config={
        "name": "Asked", "formula": "Formula", "value": number(quantity, format="%.3f"), "entry": "Entry",
        "kind": "Type", "space_group": "Space group", "entries": "Entries of this formula",
        "hull_distance": number("Hull distance (eV/atom)", format="%.3f"),
        "url": st.column_config.LinkColumn("Page", display_text="Open")})
    st.caption(f"JARVIS-DFT (NIST), {'MBJ' if quantity == commands.MBJ_GAP else 'OptB88vdW'}. For each formula, the bulk "
               "entry closest to the hull is shown. This can be another phase than the one you know, and other phases "
               "have other values. Enter a JARVIS ID to choose an "
               "entry yourself. An empty value is missing in the database. Band gaps of OptB88vdW are usually too small.")
    if cut := [r.name for r in results if not r.complete]:
        st.warning(f"{', '.join(cut)}: not all entries were read, so a more stable one may be missing.")
    unit = quantity.split("(")[1].rstrip(")")
    known = [r for r in results if r.chosen and r.chosen.value is not None]
    parts = [f"{r.name} {r.chosen.value:.3g}" + (f" ({r.chosen.space_group})" if r.chosen.space_group else "")
             for r in known]
    answer = f"{quantity.split(' (')[0]} in {unit}: {', '.join(parts)}." if parts else ""
    if empty := [r.name for r in results if r.chosen and r.chosen.value is None]:
        answer += f" No value for the chosen entry of {', '.join(empty)}."
    if absent := [r.name for r in results if not r.chosen]:
        answer += f" JARVIS-DFT has no entry for {', '.join(absent)}."
    return answer.strip()


def _hull() -> str | None:
    with st.form("hull_form"):
        elements = st.text_input("Two or three elements", key="hull_elements", placeholder="e.g. Ni Al, or Ti Al N")
        go = st.form_submit_button("Show")
    if go or st.session_state.pop("hull_go", False):
        chosen = tuple(re.findall(r"[A-Za-z]+", elements))
        if len(chosen) not in (2, 3):
            raise ValueError("Enter two or three elements, for example Ni Al or Ti Al N.")
        with st.spinner("Reading Materials Project..."):
            st.session_state["hull_result"] = (chosen, *materials_search.phases(*chosen))
    if "hull_result" not in st.session_state:
        return None
    chosen, method, found = st.session_state["hull_result"]
    together = f"{', '.join(chosen[:-1])} and {chosen[-1]}"
    if not found:
        st.info(f"Materials Project has no compound of only {together}.")
        return f"Materials Project has no compound of only {together}."
    stable = [p for p in found if p.hull_distance < 1e-6]
    others = [p for p in found if p.hull_distance >= 1e-6]
    if len(chosen) == 3:
        _triangle(chosen, stable, others, found)
    else:
        _binary(chosen[1], stable, others, found)
    number = st.column_config.NumberColumn
    st.dataframe([vars(p) | {f"Fraction of {e}": p.parts[e] for e in chosen} for p in found], hide_index=True,
                 column_order=["formula", "entry", "url", *(f"Fraction of {e}" for e in chosen[1:]),
                               "formation_energy", "hull_distance"], column_config={
        "formula": "Formula", "entry": "Entry", "url": st.column_config.LinkColumn("Page", display_text="Open"),
        **{f"Fraction of {e}": number(format="%.3f") for e in chosen},
        "formation_energy": number("Formation energy (eV/atom)", format="%.3f"),
        "hull_distance": number("Hull distance (eV/atom)", format="%.3f")})
    st.caption(f"Materials Project (CC BY 4.0), {method}, at 0 K and without pressure. Compounds on the hull are stable "
               "against all others in this database. A compound that nobody calculated is missing.")
    names = ", ".join(dict.fromkeys(p.formula for p in stable))
    if not stable:
        return f"None of the {len(found)} compounds of {together} is stable at zero kelvin."
    inside = [p.formula for p in stable if len(p.parts) == 3 and all(p.parts.values())]
    three = f" With all three elements: {', '.join(dict.fromkeys(inside)) or 'none'}." if len(chosen) == 3 else ""
    return f"{len(found)} compounds of {together} are known there. Stable at zero kelvin: {names}.{three}"


def _triangle(chosen, stable, others, found) -> None:
    """Draw the compounds of three elements. Lines join the phases that can exist together."""
    def places(group):
        points = np.array([materials_search.place(p.parts, chosen) for p in group])
        return points[:, 0], points[:, 1]

    ties = np.array(materials_search.tie_lines(found, chosen))
    lines = [plots.Line("Stable together", ties[:, 0], ties[:, 1])]
    if others:
        x, y = places(others)
        lines.append(plots.Line("Above the hull", x, y, color=1, marks="markers", symbol=2, labels=[
            f"{p.formula} ({p.entry})<br>{p.hull_distance:.3f} eV/atom above the hull" for p in others]))
    if stable:
        x, y = places(stable)
        lines.append(plots.Line("On the hull", x, y, marks="markers", labels=[
            f"{p.formula} ({p.entry})<br>{p.formation_energy:.3f} eV/atom" for p in stable]))
    plots.show(plots.Plot("x in the triangle", "y in the triangle", lines, corners=chosen,
                          notes=[(*materials_search.place(p.parts, chosen), p.formula) for p in
                                 {p.formula: p for p in stable}.values()]), "hull")
    st.caption("Each corner is a pure element. The nearer a point is to a corner, the more it contains of this "
               "element. In a triangle of three lines, the three phases at its corners exist together.")


def _binary(second, stable, others, found) -> None:
    corners = np.array(materials_search.hull_line(found))
    lines = [plots.Line("Hull", corners[:, 0], corners[:, 1])]
    for name, group, color, symbol in (("On the hull", stable, 0, 0), ("Above the hull", others, 1, 2)):
        if group:
            lines.append(plots.Line(name, np.array([p.fraction for p in group]),
                                    np.array([p.formation_energy for p in group]), color=color, marks="markers",
                                    labels=[f"{p.formula} ({p.entry})" for p in group], symbol=symbol))
    plots.show(plots.Plot(f"Fraction of {second}", "Formation energy (eV/atom)", lines, x_range=(-0.02, 1.02),
                          zero_y=True), "hull")


def _papers() -> str | None:
    with st.form("papers_form"):
        topic = st.text_input("Topic", key="papers_topic", placeholder="e.g. ScN monolayers")
        go = st.form_submit_button("Search papers")
    if (go or st.session_state.pop("papers_go", False)) and topic.strip():
        with st.spinner("Searching papers..."):
            st.session_state["papers_result"] = literature_search.search(topic.strip(), get_settings().openalex_api_key)
    if "papers_result" not in st.session_state:
        return None
    service, papers = st.session_state["papers_result"]
    if not papers:
        return f"{service} found no papers."
    st.dataframe(
        [{"Title": ("RETRACTED: " if p.retracted else "") + p.title, "Year": p.year, "Journal": p.venue,
          "Citations": p.citations, "Page": p.url} for p in papers],
        hide_index=True, column_config={"Page": st.column_config.LinkColumn(display_text="Open"),
                                        "Year": st.column_config.NumberColumn(format="%d")})
    st.caption(f"From {service}. Use Literature Search to save papers and to search more services.")
    first = papers[0]
    return (f"{service} returned {len(papers)} papers. The first is: {first.title}"
            + (f", from {first.year}." if first.year else "."))


def _units() -> str | None:
    names = [unit for sizes in units.tables().values() for unit in sizes]
    st.session_state.setdefault("units_value", 1.0)
    st.session_state.setdefault("units_from", "eV")
    st.session_state.setdefault("units_to", "kJ/mol")
    left, middle, right = st.columns(3)
    value = left.number_input("Value", format="%g", key="units_value")
    first = middle.selectbox("From", names, key="units_from")
    second = right.selectbox("To", names, key="units_to")
    result = units.convert(value, first, second)
    st.metric(f"{value:g} {first}", f"{result:.7g} {second}")
    st.caption("Energies are per particle. K, cm⁻¹ and THz mean the energies kT, hc/λ and hν. Constants: CODATA.")
    return f"{value:g} {first} is {result:.5g} {second}."


def _steps(structure) -> dict | None:
    """Give the result of each step to the next one."""
    st.session_state.setdefault("steps_text", "2x2x1 supercell, then XRD")
    text = st.text_input("Steps", key="steps_text", help="Possible steps: 2x2x1 supercell, remove O, replace O with N, "
                         "surface (1 1 0), XRD, distances, VASP inputs.")
    formula = structure.composition.reduced_formula
    todo = commands.read_steps(text, formula)
    said, facts, done, built = [], [], (), None
    for number, step in enumerate(todo, 1):
        with st.container(border=True):
            heading = st.empty()
            heading.markdown(f"**Step {number}: {escape(str(step))}**")
            key = f"steps_{number}"
            try:
                if step.builds:
                    result = steps.apply(structure, step, done)
                    step, cell = result.step, result.cells[0]
                    heading.markdown(f"**Step {number}: {escape(str(step))}**")
                    if len(result.cells) > 1:
                        cell = st.selectbox("Continue with", result.cells, key=f"{key}_cell", format_func=lambda c: (
                            c.name + ": " + ", ".join(f"{name} {value:g}" for name, value in c.facts.items()
                                                      if isinstance(value, int | float))))
                    structure, built = cell.structure, cell.structure
                    say = " ".join([steps.describe(result, cell) + ".", *result.notes])
                    if len(result.cells) > 1:
                        say += f" I continue with {cell.name}."
                    facts.append({"step": str(step), "result": say})
                else:
                    shown = _EXAMINE[step.action](structure, key)
                    say = shown.pop("answer") if shown else "there is no result."
                    if step.action == steps.XRD and any(s.action in (steps.REMOVE, steps.REPLACE) for s in done):
                        say += " The planes are counted in the large cell with the defect."
                    facts.append({"step": str(step), **(shown or {})})
            except (StructureError, ValueError) as error:
                st.error(escape(str(error)))
                said.append(f"Step {number}, {step}, did not work: {error} The next steps were not done.")
                break
            st.write(escape(say[0].upper() + say[1:]))
            said.append(f"Step {number}: {say}")
        done += (step,)
    if built is not None:
        st.markdown("**Crystal after these steps**")
        _downloads("steps", {_folder(f"{formula}_steps", {}): built})
        said.append("Nothing is relaxed.")
    return {"answer": " ".join(said), "steps": facts}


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
    return {"answer": "The VASP inputs are ready to download. Please review every value and add your own POTCAR."}


def _step_inputs(structure, key: str) -> dict:
    _package(f"{key}_inputs", {_folder(structure.composition.reduced_formula, {}): structure})
    return {"answer": "The VASP inputs are ready to download. Please review every value and add your own POTCAR."}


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


def _downloads(key: str, structures: dict, drawn: bool = False) -> None:
    name = st.selectbox("Structure", structures, key=f"{key}_name") if len(structures) > 1 else (
        next(iter(structures)))
    chosen = structures[name]
    if (gap := layer(chosen)[1]) is not None:
        st.caption(f"Vacuum along c: {gap:.1f} Å.")
    if len(chosen) > toolkit.MAX_ATOMS:
        st.caption(f"The 3D view is limited to {toolkit.MAX_ATOMS} atoms.")
    elif drawn or st.toggle("3D view", key=f"{key}_draw"):
        st.plotly_chart(plots.crystal(chosen), key=f"{key}_3d", width="stretch")
        st.caption("One cell. Drag to turn it. Bonds are drawn by a rule for distances, only inside the cell and "
                   "not between two metal atoms of a compound.")
    with st.container(horizontal=True):
        st.download_button("POSCAR", to_poscar(chosen), f"{name}.vasp", key=f"{key}_poscar")
        st.download_button("CIF", to_cif(chosen), f"{name}.cif", key=f"{key}_cif")
    if key not in ("crystal", "view") and st.toggle("VASP inputs for all of them", key=f"{key}_package"):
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
            "npj Comput. Mater. 6, 173 (2020)) and [AtomGPT.org](https://atomgpt.org) "
            "([AGAPI](https://github.com/atomgptlab/agapi)), and so do several steps in one command and an AI that "
            "only chooses among fixed tools. This page is separate work, contains none of "
            "their code and is not connected with them. Use their tools for predictions by machine learning "
            "(ALIGNN, SlakoNet, DiffractGPT), microscope images, STM images, LAMMPS and Wannier models."
        )


_TOOLS = {
    commands.DATABASE: _database, commands.VIEW: _view, commands.XRD: _xrd, commands.MATCH: _match,
    commands.RDF: _rdf, commands.DEFECT: _defect, commands.SURFACE: _surface,
    commands.INTERFACE: _interface, commands.INPUTS: _inputs, commands.STEPS: _steps,
}
_EXAMINE = {steps.XRD: _xrd, steps.RDF: _rdf, steps.INPUTS: _step_inputs}
_FREE = {commands.FIND: _find, commands.COMPARE: _compare,
         commands.HULL: _hull, commands.PAPERS: _papers, commands.UNITS: _units}
