"""Online demo for Streamlit Community Cloud. For your own work, start app.py instead."""

import sys
from pathlib import Path

ROOT = str(Path(__file__).resolve().parent.parent)
if ROOT not in sys.path:  # Streamlit only adds the folder of this file
    sys.path.insert(0, ROOT)

import streamlit as st  # noqa: E402

from core.config import APP_NAME, setup_logging  # noqa: E402
from ui import demo  # noqa: E402
from ui.sidebar import show_page  # noqa: E402

st.set_page_config(page_title=f"{APP_NAME} demo", page_icon=":material/science:", layout="wide")
setup_logging("INFO")
demo.start()
show_page()
