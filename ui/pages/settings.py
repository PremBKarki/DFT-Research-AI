"""Configuration status. API keys are never shown or entered here."""

import platform

import streamlit as st

from core.config import ROOT, Settings, get_settings
from core.llm import LLMError, get_provider


def render() -> None:
    settings = get_settings()
    st.title("Settings")

    if settings.demo:
        st.info("This is the online demo. AI answers are switched off, and your data is deleted "
                "when you leave. Install the app on your own computer for real work.")
        return

    st.header("Claude API")
    st.write(f"Model: `{settings.claude_model}`")
    if settings.has_api_key:
        st.write("An API key is set.")
        if st.button("Test connection"):
            _test_connection(settings)
        st.caption("The test uses no tokens. Keys are never shown or entered here.")
    else:
        st.info("No API key set. The AI Research Assistant needs one.")
        st.markdown(
            "1. Create a key in the [Claude Console](https://platform.claude.com/). "
            "API use is billed there, separately from a Claude subscription.\n"
            "2. In the project folder, copy `.env.example` to a new file named `.env`.\n"
            "3. Put the key after `ANTHROPIC_API_KEY=`, save, and reload this page."
        )

    st.header("Appearance")
    st.write("Choose light or dark from the menu at the top right, under Settings.")

    st.header("System")
    st.markdown(
        f"- Python: {platform.python_version()}\n"
        f"- Streamlit: {st.__version__}\n"
        f"- Project folder: `{ROOT}`\n"
        f"- Database: `{settings.database_path}`"
    )


def _test_connection(settings: Settings) -> None:
    try:
        with st.spinner("Connecting..."):
            name = get_provider(settings).check()
    except LLMError as error:
        st.error(str(error))
    else:
        st.success(f"Connected. {name} is available.")
