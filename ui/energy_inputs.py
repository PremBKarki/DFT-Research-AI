"""Choosing calculations or typing energies, for the energy pages."""

from pathlib import Path

import streamlit as st

from core.config import get_settings
from tools.energies import Total, read_total, typed_totals
from tools.vasp_reader import find_folders

TYPE = "Type a value"


def folders(patterns: tuple[str, ...] = ("OUTCAR",)) -> dict[str, Path]:
    """Return calculation folders by their name below data/calculations."""
    root = get_settings().database_path.parent / "calculations"
    found = find_folders(root, patterns) if root.exists() else []
    return {str(folder.relative_to(root)): folder for folder in found}


def ask_for_folders(files: str) -> None:
    root = get_settings().database_path.parent / "calculations"
    st.info(f"Copy calculation folders with {files} into {root} and reload this page.")


@st.cache_data(show_spinner="Reading OUTCAR...", max_entries=200)
def _load(folder: str, name: str, version: tuple) -> Total:
    # `version` makes Streamlit read a file again after it changed.
    return read_total(Path(folder), name)


def read(name: str, folder: Path) -> Total:
    """Read one calculation, from memory if its files did not change. Raises ValueError."""
    version = tuple(
        (path.name, path.stat().st_mtime_ns, path.stat().st_size)
        for path in sorted(folder.iterdir())
        if path.name in ("OUTCAR", "KPOINTS", "INCAR", "vasprun.xml")
    )
    return _load(str(folder), name, version)


def load(name: str, folder: Path) -> Total | None:
    """Read one calculation, or show why that is not possible."""
    try:
        return read(name, folder)
    except ValueError as error:
        st.error(str(error))
        return None


def pick_runs(key: str, label: str, typed: bool = True) -> list[Total]:
    """Choose several calculations, or type formulas and energies."""
    source = "Folders"
    if typed:
        source = st.radio(f"{label} from", ["Folders", "Typed values"], horizontal=True,
                          key=f"{key}_source")
    if source == "Typed values":
        text = st.text_area(
            f"{label}: atoms in the cell and total energy (eV)", key=f"{key}_text",
            placeholder="Sc4N3 -65.123\nSc2N -27.456",
            help="One per line. Write all atoms of the cell, e.g. Sc8N6 for two formula units.",
        )
        try:
            return typed_totals(text)
        except ValueError as error:
            st.error(str(error))
            return []
    available = folders()
    if not available:
        ask_for_folders("OUTCAR")
        return []
    chosen = st.multiselect(label, list(available), key=f"{key}_runs")
    return [run for name in chosen if (run := load(name, available[name])) is not None]


def pick_elements(
    key: str, elements: list[str], single_atom: bool
) -> tuple[dict[str, float], list[Total]]:
    """Get the energy per atom of each element. Missing ones are left out, never zero."""
    available = folders()
    energies: dict[str, float] = {}
    runs: list[Total] = []
    what = "isolated atom" if single_atom else "stable phase"
    for element in elements:
        left, right = st.columns(2)
        choice = left.selectbox(f"{element}, {what}", [TYPE, *available], key=f"{key}_{element}")
        if choice == TYPE:
            value = right.number_input(
                f"Energy of {element} (eV per atom)", value=None, format="%.6f",
                key=f"{key}_{element}_value",
            )
            if value is not None:
                energies[element] = value
                runs.append(Total(f"{element} (typed)", {element: 1}, value))
            continue
        run = load(choice, available[choice])
        if run is None:
            continue
        if set(run.composition) != {element}:
            st.error(f"{choice} contains {run.formula}, not only {element}.")
        elif single_atom and run.atoms != 1:
            st.error(f"{choice} has {run.atoms} atoms. An isolated atom is needed.")
        else:
            energies[element] = run.energy / run.atoms
            runs.append(run)
            right.metric(f"Energy of {element} (eV per atom)", f"{energies[element]:.6f}")
    return energies, runs


def elements_of(runs: list[Total]) -> list[str]:
    return list(dict.fromkeys(element for run in runs for element in run.composition))
