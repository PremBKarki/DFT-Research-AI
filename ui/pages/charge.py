"""Charge density difference, Bader charges and ELF."""

from dataclasses import asdict

import numpy as np
import streamlit as st

from core.config import get_settings
from tools import charge_density as charge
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


@storage_errors
def render() -> None:
    st.title("Charge Density")
    difference_tab, bader_tab, elf_tab = st.tabs(
        ["Charge density difference", "Bader charges", "Electron localization (ELF)"]
    )
    with difference_tab:
        _difference()
    with bader_tab:
        _bader()
    with elf_tab:
        _elf()


def _difference() -> None:
    st.write("Shows how electrons move when parts are joined, for example a layer and its "
             "terminations. All runs need the same cell, grid and atom positions.")
    available = folders(("CHGCAR",))
    if len(available) < 2:
        ask_for_folders("CHGCAR (the whole system and each part)")
        return
    whole = st.selectbox("Whole system", list(available), index=None, key="charge_whole")
    parts = st.multiselect("Parts", [n for n in available if n != whole], key="charge_parts")
    if st.button("Calculate difference", type="primary", disabled=whole is None or not parts):
        st.session_state.pop("charge_difference", None)
        try:
            with st.spinner("Reading CHGCAR files. Large files take a while..."):
                full = charge.read_charge(available[whole])
                change = charge.difference(full, [charge.read_charge(available[p]) for p in parts])
                height, per_length = charge.profile(full[0], change)
        except ValueError as error:
            st.error(str(error))
        else:
            st.session_state["charge_difference"] = (whole, parts, full[0], change, height,
                                                     per_length)
    if "charge_difference" not in st.session_state:
        return
    whole, parts, structure, change, height, per_length = st.session_state["charge_difference"]
    moved, total = charge.moved_charge(structure, change), float(change.mean())
    st.subheader(f"{whole} minus {', '.join(parts)}")
    show_values([("Electrons that moved", moved, "e per cell", 4),
                 ("Sum of the difference (should be 0)", total, "e per cell", 4)])
    if abs(total) > 0.01:
        st.warning("The numbers of electrons do not match. Check that all runs are neutral.")
    show(Plot("Height along c (Å)", "Δρ (e/Å)", [Line("Difference", height, per_length)],
              zero_y=True), "charge_difference")
    st.caption("Above zero: electrons gained. Below zero: electrons lost.")
    if st.button("Save for VESTA"):
        label = "_".join(whole.replace("\\", "/").split("/"))
        target = get_settings().exports_path / f"{label}_charge_difference.vasp"
        try:
            with st.spinner("Writing..."):
                charge.write_grid(structure, change, target)
        except ValueError as error:
            st.error(str(error))
        else:
            st.success(f"Saved {target}")
    show_method("$\\Delta\\rho = \\rho_{whole} - \\sum_i \\rho_{part,i}$. The curve is the integral over "
                "each a-b plane.")
    finish(
        "charge_density_agent", "charge_difference",
        {
            "whole": whole, "parts": parts, "electrons_moved_per_cell": moved,
            "sum_of_difference_e": total,
            "atom_heights_angstrom": [
                {"element": site.specie.symbol, "height": round(float(site.coords[2]), 3)}
                for site in list(structure)[:100]
            ],
            "profile_e_per_angstrom": [
                [round(float(h), 2), round(float(v), 4)]
                for h, v in zip(height[:: max(1, len(height) // 80)],
                                per_length[:: max(1, len(height) // 80)], strict=True)
            ],
        },
        "Where do electrons gather and where do they leave?",
    )


def _bader() -> None:
    st.write("Run the [Bader program](https://theory.cm.utexas.edu/henkelman/code/bader/) first. It "
             "writes ACF.dat.")
    picked = pick_calculation("bader", ("ACF.dat", "OUTCAR"), charge.read_bader, find=("ACF.dat",))
    if picked is None:
        return
    name, files, report = picked
    st.header(name)
    findings = charge.assess_bader(report)
    show_findings(findings)
    st.subheader("Mean charge of each element")
    show_values([(e, value, "e", 3) for e, value in report["mean_net_charge_e"].items()])
    st.caption("Positive: the atom lost electrons.")
    st.subheader("Atoms")
    st.dataframe(report["atoms"], hide_index=True, column_config={
        "atom": "Atom", "element": "Element", "valence_electrons": "Valence electrons",
        "bader_electrons": st.column_config.NumberColumn("Bader electrons", format="%.4f"),
        "net_charge_e": st.column_config.NumberColumn("Net charge (e)", format="%.4f"),
    })
    show_method("Net charge = valence electrons of the POTCAR (ZVAL in OUTCAR) − electrons in the "
                "Bader volume (CHARGE in ACF.dat).")
    finish("charge_density_agent", "bader",
           {"calculation": name, "files_sha256": files, **report, "atoms": report["atoms"][:200],
            "findings": [asdict(f) for f in findings]},
           "What do these charges say about the bonding?")


def _elf() -> None:
    picked = pick_calculation("elf", ("ELFCAR",), charge.read_elf)
    if picked is None:
        return
    name, files, (structure, grid) = picked
    st.header(f"{structure.composition.reduced_formula}: {name}")
    atoms = [f"{i + 1}: {site.specie.symbol}" for i, site in enumerate(structure)]
    left, right = st.columns(2)
    first = left.selectbox("From atom", range(len(atoms)), format_func=atoms.__getitem__)
    near = min(
        (j for j in range(len(atoms)) if j != first),
        key=lambda j: structure.get_distance(first, j), default=first,
    )
    second = right.selectbox("To atom", range(len(atoms)), index=near,
                             format_func=atoms.__getitem__, key=f"elf_to_{first}")
    try:
        distance, values = charge.along_bond(structure, grid, first, second)
    except ValueError:
        st.error("No copy of this atom was found nearby.")
        return
    middle = float(np.interp(distance[-1] / 2, distance, values))
    show_values([("Distance", distance[-1], "Å", 4), ("ELF at the midpoint", middle, "", 3)])
    show(Plot("Distance along the line (Å)", "ELF", [Line("ELF", distance, values)],
              y_range=(0, 1.02)), "elf")
    st.caption("Values at the atoms themselves are low, because POTCAR leaves out core electrons. For "
               "spin-polarized runs, the first set of data in the file is used.")
    show_method("The ELF lies between 0 and 1. About 1: electrons are localized, as in a covalent bond. "
                "0.5: like a uniform electron gas. The line goes to the nearest copy of the second "
                "atom, with linear interpolation of the grid. Open ELFCAR in VESTA for a map.")
    finish("charge_density_agent", "elf",
           {"calculation": name, "files_sha256": files, "from": atoms[first], "to": atoms[second],
            "distance_angstrom": distance[-1], "elf_at_midpoint": middle,
            "elf_along_line": [[round(float(d), 3), round(float(v), 3)]
                               for d, v in zip(distance[::5], values[::5], strict=True)]},
           "What kind of bond does this suggest?")
