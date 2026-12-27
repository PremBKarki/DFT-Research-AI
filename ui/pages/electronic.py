"""Band structure, band gap and density of states."""

from dataclasses import asdict

import numpy as np
import streamlit as st

from tools import band_analysis, dos_analysis, qe_files
from ui.components import (
    finish,
    pick_calculation,
    show_findings,
    show_method,
    show_values,
    storage_errors,
)
from ui.plots import Line, Plot, branches, show

SPIN = {"all": "Bands", "up": "Spin up", "down": "Spin down"}


@storage_errors
def render() -> None:
    st.title("Electronic Properties")
    bands_tab, dos_tab = st.tabs(["Band structure", "Density of states"])
    with bands_tab:
        _bands()
    with dos_tab:
        _dos()


def _bands() -> None:
    picked = pick_calculation(
        "bands", ("vasprun.xml", "EIGENVAL", "OUTCAR", "KPOINTS", "CONTCAR", "POSCAR", "INCAR",
                  qe_files.XML, "*.in"),
        band_analysis.read_bands, find=("vasprun.xml", "EIGENVAL", qe_files.XML),
    )
    if picked is None:
        return
    name, files, bands = picked
    st.header(f"{bands.settings['formula']}: {name}")
    st.caption(f"Read from {bands.source}.")
    fermi = st.number_input(
        "Fermi energy of the static run (eV, optional)", value=None, format="%.4f",
        help="Needed for metals: a band-structure run gives only a rough Fermi energy.",
        key="bands_fermi",
    )
    if fermi is not None:
        bands = band_analysis.with_fermi(bands, fermi)
    findings = band_analysis.assess(bands)
    show_findings(findings)
    gap = bands.gap
    show_values(
        [
            ("Band gap", gap.gap, "eV", 4),
            ("Smallest direct gap", gap.direct_gap, "eV", 4),
            ("Highest filled state (VBM)", gap.vbm, "eV", 4),
            ("Lowest empty state (CBM)", gap.cbm, "eV", 4),
            ("Fermi energy", bands.fermi, "eV", 4),
        ]
    )
    if gap.kind == "metal":
        st.caption("A metal has no band gap, so the gap and band edges are not available.")
    else:
        st.caption(f"VBM at k = ({_point(gap.vbm_k)}), CBM at k = ({_point(gap.cbm_k)}).")
    zero = bands.fermi if gap.kind == "metal" else gap.vbm
    if not bands.is_path:
        st.info("The k-points of this run form a grid, not a path, so there is no band plot. "
                "Prepare a path in VASP Workspace > Prepare inputs > Band structure.")
    elif zero is None:
        st.info("Enter the Fermi energy to draw the bands.")
    else:
        top = min(20.0, 4.0 + float(np.ceil(gap.gap or 0)))  # keep the lowest empty bands visible
        low, high = st.slider("Energy range (eV)", -20.0, 20.0, (-4.0, top), 0.5, key="bands_range")
        reference = "E − E_F" if gap.kind == "metal" else "E − E_VBM"
        show(
            Plot(
                "",
                f"{reference} (eV)",
                [
                    Line(SPIN[spin], *branches(bands.distances, values - zero, bands.breaks), i,
                         "dash" if spin == "down" else "solid")
                    for i, (spin, values) in enumerate(bands.energies.items())
                ],
                y_range=(low, high),
                ticks=bands.ticks,
                zero_y=True,
            ),
            "band_structure",
        )
    show_method(
        "The gap is found by counting electrons. With $N$ electrons per cell, the $N$ lowest "
        "states at every k-point are filled (two electrons per band without spin polarization):"
        "\n\n$$E_g = \\min_k E_{N+1}(k) - \\max_k E_N(k)$$\n\n"
        "If the result is negative, the material is a metal. The Fermi energy is not needed."
    )
    finish(
        "electronic_agent", "bands",
        {
            "calculation": name, "files_sha256": files, "settings": bands.settings,
            "gap": asdict(gap), "fermi_eV": bands.fermi,
            "fermi_source": "entered by user" if bands.fermi_given else bands.source,
            "source": bands.source,
            "gap_of_each_spin_eV": bands.spin_gaps, "electrons": bands.electrons,
            "path": [label for _, label in bands.ticks],
            "findings": [asdict(finding) for finding in findings],
        },
        "What does this band structure tell me?",
    )


