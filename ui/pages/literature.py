"""Search for papers and keep a list of references."""

import streamlit as st

from core.config import get_settings
from core.search_engines import ENGINES, LEFT_OUT, address
from database import library
from tools import deep_search, literature_search, reference_check, references
from tools.web import ServiceError
from ui.components import ask_agent, escape, storage_errors

STEP = 25  # papers shown at a time


@storage_errors
def render() -> None:
    st.title("Literature Search")
    search_tab, deep_tab, check_tab, saved_tab = st.tabs(
        ["Search", "Deep search", "Check references", "Saved papers"])
    with search_tab:
        _search()
    with deep_tab:
        _deep_search()
    with check_tab:
        _check()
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
    _show_papers(papers, "save")


def _show_papers(papers, key: str, numbered: bool = False) -> None:
    path = get_settings().database_path
    saved = {row["url"] for row in library.references(path)}
    for number, paper in enumerate(papers):
        with st.container(border=True):
            title = escape(paper.title)
            link = f"[{title}](<{paper.url}>)" if paper.url else title
            st.markdown(f"**{f'{number + 1}. ' if numbered else ''}{link}**")
            if paper.retracted:
                st.error("This paper has been retracted.")
            st.write(escape(paper.authors) or "Authors not listed")
            details = [str(paper.year or "Year unknown"), escape(paper.venue)]
            if paper.citations is not None:
                details.append(f"cited {paper.citations} times")
            st.caption(", ".join(filter(None, details)))
            if paper.sources:
                st.caption(f"Found in {', '.join(paper.sources)}")
            if paper.abstract:
                with st.expander("Abstract"):
                    st.write(escape(paper.abstract))
            if paper.url in saved:
                st.caption("Saved")
            elif paper.url and st.button("Save", key=f"{key}_{number}"):
                _save(path, paper)


def _deep_search() -> None:
    st.write(
        f"Search {len(deep_search.PAPERS)} paper databases and {len(deep_search.BOOKS)} library "
        "catalogues at once, then continue in other search engines with one click."
    )
    with st.form("deep_form"):
        query = st.text_input("Keywords", placeholder="e.g. MXene magnetism DFT")
        submitted = st.form_submit_button("Search everywhere", type="primary")
    st.caption("A few keywords work better than a full sentence.")
    if submitted:
        st.session_state.pop("deep", None)
        st.session_state["deep_shown"] = STEP
        try:
            with st.spinner("Searching all databases. This takes up to half a minute..."):
                result = deep_search.search(query, get_settings().openalex_api_key)
        except ValueError as error:
            st.error(str(error))
            return
        st.session_state["deep"] = (query.strip(), result)
    if "deep" not in st.session_state:
        return
    query, result = st.session_state["deep"]
    failed = [status.service for status in result.status if status.problem]
    if failed:
        st.warning(f"No answer from: {', '.join(failed)}. The results are incomplete. "
                   "See Databases for the reason.")
    papers_tab, books_tab, engines_tab, status_tab = st.tabs([
        f"Papers ({len(result.papers)})", f"Books ({len(result.books)})",
        "Other search engines", "Databases",
    ])
    with papers_tab:
        _deep_papers(query, result.papers)
    with books_tab:
        _deep_books(result.books)
    with engines_tab:
        _engines(query)
    with status_tab:
        st.dataframe(
            [{"Database": s.service, "Results": None if s.problem else s.found,
              "Problem": s.problem} for s in result.status],
            hide_index=True,
        )
        st.caption(f"The app reads at most {literature_search.RESULTS} results of each database.")


def _deep_papers(query: str, papers) -> None:
    if not papers:
        st.info("No papers found. Try fewer or other keywords.")
        return
    st.caption("The same paper from several databases is shown once. Papers that several databases "
               "rank high come first. Only OpenAlex reports retracted papers. Data: Semantic Scholar "
               "(semanticscholar.org), arXiv, OpenAlex, Crossref and the other services under "
               "Databases.")
    shown = st.session_state["deep_shown"]
    _show_papers(papers[:shown], "deep_save", numbered=True)
    if shown < len(papers) and st.button("Show more"):
        st.session_state["deep_shown"] += STEP
        st.rerun()
    # The free AI on this computer can only read short texts.
    count, letters = (10, 1000) if get_settings().local_ai else (STEP, 1500)
    ask_agent(
        "literature_agent",
        {"search": query, "papers": [
            {"number": number, "title": paper.title, "authors": paper.authors[:200],
             "year": paper.year, "journal": paper.venue, "abstract": paper.abstract[:letters] or None}
            for number, paper in enumerate(papers[:count], start=1)
        ]},
        f"Summarize what these papers report about {query}, and name possible gaps.",
        name="deep",
    )


