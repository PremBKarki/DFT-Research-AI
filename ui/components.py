"""Building blocks shared by several pages."""

import functools
import hashlib
import json
import logging
import re
import sqlite3
import tempfile
from collections.abc import Callable
from fnmatch import fnmatchcase
from pathlib import Path

import streamlit as st

from core.agent_manager import load_agent
from core.config import APP_NAME, APP_VERSION, get_settings, save_provider
from core.llm import LLMError, get_provider
from database import db
from tools.number_check import input_problems, unknown_numbers, wrong_signs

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


def pick_calculation(
    key: str,
    names: tuple[str, ...],
    read: Callable[[Path], object],
    button: str = "Analyze",
    find: tuple[str, ...] | None = None,
) -> tuple[str, dict[str, str], object] | None:
    """Choose a calculation folder or upload its files, then read it.

    `names` are the accepted file names (* allowed); `find` are those that mark a folder.
    Returns the name, a checksum for each file, and what `read` returned.
    """
    from tools.vasp_reader import find_folders

    root = get_settings().database_path.parent / "calculations"
    source = st.radio("Files", ["Folder", "Upload"], horizontal=True, key=f"{key}_source")
    if source == "Folder":
        folders = find_folders(root, find or names) if root.exists() else []
        if not folders:
            st.info(f"Copy a calculation folder with {' or '.join(find or names)} into {root} "
                    "and reload this page.")
            return None
        folder = st.selectbox(
            "Calculation", folders, key=f"{key}_folder",
            format_func=lambda path: str(path.relative_to(root)),
        )
        if st.button(button, type="primary", key=f"{key}_run"):
            _read_calculation(key, str(folder.relative_to(root)), folder, names, read)
    else:
        uploads = st.file_uploader(
            "Files of one calculation", accept_multiple_files=True, key=f"{key}_files"
        )
        st.caption("Keep the original names: " + ", ".join(names))
        if uploads and st.button(button, type="primary", key=f"{key}_run"):
            known = [f for f in uploads if any(fnmatchcase(f.name, name) for name in names)]
            if len(known) < len(uploads):
                st.warning("Files with other names were ignored.")
            with tempfile.TemporaryDirectory() as temporary:
                for file in known:
                    (Path(temporary) / Path(file.name).name).write_bytes(file.getvalue())
                _read_calculation(key, "Uploaded files", Path(temporary), names, read)
    return st.session_state.get(f"{key}_report")


def _read_calculation(key, name, folder, names, read) -> None:
    st.session_state.pop(f"{key}_report", None)
    try:
        with st.spinner("Reading files..."):
            report = read(folder)
            files = {}
            for path in sorted(folder.iterdir()):
                # POTCAR is licensed: not even a checksum of it is passed on.
                if path.name != "POTCAR" and any(fnmatchcase(path.name, n) for n in names):
                    with path.open("rb") as file:
                        files[path.name] = hashlib.file_digest(file, "sha256").hexdigest()
    except ValueError as error:
        st.error(str(error))
    else:
        st.session_state[f"{key}_report"] = (name, files, report)


def show_values(rows: list[tuple[str, float | None, str, int]]) -> None:
    """Show (quantity, value, unit, decimals). Missing values are named, never zero."""
    st.dataframe(
        [
            {
                "Quantity": label,
                "Value": "Not available" if value is None else f"{value:.{digits}f}",
                "Unit": unit,
            }
            for label, value, unit, digits in rows
        ],
        hide_index=True,
    )


def show_method(text: str) -> None:
    with st.expander("Method and formulas"):
        st.markdown(text)


def add_to_comparison(key: str, new: list) -> None:
    """Offer to save results for the Material Comparison page."""
    from database import results

    if st.button("Add to Material Comparison", key=f"{key}_add", disabled=not new):
        count = results.save(get_settings().database_path, new)
        st.session_state["comparison_added"] = (key, count, len(new) - count)
        st.rerun()  # so that the comparison shows the new results at once
    if st.session_state.get("comparison_added", ("",))[0] == key:
        _, count, known = st.session_state.pop("comparison_added")
        st.success(f"{count} results added." + (f" {known} were already saved." if known else ""))