def _point(k) -> str:
    return ", ".join(f"{value:.3f}" for value in k)


def _dos() -> None:
    picked = pick_calculation(
        "dos", ("vasprun.xml", "DOSCAR", "OUTCAR", "CONTCAR", "POSCAR", "INCAR",
                *qe_files.FILES),
        dos_analysis.read_dos, find=("vasprun.xml", "DOSCAR", "*.dos"),
    )
    if picked is None:
        return
    name, files, dos = picked
    st.header(f"{dos.settings['formula']}: {name}")
    st.caption(f"Read from {dos.source}.")
    findings = dos_analysis.assess(dos)
    show_findings(findings)
    show_values(
        [
            *(
                (f"DOS at the Fermi energy{'' if spin == 'all' else f', spin {spin}'}", value,
                 "states/eV/cell", 3)
                for spin, value in dos.at_fermi.items()
            ),
            ("Fermi energy", dos.fermi, "eV", 4),
        ]
    )
    choices = ["Total", *(["By element", "By orbital"] if dos.projected else [])]
    kind = st.radio("Show", choices, horizontal=True, key="dos_kind")
    series = {"Total": dos.total}
    if kind == "By element":
        series |= {e: _sum(orbitals.values()) for e, orbitals in dos.projected.items()}
    elif kind == "By orbital":
        element = st.selectbox("Element", list(dos.projected), key="dos_element")
        series = {f"{element} {name}": v for name, v in dos.projected[element].items()}
    low, high = st.slider("Energy range (eV)", -20.0, 20.0, (-6.0, 6.0), 0.5, key="dos_range")
    lines = []
    if len(series) > 8:
        st.warning("Only the first eight curves are shown.")
    for i, (label, spins) in enumerate(list(series.items())[:8]):
        for spin, values in spins.items():
            # The usual drawing: spin down points downwards.
            sign, end = (-1, " (down)") if spin == "down" else (1, " (up)" if spin == "up" else "")
            lines.append(Line(label + end, dos.energies, sign * values, i,
                              "dash" if spin == "down" else "solid"))
    inside = (dos.energies >= low) & (dos.energies <= high)
    top = max((abs(line.y[inside]).max() for line in lines if inside.any()), default=1.0) * 1.05
    show(
        Plot("E − E_F (eV)", "DOS (states/eV/cell)", lines, (low, high),
             (-top if "down" in dos.total else 0, top or 1.0), zero_x=True,
             zero_y="down" in dos.total),
        "dos",
    )
    if "down" in dos.total:
        st.caption("Spin down is drawn below zero. The values themselves are positive.")
    show_method(
        "Energies are relative to the Fermi energy in the file. Spin polarization at the Fermi "
        "energy: $P = (N_\\uparrow - N_\\downarrow)/(N_\\uparrow + N_\\downarrow)$."
    )
    finish(
        "electronic_agent", "dos",
        {
            "calculation": name, "files_sha256": files, "settings": dos.settings,
            "source": dos.source,
            "fermi_eV": dos.fermi, "dos_at_fermi_states_per_eV_cell": dos.at_fermi,
            "spin_polarization": dos.polarization,
            "projected_dos_at_fermi": dos_analysis.projected_at_fermi(dos),
            "findings": [asdict(finding) for finding in findings],
        },
        "Which orbitals dominate near the Fermi energy?",
    )


def _sum(orbitals) -> dict:
    orbitals = list(orbitals)
    return {spin: sum(orbital[spin] for orbital in orbitals) for spin in orbitals[0]}
