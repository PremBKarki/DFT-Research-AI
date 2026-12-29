"""Search materials databases by formula."""

from datetime import date

import streamlit as st

from tools import materials_database


def render() -> None:
    st.title("Materials Database")
    st.write("Calculated data from Materials Project, JARVIS-DFT and OQMD.")
    with st.form("materials_form"):
        formula = st.text_input("Chemical formula", placeholder="e.g. Sc2C")
        submitted = st.form_submit_button("Search", type="primary")
    if submitted and formula.strip():
        st.session_state.pop("materials", None)
        try:
            with st.spinner("Searching three databases..."):
                result = materials_database.search(formula)
        except ValueError as error:
            st.error(str(error))
        else:
            st.session_state["materials"] = (formula.strip(), date.today(), result)
    if "materials" not in st.session_state:
        return

    formula, day, result = st.session_state["materials"]
    for problem in result.problems:
        st.warning(problem)
    if not result.materials:
        st.info(f"No entries for {formula} were found in the databases that answered.")
        return
    energy = st.column_config.NumberColumn
    st.dataframe(
        [
            {key: value for key, value in vars(material).items() if key != "cell"}
            for material in result.materials
        ],
        hide_index=True,
        column_order=[
            "source", "url", "kind", "method", "space_group", "formation_energy",
            "hull_distance", "band_gap", "mbj_gap", "a", "b", "c", "atoms",
        ],
        column_config={
            "source": "Source",
            "url": st.column_config.LinkColumn("Entry", display_text=r"([^/]+?)(?:\.xml)?$"),
            "kind": "Type",
            "method": "Method",
            "space_group": "Space group",
            "formation_energy": energy("Formation energy (eV/atom)", format="%.3f"),
            "hull_distance": energy("Hull distance (eV/atom)", format="%.3f"),
            "band_gap": energy("Band gap (eV)", format="%.3f"),
            "mbj_gap": energy("Band gap, MBJ (eV)", format="%.3f"),
            "a": energy("a (Å)", format="%.3f"),
            "b": energy("b (Å)", format="%.3f"),
            "c": energy("c (Å)", format="%.3f"),
            "atoms": "Atoms in cell",
        },
    )
    st.caption(f"{formula}, retrieved {day.isoformat()}.")
    st.markdown(
        '- "None" means the database gave no value. It does not mean zero.\n'
        "- Compare energies only within one source and method.\n"
        "- For a single layer, c includes the vacuum. Its hull distance may not include "
        "the energy needed to separate it from the bulk; compare the formation energies.\n"
        "- These functionals usually underestimate band gaps. MBJ (Tran-Blaha modified Becke-Johnson) is "
        "usually closer to experiment. Only JARVIS-DFT has it, and not for every entry.\n"
        "- Data sources: [Materials Project](https://materialsproject.org) and "
        "[OQMD](https://oqmd.org), both under "
        "[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) (Materials Project entries from "
        "GNoME: non-commercial use only), and [JARVIS-DFT](https://jarvis.nist.gov) of NIST. If you "
        "publish a value, cite the database as its website asks."
    )
