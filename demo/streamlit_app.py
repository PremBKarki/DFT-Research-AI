"""Online demo for Streamlit Community Cloud. For your own work, start app.py instead."""

import sys
from pathlib import Path
from threading import Lock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # Streamlit only adds the folder of this file
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

PACKAGES = ("agents", "core", "database", "tools", "ui")


@st.cache_resource(show_spinner=False)
def _lock() -> Lock:
    """Return one lock for all visitors."""
    return Lock()


def _code_version() -> int:
    """Return a number that changes when a code file changes."""
    files = [file for package in PACKAGES for file in sorted((ROOT / package).rglob("*.py"))]
    return hash(tuple((str(file), file.stat().st_mtime_ns, file.stat().st_size) for file in files))


def _forget_old_code() -> None:
    """After a push, let Python read the project again instead of using the old modules in memory.

    Streamlit does this only for the folder of this file, and only while somebody has the page open.
    """
    version = _code_version()
    config = sys.modules.get("core.config")
    if config and getattr(config, "code_version", version) != version:
        for name in [name for name in sys.modules if name.split(".")[0] in PACKAGES]:
            del sys.modules[name]
    import core.config

    core.config.code_version = version


# Everything is imported under the lock: a visitor must never get a mix of old and new modules,
# because the settings that keep visitors apart are stored in one of them.
with _lock():
    _forget_old_code()
    from core.config import APP_NAME, setup_logging
    from ui import demo
    from ui.sidebar import show_page

st.set_page_config(page_title=f"{APP_NAME} demo", page_icon=":material/science:", layout="wide")
setup_logging("INFO")
demo.start()
show_page()
