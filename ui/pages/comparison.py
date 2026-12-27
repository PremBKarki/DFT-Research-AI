"""Compare materials, keeping the source of every result visible."""

from dataclasses import asdict
from datetime import date

import numpy as np
import streamlit as st

from core.config import get_settings
from database import library, results
from tools import calculation_summary, material_comparison, materials_database
from tools.material_comparison import (
    DATABASE,
    EXPERIMENT,
    FORMS,
    PROPERTIES,
    SC_MATERIALS,
    SOURCES,
    THEORY,
    USER,
)
from ui.components import (
    add_to_comparison,
    escape,
    finish,
    show_findings,
    show_method,
    storage_errors,
)
from ui.energy_inputs import ask_for_folders, folders
from ui.plots import Line, Plot, show


@storage_errors
def render() -> None:
    st.title("Material Comparison")
    st.write("Collect results from your calculations, databases and papers, and compare them. "
             "Every value keeps its source.")
    saved = results.load(get_settings().database_path)
    compare, calculations, database, papers, type_in, manage = st.tabs(
        ["Compare", "Add my calculations", "Add from databases", "Add from papers",
         "Type a result", "Saved results"]
    )
    with compare:
        _compare(saved)
    with calculations:
        _calculations()
    with database:
        _database()
    with papers:
        _papers()
    with type_in:
        _entry("typed")
    with manage:
        _manage(saved)


# Compare ---------------------------------------------------------------------------------


def _compare(saved) -> None:
    if not saved:
        st.info("No results saved yet. Add some with the other tabs.")
        return
    known = {r.material for r in saved}
    available = [m for m in SC_MATERIALS if m in known]
    available += sorted(known - set(available))
    materials = st.multiselect("Materials", available, default=available[:6], key="cmp_materials")
    left, right = st.columns(2)
    sources = left.multiselect("Sources", SOURCES, default=SOURCES, key="cmp_sources")
    forms = right.multiselect("Bulk or layer", FORMS, default=FORMS, key="cmp_forms")
    chosen = [r for r in saved
              if r.material in materials and r.source in sources and r.form in forms]
    if not chosen:
        st.info("No saved result fits this choice.")
        return
    findings = material_comparison.assess(chosen)
    show_findings(findings)
    rows = material_comparison.overview(chosen, materials)
    st.dataframe(rows, hide_index=True)
    st.caption("– means that no result is saved. It does not mean zero. Several values in one cell "
               "come from different references; see All details.")
    left, right = st.columns(2)
    left.download_button("Table (CSV)", material_comparison.to_csv(_details(chosen)),
                         "comparison.csv", key="cmp_csv", on_click="ignore")
    right.download_button("Table (LaTeX)", material_comparison.to_latex(chosen, materials),
                          "comparison.tex", key="cmp_tex", on_click="ignore")
    with st.expander("All details"):
        st.dataframe(_details(chosen), hide_index=True)
    _plot(chosen, materials)
    differences = _deviations(chosen, material_comparison.phases(saved))
    show_method(
        "Lattice parameters are given for the standard conventional cell (spglib, tolerance "
        "0.05 Å), so that primitive cells and supercells can be compared. For a layer, c is left "
        "out because it contains the vacuum.\n\n"
        "$$\\Delta = x - x_{ref},\\qquad \\Delta_\\% = 100\\,(x - x_{ref})/|x_{ref}|$$\n\n"
        "Values are never averaged. Published values keep the digits that were entered."
    )
    finish(
        "material_comparison_agent", "comparison_materials",
        {
            "materials": materials,
            "results": [
                {"material": r.material, "property": r.property,
                 "value": r.shown, "unit": PROPERTIES[r.property].unit, "source": r.source,
                 "method": r.method, "reference": r.reference, "form": r.form, "note": r.note}
                for r in material_comparison.ordered(chosen)
            ],
            "differences": differences,
            "findings": [asdict(f) for f in findings],
        },
        "What are the main differences between these materials, and which are reliable?",
    )


