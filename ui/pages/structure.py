"""Analyze a crystal structure and build other cells."""

from dataclasses import asdict

import streamlit as st

from ui.components import ask_agent, pick_structure


def render() -> None:
    st.title("Structure Analysis")
    picked = pick_structure("structure_file")
    if picked is None:
        return
    from tools import structure_analyzer as analyzer

    name, structure = picked
    left, right = st.columns(2)
    symprec = left.select_slider(
        "Symmetry tolerance (Å)", [0.001, 0.003, 0.01, 0.03, 0.1], value=0.01
    )
    tolerance = right.slider("Neighbour distance limit (times covalent radii)", 1.0, 1.4, 1.15)
    cell = left.selectbox(
        "Cell", ["original", "primitive", "conventional", "supercell"], format_func=str.capitalize
    )
    repeats = (1, 1, 1)
    if cell == "supercell":
        columns = right.columns(3)
        repeats = tuple(
            int(column.number_input(f"Along {axis}", 1, 10, 2 if axis != "c" else 1))
            for column, axis in zip(columns, "abc", strict=True)
        )
    try:
        with st.spinner("Analyzing..."):
            structure = analyzer.transform(structure, cell, repeats, symprec)
            summary = analyzer.summarize(structure, symprec)
            pairs = analyzer.neighbours(structure, tolerance)
    except analyzer.StructureError as error:
        st.error(str(error))
        return

    st.header(summary.formula)
    s = summary
    rows = [
        ("Space group", f"{s.space_group} (No. {s.space_group_number}), {s.crystal_system}"),
        ("Atoms in cell", str(s.atoms)),
        ("a, b, c", f"{s.a:.4f}, {s.b:.4f}, {s.c:.4f} Å"),
        ("α, β, γ", f"{s.alpha:.3f}, {s.beta:.3f}, {s.gamma:.3f}°"),
        ("Volume", f"{s.volume:.4f} Å³"),
    ]
    if s.vacuum is None:
        rows.append(("Density", f"{s.density:.4f} g/cm³"))
    else:
        rows += [
            ("Layer thickness (between atomic centres)", f"{s.layer_thickness:.4f} Å"),
            ("Vacuum along c", f"{s.vacuum:.4f} Å"),
        ]
    st.dataframe([{"Property": p, "Value": v} for p, v in rows], hide_index=True)
    if s.vacuum is not None:
        st.caption("Volume includes the vacuum, so it is not a property of the material.")
        st.caption(analyzer.vacuum_verdict(s.vacuum))

    st.subheader("Neighbour distances")
    number = st.column_config.NumberColumn
    st.dataframe(
        pairs,
        hide_index=True,
        column_config={
            "atom": "Atom",
            "neighbour": "Neighbour",
            "per_atom": number("Neighbours per atom", format="%.2f"),
            "shortest": number("Shortest (Å)", format="%.4f"),
            "mean": number("Mean (Å)", format="%.4f"),
            "longest": number("Longest (Å)", format="%.4f"),
        },
    )
    st.caption("Pairs are chosen by distance only. A listed pair is not always a bond.")
    if cell in ("primitive", "conventional"):
        st.caption("The standard cell can have rotated axes and a different atom order.")

    st.download_button("Download POSCAR", analyzer.to_poscar(structure), f"{s.formula}_{cell}.vasp")
    st.download_button("Download CIF", analyzer.to_cif(structure), f"{s.formula}_{cell}.cif")
    ask_agent(
        "structure_agent",
        {"file": name, "cell": cell, "symmetry_tolerance_angstrom": symprec,
         "summary": asdict(summary), "neighbours": pairs,
         "vacuum_verdict": None if s.vacuum is None else analyzer.vacuum_verdict(s.vacuum),
         "units": "lengths angstrom, angles degrees, volume cubic angstrom, density g/cm3"},
        "What is notable about this structure?",
    )
