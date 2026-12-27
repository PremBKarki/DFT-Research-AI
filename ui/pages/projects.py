"""Create research projects and track their status."""

import streamlit as st

from core.config import get_settings
from core.software_registry import CODE_NAMES
from database import db
from ui.components import load_projects, project_table, save


def render() -> None:
    st.title("Research Project Manager")
    path = get_settings().database_path
    projects = load_projects()
    if projects:
        project_table(projects)
    else:
        st.info("No projects yet. Create your first one below.")

    # A new key after each saved project gives an empty form; errors keep the input.
    with st.form(f"new_project_{len(projects)}"):
        st.subheader("New project")
        name = st.text_input("Project name", max_chars=120)
        material = st.text_input("Material", placeholder="e.g. Sc4N3", max_chars=120)
        code = st.selectbox("DFT code", CODE_NAMES)
        status = st.selectbox("Status", db.STATUSES)
        notes = st.text_area("Notes", max_chars=2000)
        if st.form_submit_button("Create project", type="primary"):
            save(lambda: db.add_project(path, name, material, status, notes, code))

    if projects:
        names = {p["id"]: p["name"] for p in projects}
        with st.form("change_status"):
            st.subheader("Change project status")
            project_id = st.selectbox("Project", names, format_func=names.get)
            new_status = st.selectbox("New status", db.STATUSES)
            if st.form_submit_button("Update status"):
                save(lambda: db.set_status(path, project_id, new_status))
