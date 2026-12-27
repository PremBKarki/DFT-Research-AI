"""Reference list of DFT packages and what is installed."""

import streamlit as st

from core.software_registry import packages
from ui.components import ask_agent, planned_agents


def render() -> None:
    st.title("DFT Software Center")
    rows = packages()
    found = [row for row in rows if row["found"]]
    if found:
        st.success("Found on this computer: " + ", ".join(row["name"] for row in found))
    else:
        st.info(
            "No DFT package was found on this computer. That is normal: most run on Linux "
            "workstations or HPC servers."
        )
    st.caption("Only commands in the search path (PATH) are found, not those inside WSL.")
    lines = [
        f"| [{row['name']}]({row['url']}) | {row['method']} | {row['access']} "
        f"| {row['inputs'].replace('*', chr(92) + '*')} "
        f"| {row['outputs'].replace('*', chr(92) + '*')} |"
        for row in rows
    ]
    st.markdown(
        "\n".join(["| Package | Method | Access | Input | Output |", "|---|---|---|---|---|", *lines])
    )
    st.caption("Access terms can change. Confirm them on the official website.")
    ask_agent(
        "dft_software_agent",
        {"packages": rows},
        "Which packages suit phonons of a magnetic MXene monolayer?",
    )
    planned_agents("DFT Software Center")
