"""Start the app with:  python -m streamlit run app.py"""

import streamlit as st

from core.config import APP_NAME, get_settings, setup_logging
from ui.sidebar import SECTIONS

st.set_page_config(page_title=APP_NAME, page_icon=":material/science:", layout="wide")
setup_logging(get_settings().log_level)

navigation = st.navigation(
    {
        section: [
            st.Page(
                page.render,
                title=page.title,
                icon=f":material/{page.icon}:",
                url_path=page.slug,
                default=page.title == "Dashboard",
            )
            for page in pages
        ]
        for section, pages in SECTIONS.items()
    },
    expanded=True,
)
navigation.run()
