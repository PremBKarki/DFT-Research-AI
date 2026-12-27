"""Links to research websites."""

import streamlit as st

from core.resources import WEBSITES


def render() -> None:
    st.title("Research Resources")
    st.write("Links open in your browser.")
    for section, sites in WEBSITES.items():
        st.header(section)
        st.markdown("\n".join(f"- [{name}]({url}): {use}" for name, url, use in sites))
