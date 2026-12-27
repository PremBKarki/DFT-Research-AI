"""Configuration status. A saved API key is never shown."""

import platform

import streamlit as st

from core.config import ROOT, Settings, get_settings, save_api_key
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
        if st.button("Test connection") or st.session_state.pop("key_saved", False):
            _test_connection(settings)
        st.caption("The test uses no tokens. The key is never shown.")
        with st.expander("Replace the key"):
            _key_form()
    else:
        st.info("No API key set. The AI Research Assistant needs one.")
        st.markdown(
            "1. Create a key in the [Claude Console](https://platform.claude.com/). "
            "API use is billed there, separately from a Claude subscription.\n"
            "2. Paste it here and press **Save key**."
        )
        _key_form()

    st.header("Appearance")
    st.write("Choose light or dark from the menu at the top right, under Settings.")

    st.header("System")
    st.markdown(
        f"- Python: {platform.python_version()}\n"
        f"- Streamlit: {st.__version__}\n"
        f"- Project folder: `{ROOT}`\n"
        f"- Database: `{settings.database_path}`"
    )


def _key_form() -> None:
    with st.form("key_form", clear_on_submit=True):
        # A new widget after each save, so that the saved key does not stay in the box.
        saves = st.session_state.get("key_saves", 0)
        key = st.text_input("Claude API key", type="password", placeholder="sk-ant-...",
                            key=f"api_key_{saves}")
        submitted = st.form_submit_button("Save key", type="primary")
    st.caption("The key is saved in the file .env on this computer, which Git ignores. It is sent "
               "only to Anthropic.")
    if submitted:
        try:
            save_api_key(key)
        except ValueError as error:
            st.error(str(error))
        except OSError:
            st.error("The file .env could not be written.")
        else:
            st.session_state["key_saved"] = True
            st.session_state["key_saves"] = saves + 1
            st.rerun()


def _test_connection(settings: Settings) -> None:
    try:
        with st.spinner("Connecting..."):
            name = get_provider(settings).check()
    except LLMError as error:
        st.error(str(error))
    else:
        st.success(f"Connected. {name} is available.")