def _plain(value):
    """Turn NumPy numbers into normal ones for JSON."""
    return value.item() if hasattr(value, "item") else str(value)


def finish(module: str, key: str, facts: dict, example: str) -> None:
    """Offer the results as a file, then questions about them."""
    text = json.dumps({"written_by": f"{APP_NAME} {APP_VERSION}", **facts}, ensure_ascii=False,
                      indent=2, default=_plain)
    st.download_button(
        "Download results (JSON)", text, f"{key}_results.json", key=f"{key}_json",
        help="Values, settings and a checksum of each input file",
    )
    ask_agent(module, facts, example, key)


AI_CHOICES = {"ollama": "Free: on this computer", "claude": "Paid: Claude API"}


def choose_ai(key: str) -> None:
    """Let the user switch between free and paid AI. The choice counts for the whole app."""
    settings = get_settings()
    if settings.demo:
        return
    name = f"ai_{key}"

    def changed() -> None:
        try:
            save_provider(st.session_state[name])
        except OSError:
            log.exception("Could not save the choice of AI")
            st.toast("The choice could not be saved. See logs/app.log.")

    # Set before drawing, so that all switches in the app show the same choice.
    st.session_state[name] = (
        settings.llm_provider if settings.llm_provider in AI_CHOICES else None)
    st.radio("AI for answers", AI_CHOICES, format_func=AI_CHOICES.get, horizontal=True, key=name,
             on_change=changed)
    if settings.local_ai:
        st.caption("The free AI is a small model. In our tests it stated the meaning of VASP settings "
                   "wrongly several times. Check every statement before you use it.")


def ask_agent(
    module: str, facts: dict, example: str, name: str | None = None, task: str = "respond"
) -> None:
    """Let the user ask an agent about computed facts. Nothing is sent before that.

    `task` is the function of the agent that answers.
    """
    st.subheader("Ask the AI")
    choose_ai(name or module)
    try:
        provider = get_provider(get_settings())
    except LLMError as error:
        st.info(f"{error} The results above do not need it.")
        return
    name = name or module  # one agent can appear twice on a page
    data = json.dumps(facts, ensure_ascii=False, default=_plain)
    with st.form(f"{name}_question"):
        question = st.text_input("Question", value=example)
        asked = st.form_submit_button("Ask")
    with st.expander("Data sent with your question"):
        st.json(data, expanded=False)
    key = f"{name}_answer"
    if asked and question.strip():
        st.session_state.pop(key, None)
        try:
            with st.spinner("Thinking..."):
                respond = getattr(load_agent(module), task)
                answer = respond(provider, data, question.strip())
        except LLMError as error:
            st.error(str(error))
        else:
            st.session_state[key] = (data, answer)
    if key in st.session_state and st.session_state[key][0] == data:
        st.markdown(st.session_state[key][1])
        show_unknown_numbers(unknown_numbers(st.session_state[key][1], data + question))
        show_wrong_signs(wrong_signs(st.session_state[key][1], data + question))
        show_input_problems(st.session_state[key][1])


def show_input_problems(answer: str) -> None:
    """Warn about an INCAR of the AI that breaks the app's own rules."""
    if found := input_problems(answer):
        st.warning("The app's own check of the INCAR in this answer found:\n\n"
                   + "\n".join(f"- {escape(text)}" for text in found))


def show_wrong_signs(numbers: list[str]) -> None:
    if numbers:
        st.warning(f"The data have these numbers of the answer only with the opposite sign: "
                   f"{', '.join(numbers)}. This can be an error or only another way to say it. "
                   "Compare them with the data.")


def show_unknown_numbers(numbers: list[str]) -> None:
    if numbers:
        st.warning(f"These numbers of the answer are not in the data that was sent: "
                   f"{', '.join(numbers)}. They can be general advice or the AI's own arithmetic. "
                   "Check them before you use them.")
