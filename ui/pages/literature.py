"""Search for papers and keep a list of references."""

import streamlit as st

from core.config import get_settings
from database import library
from tools import literature_search, references
from tools.web import ServiceError
from ui.components import escape, storage_errors


@storage_errors
def render() -> None:
    st.title("Literature Search")
    search_tab, saved_tab = st.tabs(["Search", "Saved papers"])
    with search_tab:
        _search()
    with saved_tab:
        _saved()


def _search() -> None:
    settings = get_settings()
    with st.form("literature_form"):
        query = st.text_input("Topic", placeholder="e.g. Sc2C MXene magnetic properties")
        submitted = st.form_submit_button("Search", type="primary")
    if submitted and query.strip():
        st.session_state.pop("papers", None)
        try:
            with st.spinner("Searching..."):
                st.session_state["papers"] = literature_search.search(
                    query.strip(), settings.openalex_api_key
                )
        except ServiceError as error:
            st.error(str(error))
    if "papers" not in st.session_state:
        return

    service, papers = st.session_state["papers"]
    st.caption(f"{len(papers)} most relevant results from {service}.")
    if service == "Crossref":
        st.caption("OpenAlex was unavailable. Crossref does not mark retracted papers here.")
    saved = {row["url"] for row in library.references(settings.database_path)}
    for number, paper in enumerate(papers):
        with st.container(border=True):
            st.markdown(f"**[{escape(paper.title)}](<{paper.url}>)**")
            if paper.retracted:
                st.error("This paper has been retracted.")
            st.write(escape(paper.authors) or "Authors not listed")
            details = [str(paper.year or "Year unknown"), escape(paper.venue)]
            if paper.citations is not None:
                details.append(f"cited {paper.citations} times")
            st.caption(", ".join(filter(None, details)))
            if paper.abstract:
                with st.expander("Abstract"):
                    st.write(escape(paper.abstract))
            if paper.url in saved:
                st.caption("Saved")
            elif st.button("Save", key=f"save_{number}"):
                _save(settings.database_path, paper)


def _save(path, paper) -> None:
    try:
        with st.spinner("Getting BibTeX..."):
            bibtex = literature_search.bibtex(paper.doi)
    except ServiceError as error:
        bibtex = ""
        st.toast(f"Saved without BibTeX. {error}")
    library.save_reference(path, paper, bibtex)
    st.rerun()


def _saved() -> None:
    papers = library.references(get_settings().database_path)
    if not papers:
        st.info("No saved papers yet. Search for papers and save the ones you need.")
        return
    st.dataframe(
        papers,
        hide_index=True,
        column_order=["title", "authors", "year", "venue", "url"],
        column_config={
            "title": "Title",
            "authors": "Authors",
            "year": st.column_config.NumberColumn("Year", format="%d"),
            "venue": "Journal",
            "url": st.column_config.LinkColumn("Link"),
        },
    )
    entries = references.unique_keys(
        [p["bibtex"] for p in reversed(papers) if p["bibtex"]]  # oldest first: keys stay the same
    )
    if entries:
        st.download_button(
            "Download BibTeX", "\n\n".join(map(references.clean, entries)) + "\n", "references.bib"
        )
    missing = len(papers) - len(entries)
    if missing:
        st.caption(f"{missing} saved without BibTeX.")
