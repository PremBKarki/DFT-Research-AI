"""Building blocks shared by several pages."""

import functools
import json
import logging
import re
import sqlite3
from collections.abc import Callable

import streamlit as st

from core.agent_manager import PHASES, agents_for_page, load_agent
from core.config import CURRENT_PHASE, get_settings
from core.llm import LLMError, get_provider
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


def show_findings(findings) -> None:
    """Show the results of automatic checks, most serious first."""
    for level, box in (("problem", st.error), ("warning", st.warning), ("good", st.success)):
        for finding in findings:
            if finding.level == level:
                box(escape(finding.text))


def pick_structure(key: str):
    """Let the user upload a structure. Returns (name, structure) or None."""
    from tools.structure_analyzer import StructureError, read_structure

    upload = st.file_uploader("Structure file (POSCAR, CONTCAR or CIF)", key=key)
    if upload is None:
        return None
    try:
        text = upload.getvalue().decode("utf-8", errors="replace")
        with st.spinner("Reading the structure..."):
            return upload.name, read_structure(upload.name, text)
    except StructureError as error:
        st.error(str(error))
        return None


def ask_agent(module: str, facts: dict, example: str) -> None:
    """Let the user ask an agent about computed facts. Nothing is sent before that."""
    st.subheader("Ask the AI")
    try:
        provider = get_provider(get_settings())
    except LLMError as error:
        st.info(f"{error} The results above do not need it.")
        return
    data = json.dumps(facts, ensure_ascii=False, default=str)
    with st.form(f"{module}_question"):
        question = st.text_input("Question", value=example)
        asked = st.form_submit_button("Ask")
    with st.expander("Data sent with your question"):
        st.json(data, expanded=False)
    key = f"{module}_answer"
    if asked and question.strip():
        st.session_state.pop(key, None)
        try:
            with st.spinner("Thinking..."):
                answer = load_agent(module).respond(provider, data, question.strip())
        except LLMError as error:
            st.error(str(error))
        else:
            st.session_state[key] = (data, answer)
    if key in st.session_state and st.session_state[key][0] == data:
        st.markdown(st.session_state[key][1])


def planned_agents(page: str) -> None:
    """Describe the agents that will work on a page."""
    for agent in agents_for_page(page):
        if agent.phase <= CURRENT_PHASE:
            continue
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
