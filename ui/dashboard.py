"""Home page: projects at a glance and development progress."""

import streamlit as st

from core.agent_manager import AGENTS, PHASES
from core.config import APP_NAME, AUTHOR, CURRENT_PHASE, TAGLINE
from ui.components import load_projects, project_table


def render() -> None:
    st.title(APP_NAME)
    st.write(TAGLINE)
    st.caption(f"Author: {AUTHOR}")

    projects = load_projects()
    ready = sum(agent.phase <= CURRENT_PHASE for agent in AGENTS)
    left, middle, right = st.columns(3)
    left.metric("Projects", len(projects))
    middle.metric("Active projects", sum(p["status"] == "Active" for p in projects))
    right.metric("Agents ready", f"{ready} of {len(AGENTS)}")

    st.header("Recent projects")
    if projects:
        project_table(projects[:5])
    else:
        st.info("No projects yet. Create one in the Research Project Manager.")

    st.header("Development phases")
    st.dataframe(
        [
            {
                "Phase": number,
                "Focus": name,
                "Status": "Available" if number <= CURRENT_PHASE else "Planned",
            }
            for number, name in enumerate(PHASES, start=1)
        ],
        hide_index=True,
        height="content",
    )