def _deep_books(books) -> None:
    if not books:
        st.info("No books found. Try fewer or other keywords.")
        return
    st.dataframe(
        [{"Title": b.title, "Authors": b.authors, "Year": b.year, "Library": b.source,
          "Online": b.online, "Link": b.url or None} for b in books],
        hide_index=True,
        column_config={
            "Title": st.column_config.TextColumn(width="large"),
            "Online": st.column_config.CheckboxColumn(help="Can be read or borrowed online"),
            "Link": st.column_config.LinkColumn(display_text="Open"),
        },
    )


def _engines(query: str) -> None:
    st.write("These websites do not let programs read their results. Each link opens the website, "
             "in most cases with your keywords filled in.")
    for group, engines in ENGINES.items():
        st.markdown(f"**{group}**  \n" + " · ".join(
            f"[{name}](<{address(template, query)}>)" for name, template in engines
        ))
    st.caption(f"Not offered, because they were closed, unreachable or had a new owner in "
               f"December 2026: {', '.join(LEFT_OUT)}.")


def _check() -> None:
    st.write("Find references that do not exist or have wrong details, for example in a text that an AI wrote.")
    with st.form("check_form"):
        text = st.text_area("References", height=200, max_chars=40_000, placeholder=(
            "One reference per line, a numbered list, or BibTeX. For example:\n"
            "J. P. Perdew, K. Burke, and M. Ernzerhof, Phys. Rev. Lett. 77, 3865 (1996)."))
        submitted = st.form_submit_button("Check", type="primary")
    st.caption("The references are sent to doi.org and Crossref. No AI is used.")
    if submitted:
        st.session_state.pop("checked", None)
        items = reference_check.split(text)
        if not items:
            st.info("Enter at least one reference.")
            return
        if len(items) > reference_check.LIMIT:
            st.warning(f"Only the first {reference_check.LIMIT} of {len(items)} references are checked.")
            items = items[: reference_check.LIMIT]
        bar, results = st.progress(0.0, "Checking..."), []
        for result in reference_check.check(items):
            results.append(result)
            bar.progress(len(results) / len(items), f"Checked {len(results)} of {len(items)}")
        bar.empty()
        st.session_state["checked"] = results
    if "checked" not in st.session_state:
        return
    results = st.session_state["checked"]
    counts = [(status, sum(r.status == status for r in results)) for status in _MARKS]
    st.markdown(" · ".join(f"**{count}** {status.lower()}" for status, count in counts if count))
    for number, result in enumerate(results, 1):
        with st.container(border=True):
            st.markdown(f"{_MARKS[result.status]} **{number}. {result.status}**")
            st.write(escape(result.text[:600]))
            for note in result.notes:
                (st.error if "retracted" in note else st.write)(escape(note))
            if result.record:
                record = escape(str(result.record))
                doi = result.record.doi
                st.caption(f"Record: {record}" + (f" [Open](<https://doi.org/{doi}>)" if doi else ""))
            elif result.status == reference_check.NOT_FOUND:
                st.write(f"No record fits. [Search by hand](<{reference_check.scholar(result.text)}>)")
    st.caption("\"Not found\" is a reason to look by hand, not a proof that a reference is invented: Crossref misses "
               "many books, theses, reports and older papers. \"Found\" means that the publication exists, not that it "
               "supports your statement. Always open and read it.")


_MARKS = {
    reference_check.NOT_FOUND: ":material/help:", reference_check.PARTLY: ":material/difference:",
    reference_check.NOT_CHECKED: ":material/cloud_off:", reference_check.FOUND: ":material/check_circle:",
}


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
