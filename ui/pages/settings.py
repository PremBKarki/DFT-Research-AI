"""Configuration status. A saved API key is never shown."""

import platform
from dataclasses import replace
from datetime import date

import streamlit as st

from core.config import ROOT, Settings, get_settings, save_api_key
from core.llm import LLMError, get_provider
from database import backup
from ui.components import choose_ai


def render() -> None:
    settings = get_settings()
    st.title("Settings")

    if settings.demo:
        st.info("This is the online demo. AI answers are switched off, and your data is deleted "
                "when you leave. Install the app on your own computer for real work.")
        return

    st.header("AI")
    choose_ai("settings")
    st.caption("You can also switch wherever the app offers AI answers.")
    free, paid = st.tabs(["Set up free AI", "Set up Claude"])
    with free:
        _ollama(replace(settings, llm_provider="ollama"))
    with paid:
        _claude(replace(settings, llm_provider="claude"))

    _backup(settings)

    st.header("Appearance")
    st.write("Choose light or dark from the menu at the top right, under Settings.")

    st.header("System")
    st.markdown(
        f"- Python: {platform.python_version()}\n"
        f"- Streamlit: {st.__version__}\n"
        f"- Project folder: `{ROOT}`\n"
        f"- Database: `{settings.database_path}`"
    )


def _backup(settings: Settings) -> None:
    st.header("Backup")
    st.write("One ZIP file with your projects, conversations, saved results, manuscripts, papers and "
             "books. Keep it on another disk.")
    st.download_button(
        "Download backup (ZIP)", lambda: backup.create(settings.database_path),
        f"dft_research_backup_{date.today():%Y-%m-%d}.zip", on_click="ignore",
    )
    st.caption(f"Not included: your API keys (.env) and the folder "
               f"`{settings.database_path.parent / 'calculations'}`, which can be very large. Copy "
               "that folder yourself. To restore, see Back up and move in docs/USER_GUIDE.md.")


def _ollama(settings: Settings) -> None:
    st.write(f"Model: `{settings.ollama_model}`. No key and no cost, and your data stays on this "
             "computer.")
    st.markdown(
        "1. Install [Ollama](https://ollama.com/download) and start it.\n"
        "2. Press **Download model** once (about 2.5 GB for the standard model).\n"
        "3. Press **Test connection**."
    )
    left, right = st.columns(2)
    if left.button("Test connection", key="test_ollama"):
        _test_connection(settings)
    if right.button("Download model"):
        bar = st.progress(0.0, "Downloading. Keep this page open...")
        try:
            for share in get_provider(settings).download():
                bar.progress(share, f"Downloading: {share:.0%}. Keep this page open...")
        except LLMError as error:
            st.error(str(error))
        else:
            bar.empty()
            _test_connection(settings)
    st.warning("A small model makes more mistakes than Claude, above all with numbers and "
               "references. Check every statement. An answer can take some minutes.")


def _claude(settings: Settings) -> None:
    st.write(f"Model: `{settings.claude_model}`")
    if settings.has_api_key:
        st.write("An API key is set.")
        if st.button("Test connection", key="test_claude") or st.session_state.pop("key_saved", False):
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
