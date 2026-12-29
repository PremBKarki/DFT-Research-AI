"""Dielectric function and optical spectra."""

from dataclasses import asdict

import numpy as np
import streamlit as st

from tools import optical_analysis as optical
from ui.components import (
    finish,
    pick_calculation,
    show_findings,
    show_method,
    show_values,
    storage_errors,
)
from ui.plots import Line, Plot, show

LABELS = {
    "Refractive index": ("refractive_index", "Refractive index n"),
    "Extinction coefficient": ("extinction", "Extinction coefficient k"),
    "Reflectivity": ("reflectivity", "Reflectivity"),
    "Absorption coefficient": ("absorption", "Absorption (cm⁻¹)"),
    "Energy loss function": ("energy_loss", "Energy loss function"),
}


@storage_errors
def render() -> None:
    st.title("Optical Properties")
    picked = pick_calculation("optical", ("vasprun.xml",), optical.read_optics)
    if picked is None:
        return
    name, files, optics = picked
    st.header(f"{optics.settings['formula']}: {name}")
    findings = optical.assess(optics)
    show_findings(findings)
    layer = optics.height is not None
    static = optics.real[0]
    rows = [(f"Static dielectric constant, {d}", static[i], "", 3)
            for i, d in enumerate(optical.DIRECTIONS)]
    if layer:
        rows += [(f"2D polarizability, {d}", optical.polarizability(static[i], optics.height), "Å", 3)
                 for i, d in enumerate(optical.DIRECTIONS[:2])]
    show_values(rows)
    st.caption("Electronic part only (atoms fixed), at the lowest energy in the file.")
    choices = [*(["Absorbance of the layer"] if layer else []), "Dielectric function", *LABELS]
    kind = st.selectbox("Spectrum", choices)
    highest = float(optics.energies.max())
    low, high = st.slider("Energy range (eV)", 0.0, highest, (0.0, min(10.0, highest)))
    spectra = [optical.spectra(optics.energies, optics.real[:, i], optics.imaginary[:, i])
               for i in range(3)]
    if kind == "Absorbance of the layer":
        label = "Absorbance (%)"
        curves = [(d, 100 * optical.absorbance(optics.energies, optics.real[:, i],
                                               optics.imaginary[:, i], optics.height), i, "solid")
                  for i, d in enumerate(optical.DIRECTIONS[:2])]
    elif kind == "Dielectric function":
        label = "Dielectric function"
        curves = [(f"{part}, {d}", values[:, i], i, dash)
                  for part, values, dash in (("Real", optics.real, "solid"),
                                             ("Imaginary", optics.imaginary, "dash"))
                  for i, d in enumerate(optical.DIRECTIONS)]
    else:
        key, label = LABELS[kind]
        curves = [(d, spectra[i][key], i, "solid") for i, d in enumerate(optical.DIRECTIONS)]
    curves = _merge(curves)
    inside = (optics.energies >= low) & (optics.energies <= high)
    values = np.concatenate([curve[1][inside] for curve in curves])
    values = values[np.isfinite(values)]
    limits = None
    if values.size:
        margin = 0.05 * (values.max() - values.min() or 1.0)
        limits = (float(values.min() - margin), float(values.max() + margin))
    show(Plot("Photon energy (eV)", label,
              [Line(n, optics.energies, v, c, dash) for n, v, c, dash in curves],
              (low, high), limits), "optical")
    st.caption("xx, yy and zz: light polarized along x, y and z. Off-diagonal parts are left out.")
    show_method(
        "With $|\\varepsilon| = \\sqrt{\\varepsilon_1^2+\\varepsilon_2^2}$:\n\n"
        "$n = \\sqrt{(|\\varepsilon|+\\varepsilon_1)/2}$, "
        "$k = \\sqrt{(|\\varepsilon|-\\varepsilon_1)/2}$, "
        "$R = \\frac{(n-1)^2+k^2}{(n+1)^2+k^2}$, "
        "$\\alpha = 2Ek/\\hbar c$, "
        "$L = \\varepsilon_2/|\\varepsilon|^2$.\n\n"
        "For a layer in a cell of height $L_z$: absorbance "
        "$A = 4\\,\\mathrm{Re}\\,s/|2+s|^2$ of a free-standing sheet at normal incidence, with "
        "$s = (E L_z/\\hbar c)[\\varepsilon_2 - i(\\varepsilon_1 - 1)]$, and polarizability $\\chi = (\\varepsilon_1(0)-1)L_z/4\\pi$. "
        "Neither depends on the amount of vacuum."
    )
    facts = {
        "calculation": name, "files_sha256": files, "settings": optics.settings,
        "layer_cell_height_angstrom": optics.height, "metallic": optics.metallic,
        "static_dielectric_xx_yy_zz": static.tolist(),
        "highest_absorption_below_10_eV": _peaks(optics, spectra),
        "findings": [asdict(finding) for finding in findings],
    }
    if layer:
        facts["polarizability_2D_angstrom"] = [
            optical.polarizability(static[i], optics.height) for i in range(2)
        ]
    finish("optical_agent", "optical", facts, "What do these optical spectra show?")


def _merge(curves: list[tuple]) -> list[tuple]:
    """Draw equal curves once, e.g. xx and yy of a hexagonal crystal."""
    merged: list[tuple] = []
    for name, values, color, dash in curves:
        for i, (other, known, *style) in enumerate(merged):
            if style[1] == dash and np.allclose(values, known, rtol=1e-3, equal_nan=True):
                merged[i] = (f"{other} = {name.split(', ')[-1]}", known, *style)
                break
        else:
            merged.append((name, values, color, dash))
    return merged


def _peaks(optics, spectra) -> dict:
    inside = optics.energies <= 10
    result = {}
    for direction, values in zip(optical.DIRECTIONS, spectra, strict=True):
        place = int(values["absorption"][inside].argmax())
        result[direction] = {"energy_eV": optics.energies[place],
                             "absorption_per_cm": values["absorption"][place]}
    return result
