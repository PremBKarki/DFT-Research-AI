"""Reference list of DFT packages."""

import streamlit as st

from core.software_registry import DFT_CODES
from ui.components import planned_agents


def render() -> None:
    st.title("DFT Software Center")
    st.write(
        "Reference list only. Detecting installed packages, file formats and "
        "requirements come in Phase 4."
    )
    rows = [
        f"| [{name}]({url}) | {method} | {access} |"
        for name, method, access, url in DFT_CODES
    ]
    st.markdown("\n".join(["| Package | Method | Access |", "| --- | --- | --- |", *rows]))
    st.caption("Access terms can change. Confirm them on the official website.")
    planned_agents("DFT Software Center")
