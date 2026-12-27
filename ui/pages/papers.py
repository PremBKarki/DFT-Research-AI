"""Analyze PDF papers with the Literature Agent and compare them."""

import hashlib
import json

import streamlit as st

from core.agent_manager import load_agent
from core.config import get_settings
from core.llm import LLMError, get_provider
from database import library
from tools.pdf_reader import MAX_PAGES, PdfError, read_pages
from ui.components import choose_ai, escape, storage_errors


@storage_errors
def render() -> None:
    st.title("Research Paper Analyzer")
    st.write("Extract methods and results from papers, then compare papers.")
    choose_ai("papers")
    settings = get_settings()
    try:
        provider = get_provider(settings)
    except LLMError as error:
        provider = None
        st.info(f"{error} See Settings for the steps to set this up.")

    analyze_tab, compare_tab = st.tabs(["Papers", "Compare"])
    with analyze_tab:
        if provider:
            _upload(settings, provider)
        saved = library.analyses(settings.database_path)
        if saved:
            _show_saved(saved)
        else:
            st.info("No papers analyzed yet.")
    with compare_tab:
        _compare(provider, saved)


def _label(row: dict) -> str:
    return f"{row['data']['title']} ({row['data']['year'] or 'year unknown'}), #{row['id']}"


def _upload(settings, provider) -> None:
    upload = st.file_uploader("PDF paper", type="pdf")
    st.caption(
        ("The free AI on this computer can read only short papers, up to about 10 pages, and "
         "needs several minutes. " if settings.local_ai else
         f"Up to {MAX_PAGES} pages. Analysis sends the paper's text to the AI provider and uses "
         "paid credit. ") + "Figures and scanned pages are not read."
    )
    if upload is None:
        return
    content = upload.getvalue()
    try:
        pages = read_pages(content)
    except PdfError as error:
        st.error(str(error))
        return
    st.write(f"{len(pages)} pages, roughly {sum(map(len, pages)) // 3500 + 1},000 tokens.")
    if not st.button("Analyze paper", type="primary"):
        return
    try:
        with st.spinner("Reading the paper. This can take a few minutes..."):
            data, info = load_agent("literature_agent").analyze(provider, pages)
    except LLMError as error:
        st.error(str(error))
        return
    # Keep the original PDF. Its name comes from its content, so nothing is overwritten.
    folder = settings.database_path.parent / "papers"
    folder.mkdir(exist_ok=True)
    file = folder / f"{hashlib.sha256(content).hexdigest()[:16]}.pdf"
    if not file.exists():
        file.write_bytes(content)
    number = library.save_analysis(settings.database_path, file.name, data, info)
    st.session_state["open_analysis"] = number
    st.rerun()


def _show_saved(saved: dict[int, dict]) -> None:
    if "open_analysis" in st.session_state:
        st.session_state["analysis"] = st.session_state.pop("open_analysis")
    number = st.selectbox(
        "Analyzed papers", saved, format_func=lambda key: _label(saved[key]), key="analysis"
    )
    row = saved[number]
    data = row["data"]
    st.header(escape(data["title"]))
    st.write(escape(", ".join(data["authors"])))
    st.caption(
        f"Analyzed {row['created_at']} by {row['model']}. PDF: papers/{row['file']} in the data folder"
    )
    groups = ("results", "methods", "conclusions", "open_questions")
    unchecked = sum(not item["checked"] for group in groups for item in data[group])
    if unchecked:
        st.warning(
            f"{unchecked} items could not be confirmed in the PDF text. Check them by hand."
        )
    names = ("Results", "Methods", "Conclusions", "Open questions stated by the authors")
    for group, name in zip(groups, names, strict=True):
        st.subheader(name)
        if data[group]:
            _table(data[group])
        else:
            st.write("None found.")
    st.caption(
        "Confirmed means the quotation, and for results the value, was found on that page. "
        "It does not prove that the interpretation is right."
    )


def _table(items: list[dict]) -> None:
    st.dataframe(
        items,
        hide_index=True,
        column_order=[
            "checked", "material", "property", "value", "unit", "method", "text", "page", "quote",
        ],
        column_config={
            "checked": "Confirmed",
            "material": "Material",
            "property": "Property",
            "value": "Value",
            "unit": "Unit",
            "method": "Method",
            "text": st.column_config.TextColumn("Summary", width="large"),
            "page": "PDF page",
            "quote": st.column_config.TextColumn("Quotation", width="large"),
        },
    )


def _compare(provider, saved: dict[int, dict]) -> None:
    if len(saved) < 2:
        st.info("Analyze at least two papers to compare them.")
        return
    chosen = st.multiselect(
        "Papers to compare", saved, format_func=lambda key: _label(saved[key])
    )
    if provider and st.button("Compare", disabled=len(chosen) < 2):
        papers = [saved[key]["data"] for key in chosen]
        try:
            with st.spinner("Comparing..."):
                text = load_agent("literature_agent").compare(
                    provider, json.dumps(papers, ensure_ascii=False)
                )
        except LLMError as error:
            st.error(str(error))
            return
        st.session_state["comparison"] = text
    if text := st.session_state.get("comparison"):
        st.markdown(text)
        st.download_button("Download comparison", text, "comparison.md")
        st.caption("Written by AI from the extracted data. Not saved: download to keep it.")
