"""The online demo: open to everyone, a separate workspace for each visitor, and no AI.

It holds only public example files. Do not use this file to put real research data online.
"""

import gzip
import shutil
import tempfile
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import streamlit as st

from core.config import AUTHOR, ROOT, Settings, get_settings, use_settings
from database import db

EXAMPLES = ROOT / "demo" / "examples"
SOURCE = "https://github.com/PremBKarki/DFT-Research-AI"
NOTICE = f"""\
- **Do not enter or upload personal data**, confidential data or licensed files.
- Files and entries are kept in a temporary folder on a server of Streamlit (Snowflake) in the
  United States and deleted when you leave or reload. The app itself has no accounts and no
  advertising. Streamlit collects its own usage data:
  [privacy notice](https://streamlit.io/privacy-policy).
- Search words are sent to the literature and materials services named on the search pages.
- The microphone in Materials Toolkit is used only after you press it. This app receives the recognised text,
  not the sound. Your browser can send the sound to its own service (Google, Microsoft or Apple).
- Free, for research and teaching, **without any warranty**. Check every result against the original
  program before you publish it.
- Author: {AUTHOR}. [Source code]({SOURCE}) under the MIT licence. Questions, problems and privacy requests:
  [issues]({SOURCE}/issues) (public, so without personal data).
- Independent project, not affiliated with or approved by VASP Software GmbH or the developers of the
  other programs named here.
"""


def start() -> None:
    """Give the visitor an own workspace."""
    use_settings(None)
    visitor = st.session_state.setdefault("demo_visitor", uuid4().hex)
    use_settings(_visitor_settings(Path(_folder(visitor).name)))
    st.warning("**Online demo.** The examples are public test files, not research results. Your data "
               "is deleted when you leave or reload. Do not upload POTCAR files or unpublished data. "
               "AI answers are switched off.")
    with st.expander("Privacy, licence and source code"):
        st.markdown(NOTICE)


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
