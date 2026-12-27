"""The online demo: a password, a separate workspace for each visitor, and no AI.

A shared password is not a user account. It keeps strangers out of a demo that holds only public
example files. Do not use this file to put real research data online.
"""

import gzip
import hmac
import shutil
import tempfile
import threading
import time
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import streamlit as st

from core.config import APP_NAME, ROOT, Settings, get_settings, use_settings
from database import db

EXAMPLES = ROOT / "demo" / "examples"
MIN_PASSWORD = 12  # characters
_wrong_password = threading.Lock()


def start() -> None:
    """Stop here until the password is right, then give the visitor an own workspace."""
    use_settings(None)
    if not st.session_state.get("demo_open"):
        _login()
        st.stop()
    visitor = st.session_state.setdefault("demo_visitor", uuid4().hex)
    use_settings(_visitor_settings(Path(_folder(visitor).name)))
    st.warning("**Online demo.** The examples are public test files, not research results. Your data "
               "is deleted when you leave or reload. Do not upload POTCAR files or unpublished data. "
               "AI answers are switched off.")


def _password() -> tuple[str, str]:
    """Return the password, or "" and what the owner must correct. Never shows any secret."""
    try:
        secrets = st.secrets.to_dict()
    except FileNotFoundError:  # Streamlit also raises this when the text is not valid
        return "", ("The app's secrets are empty or have a typing mistake. Check that the password has "
                    "a straight quote (\") on both sides.")
    if "demo_password" not in secrets:
        if any(isinstance(value, dict) and "demo_password" in value for value in secrets.values()):
            return "", ("demo_password is below a heading in square brackets. Remove that heading "
                        "from the app's secrets.")
        return "", ("The app's secrets have no entry with the exact name demo_password. Check the "
                    "spelling, and that the change was saved.")
    password = str(secrets["demo_password"])
    if len(password) < MIN_PASSWORD:
        return "", (f"demo_password was found, but it is too short. It needs at least {MIN_PASSWORD} "
                    "characters between the quotes.")
    return password, ""


def _login() -> None:
    st.title(APP_NAME)
    st.write("This is a demo with public example files. Enter the password you were given.")
    password, problem = _password()
    if problem:
        st.error(f"The demo is not set up yet. {problem}")
        return
    with st.form("demo_login"):
        typed = st.text_input("Password", type="password")
        entered = st.form_submit_button("Open the demo", type="primary")
    if not entered:
        return
    if hmac.compare_digest(typed.encode(), password.encode()):
        st.session_state["demo_open"] = True
        st.rerun()
    with _wrong_password:  # one wrong attempt per second for all visitors together
        time.sleep(1)
    st.error("The password is not correct.")


@st.cache_resource(show_spinner="Preparing the examples...")
def _template() -> tempfile.TemporaryDirectory:
    """Unpack the examples once. Visitors get copies."""
    folder = tempfile.TemporaryDirectory(prefix="dft_demo_", ignore_cleanup_errors=True)
    data = Path(folder.name)
    for packed in EXAMPLES.glob("*/*.gz"):
        target = data / "calculations" / packed.parent.name / packed.stem
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(gzip.decompress(packed.read_bytes()))
    db.add_project(data / "demo.db", "Example project", "Si", "Active",
                   "Open Electronic Properties and choose Si_bands.")
    return folder


# Streamlit calls on_release when the visitor closes or reloads the page.
@st.cache_resource(scope="session", show_spinner=False, on_release=lambda f: f.cleanup())
def _folder(visitor: str) -> tempfile.TemporaryDirectory:
    """Return the folder of one visitor. The random name keeps visitors apart."""
    folder = tempfile.TemporaryDirectory(prefix="dft_visitor_", ignore_cleanup_errors=True)
    shutil.copytree(_template().name, folder.name, dirs_exist_ok=True)
    return folder


def _visitor_settings(data: Path) -> Settings:
    """Return settings that point to this folder."""
    # Keys are removed, so that a visitor can never spend the owner's credit.
    return replace(get_settings(), database_path=data / "demo.db", exports_path=data / "exports",
                   anthropic_api_key="", openalex_api_key="", demo=True)
