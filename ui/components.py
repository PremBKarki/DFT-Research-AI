"""Building blocks shared by several pages."""

import functools
import logging
import re
import sqlite3
from collections.abc import Callable

import streamlit as st

from core.agent_manager import PHASES, agents_for_page
from core.config import get_settings
from database import db

log = logging.getLogger("dft.ui")


def escape(text: str) -> str:
    """Show outside text literally instead of as Markdown or LaTeX."""
    return re.sub(r"([\\`*_\[\]<>$#~|:!])", r"\\\1", text)


def storage_errors(page: Callable[[], None]) -> Callable[[], None]:
    """Show a clear message if a page cannot read or save its data."""

    @functools.wraps(page)
    def wrapper() -> None:
        try:
            page()
        except (sqlite3.Error, OSError):
            log.exception("Could not read or save data")
            st.error("Data could not be read or saved. See logs/app.log.")

    return wrapper


def load_projects() -> list[dict]:
    """Read projects, or stop the page with a clear message if that fails."""
    try:
        return db.list_projects(get_settings().database_path)
    except (sqlite3.Error, OSError):
        log.exception("Could not read projects")
        st.error("The project database could not be opened. See logs/app.log.")
        st.stop()


def save(action: Callable[[], object]) -> None:
    """Run a database change, then refresh the page or explain the problem."""
    try:
        action()
    except ValueError as error:
        st.error(str(error))
    except (sqlite3.Error, OSError):
        log.exception("Could not save project")
        st.error("The change could not be saved. See logs/app.log.")
    else:
        st.rerun()


def project_table(projects: list[dict]) -> None:
    st.dataframe(
        projects,
        hide_index=True,
        column_order=["name", "material", "code", "status", "notes", "created_at"],
        column_config={
            "name": "Project",
            "material": "Material",
            "code": "DFT code",
            "status": "Status",
            "notes": "Notes",
            "created_at": "Created",
        },
    )


def planned_agents(page: str) -> None:
    """Describe the agents that will work on a page."""
    for agent in agents_for_page(page):
        with st.container(border=True):
            st.subheader(f"{agent.name} Agent")
            st.caption(f"Planned for Phase {agent.phase}. Not available yet.")
            st.markdown("\n".join(f"- {item}" for item in agent.capabilities))


def planned_page(title: str, phase: int, description: str) -> Callable[[], None]:
    """Build a page for a feature that is not implemented yet."""

    def page() -> None:
        st.title(title)
        st.write(description)
        st.info(f"Not available yet. Planned for Phase {phase}: {PHASES[phase - 1]}.")
        planned_agents(title)

    return page
