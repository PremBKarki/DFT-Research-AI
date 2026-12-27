"""Configuration status. API keys are never shown or entered here."""

import platform

import streamlit as st

from core.config import ROOT, get_settings


def render() -> None:
    settings = get_settings()
    st.title("Settings")

    st.header("Claude API")
    if settings.has_api_key:
        st.success("An API key is set. It has not been tested; that comes in Phase 2.")
    else:
        st.info("No API key set. Phase 1 works without one.")
    st.write("Keys are read from the `.env` file only, never shown or entered here.")

    st.header("Appearance")
    st.write("Choose light or dark from the menu at the top right, under Settings.")

    st.header("System")
    st.markdown(
        f"- Python: {platform.python_version()}\n"
        f"- Streamlit: {st.__version__}\n"
        f"- Project folder: `{ROOT}`\n"
        f"- Database: `{settings.database_path}`"
    )