def _details(chosen) -> list[dict]:
    return [
        {
            "Material": r.material, "Property": r.property, "Value": r.shown,
            "Unit": PROPERTIES[r.property].unit, "Source": r.source, "Method": r.method,
            "Reference": r.reference, "Bulk or layer": r.form, "Note": r.note,
            "Saved": r.created_at,
        }
        for r in material_comparison.ordered(chosen)
    ]


def _plot(chosen, materials) -> None:
    numeric = [key for key in PROPERTIES
               if any(r.property == key and r.value is not None for r in chosen)]
    if not numeric:
        return
    st.subheader("Plot")
    key = st.selectbox("Property", numeric, key="cmp_property")
    lines = []
    for i, source in enumerate(SOURCES):  # a source always has the same colour and symbol
        group = [r for r in chosen
                 if r.property == key and r.source == source and r.value is not None]
        if group:
            lines.append(Line(
                source,
                np.array([materials.index(r.material) for r in group], dtype=float),
                np.array([r.value for r in group]), i, marks="markers", symbol=i,
                labels=[escape_html(" · ".join(filter(None, (r.material, r.form, r.method,
                                                             r.reference)))) for r in group],
            ))
    show(Plot("Material", material_comparison.label(key), lines, names=materials), "comparison")


def escape_html(text: str) -> str:
    """Plotly shows labels as HTML, so outside text must not contain tags."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _deviations(chosen, known) -> list[dict]:
    present = [s for s in (EXPERIMENT, THEORY, DATABASE, USER) if any(r.source == s for r in chosen)]
    if len(present) < 2:
        return []
    st.subheader("Difference from a reference")
    reference = st.selectbox("Reference", present, key="cmp_reference")
    rows = material_comparison.deviations(chosen, reference, known)
    if not rows:
        st.info(f"No other source has the same property, material, form and phase as "
                f"{reference}.")
        return []
    st.caption("Pairs with different space groups are left out. Not checked means that a space group "
               "is missing: compare the phases yourself.")
    st.dataframe(
        rows, hide_index=True,
        column_config={
            "material": "Material", "property": "Property", "source": "Source",
            "origin": "From", "phase": "Phase", "method": "Method", "value": "Value", "reference": "Reference",
            "reference_value": "Reference value",
            "difference": st.column_config.NumberColumn("Difference", format="%.4g"),
            "percent": st.column_config.NumberColumn("Difference (%)", format="%.1f"),
        },
    )
    return rows


# Add results -----------------------------------------------------------------------------


def _calculations() -> None:
    available = folders(calculation_summary.MARKERS)
    if not available:
        ask_for_folders("OUTCAR, vasprun.xml or band.yaml")
        return
    st.write("Reads everything that a folder contains: structure, moments, elastic constants, band "
             "gap, dielectric constant and phonons. Choose several folders to compare runs.")
    chosen = st.multiselect("Calculations", list(available), key="cmp_folders")
    if st.button("Read", type="primary", disabled=not chosen, key="cmp_read"):
        st.session_state.pop("cmp_summaries", None)
        found = []
        with st.spinner("Reading files..."):
            for name in chosen:
                try:
                    found.append(calculation_summary.collect(available[name], name))
                except ValueError as error:
                    st.error(escape(str(error)))
        st.session_state["cmp_summaries"] = found
    summaries = st.session_state.get("cmp_summaries")
    if not summaries:
        return
    for summary in summaries:
        show_findings(summary.findings)
    relative, findings = calculation_summary.relative_energies(summaries)
    show_findings(findings)
    st.dataframe(_side_by_side(summaries, relative), hide_index=True)
    st.caption("The energy difference appears only for runs of one material with equal settings. "
               "Formation and cohesive energies need reference runs: calculate them on their pages "
               "and add them there.")
    ready = []
    for i, summary in enumerate(summaries):
        with st.container(border=True):
            st.write(f"**{escape(summary.name)}**")
            left, middle, right = st.columns(3)
            # Keys contain the name, so that a new choice of folders starts afresh.
            key = f"cmp_{i}_{summary.name}"
            formula = left.text_input("Material", summary.formula or "", key=f"{key}_formula")
            form = middle.selectbox("Bulk or layer", FORMS, FORMS.index(summary.form),
                                    key=f"{key}_form")
            method = right.text_input("Method", summary.method, key=f"{key}_method")
            try:
                ready += [
                    material_comparison.make(
                        formula, prop, value, USER, method=method.strip(), form=form,
                        reference=summary.name, note=summary.notes.get(prop, ""))
                    for prop, value in summary.values.items()
                ]
            except ValueError as error:
                st.error(f"{summary.name}: {error}")
    add_to_comparison("cmp_calculations", ready)


def _side_by_side(summaries, relative) -> list[dict]:
    rows = {"Material": [s.formula or "–" for s in summaries],
            "Method": [s.method or "–" for s in summaries],
            "k-point grid": [
                " × ".join(map(str, s.total.grid)) if s.total and s.total.grid else "–"
                for s in summaries],
            "Total energy (eV/atom)": [
                f"{s.total.energy / s.total.atoms:.6f}" if s.total else "–" for s in summaries]}
    if relative:
        rows["Above the lowest run (meV/atom)"] = [f"{relative[s.name]:.2f}" for s in summaries]
    for key, kind in PROPERTIES.items():
        if any(key in s.values for s in summaries):
            rows[material_comparison.label(key)] = [
                "–" if key not in s.values
                else s.values[key] if kind.text else f"{s.values[key]:.{kind.digits}f}"
                for s in summaries
            ]
    return [{"Quantity": key, **{s.name: v for s, v in zip(summaries, values, strict=True)}}
            for key, values in rows.items()]


def _database() -> None:
    with st.form("cmp_search"):
        formula = st.text_input("Chemical formula", placeholder="e.g. Sc2C")
        submitted = st.form_submit_button("Search", type="primary")
    if submitted and formula.strip():
        st.session_state.pop("cmp_entries", None)
        try:
            with st.spinner("Searching three databases..."):
                found = materials_database.search(formula)
        except ValueError as error:
            st.error(str(error))
        else:
            st.session_state["cmp_entries"] = (formula.strip(), date.today().isoformat(), found)
    if "cmp_entries" not in st.session_state:
        return
    formula, day, found = st.session_state["cmp_entries"]
    for text in found.problems:
        st.warning(text)
    if not found.materials:
        st.info(f"No entries for {formula} were found in the databases that answered.")
        return
    st.write("Choose the entries with the phase you want. Different phases of one formula are "
             "different materials.")
    table = st.dataframe(
        [
            {
                "Source": m.source, "Entry": m.entry, "Type": m.kind, "Method": m.method,
                "Space group": m.space_group, "Formation energy (eV/atom)": m.formation_energy,
                "Above hull (eV/atom)": m.hull_distance, "Band gap (eV)": m.band_gap,
            }
            for m in found.materials
        ],
        hide_index=True, on_select="rerun", selection_mode="multi-row",
        key=f"cmp_table_{formula}_{day}",
    )
    picked = [found.materials[i] for i in table.selection.rows]
    if not picked:
        st.caption("Tick rows on the left to add them.")
        return
    ready = []
    for entry in picked:
        try:
            ready += material_comparison.from_database(entry, day)
        except ValueError as error:
            st.error(escape(str(error)))
    add_to_comparison("cmp_database", ready)


def _papers() -> None:
    saved = library.analyses(get_settings().database_path)
    if not saved:
        st.info("No papers analyzed yet. Use Research Paper Analyzer first, or type the result.")
        return
    number = st.selectbox(
        "Paper", saved, key="cmp_paper",
        format_func=lambda key: f"{saved[key]['data']['title']} "
                                f"({saved[key]['data']['year'] or 'year unknown'}), #{key}",
    )
    data = saved[number]["data"]
    checked = [r for r in data["results"] if r["checked"]]
    if skipped := len(data["results"]) - len(checked):
        st.caption(f"{skipped} results are not offered, because they could not be confirmed in the "
                   "PDF text. Check them by hand and type them in.")
    if not checked:
        st.info("This paper has no confirmed results.")
        return
    i = st.selectbox(
        "Result", range(len(checked)), key=f"cmp_paper_{number}",
        format_func=lambda i: f"{checked[i]['material']}: {checked[i]['property']} = "
                              f"{checked[i]['value']} {checked[i]['unit'] or ''}",
    )
    item = checked[i]
    st.write(f"Page {item['page']}: “{escape(item['quote'])}”")
    st.caption("An AI model read this result. Check the material, property and unit in the paper "
               "before you save it.")
    authors = data["authors"]
    who = authors[0] + (" et al." if len(authors) > 1 else "") if authors else "Unknown authors"
    _entry(
        f"paper_{number}_{i}", item["material"], item["value"], item["method"] or "",
        f"{who}, {data['title']} ({data['year'] or 'year unknown'}), PDF page {item['page']}",
        printed_unit=item["unit"] or "no unit",
    )


def _entry(key, material="", value="", method="", reference="", printed_unit=None) -> None:
    """Type one result, or check one that was found in a paper."""
    # Outside the form, because the units depend on it.
    prop = st.selectbox("Property", list(PROPERTIES), None, key=f"{key}_property",
                        placeholder="Choose a property")
    if prop is None:
        return
    kind = PROPERTIES[prop]
    if printed_unit is not None and not kind.text:
        st.write(f"Unit in the paper: **{escape(printed_unit)}**")
    with st.form(f"{key}_form"):
        left, right = st.columns(2)
        formula = left.text_input("Material", material, placeholder="e.g. Sc4N3",
                                  help="A formula, with terminations: Sc2CO2, Sc2C(OH)2")
        source = right.selectbox("Source", SOURCES, None, placeholder="Choose the source")
        text = left.text_input("Value", value, help="e.g. 3.21, 3.21(2) or 3.21 ± 0.02")
        unit = right.selectbox("Unit", [kind.unit, *(kind.units or {})],
                               format_func=lambda u: u or "none")
        form = left.selectbox("Bulk or layer", FORMS, 2)
        method_text = right.text_input("Method", method, placeholder="e.g. PBE + U, or XRD")
        reference_text = st.text_input("Reference", reference,
                                       placeholder="DOI, or paper and page", max_chars=500)
        note = st.text_input("Note", placeholder="e.g. phase, temperature, magnetic state",
                             max_chars=500)
        if st.form_submit_button("Save result", type="primary"):
            try:
                result = material_comparison.typed(
                    formula, prop, text, unit, source, method=method_text.strip(),
                    reference=reference_text.strip(), form=form, note=note.strip())
            except ValueError as error:
                st.error(str(error))
            else:
                _save([result])


# Saved results ---------------------------------------------------------------------------


def _save(new) -> None:
    results.save(get_settings().database_path, new)
    st.rerun()


def _manage(saved) -> None:
    path = get_settings().database_path
    for hidden, rows, button in (
        (True, saved, "Hide selected"), (False, results.load(path, hidden=True), "Show again")
    ):
        if not rows:
            continue
        if not hidden:
            st.subheader("Hidden results")
        table = st.dataframe(
            [{"Material": r.material, "Property": material_comparison.label(r.property),
              "Value": r.shown, "Source": r.source, "Method": r.method, "Reference": r.reference,
              "Bulk or layer": r.form, "Note": r.note, "Saved": r.created_at} for r in rows],
            hide_index=True, on_select="rerun", selection_mode="multi-row",
            # A new key after each change, so that old ticks do not mark other rows.
            key=f"cmp_saved_{hidden}_{len(rows)}_{rows[-1].id}",
        )
        picked = [rows[i].id for i in table.selection.rows]
        if st.button(button, disabled=not picked, key=f"cmp_hide_{hidden}"):
            results.set_hidden(path, picked, hidden)
            st.rerun()
    if saved:
        st.caption("Tick rows to hide wrong or outdated results. Nothing is deleted.")
    else:
        st.info("No results are shown in comparisons yet.")
