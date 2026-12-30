"""Books, the user's own book PDFs, and links to research websites."""

from pathlib import Path

import streamlit as st

from core.config import get_settings
from core.resources import BOOKS, DFT_PAPERS, READING_ORDER, TOP_DFT_BOOKS, WEBSITES, google_books
from database import books, results
from tools.pdf_reader import MAX_BOOK_BYTES, MAX_BOOK_PAGES, PdfError, read_pages
from ui.components import ask_agent, escape, storage_errors


@storage_errors
def render() -> None:
    st.title("Research Resources")
    books_tab, uploads_tab, websites_tab = st.tabs(["Books", "My book PDFs", "Websites"])
    with books_tab:
        _book_list()
    with uploads_tab:
        _upload()
        saved = books.load(get_settings().database_path)
        if saved:
            _use(saved)
        else:
            st.info("No books uploaded yet.")
    with websites_tab:
        st.write("Links open in your browser.")
        for section, sites in WEBSITES.items():
            st.header(section)
            st.markdown("\n".join(f"- [{name}]({url}): {use}" for name, url, use in sites))


def _book_list() -> None:
    words = st.text_input("Search Google Books", placeholder="For example: phonons in 2D materials")
    st.link_button(
        "Search in Google", google_books(words.strip() or "density functional theory"),
        icon=":material/search:", disabled=not words.strip(),
    )
    st.caption(
        "**Free** books can be read at the author's or publisher's website. The others open the "
        "publisher's page or a Google Books search, where you can find a preview, a shop or a library."
    )
    st.header("Top 15 books for DFT")
    st.caption("A personal selection for DFT and materials research, most useful first. Not an official ranking.")
    st.markdown("\n".join(
        f"{number}. [{title}]({url or google_books(f'{title} {author}')}), {author} ({edition}): {use}"
        + (" **(free)**" if free else "")
        for number, (title, author, edition, use, url, free) in enumerate(TOP_DFT_BOOKS, start=1)
    ))
    st.subheader("Where to start")
    st.write("Reading order for research on MXenes and other materials with VASP:")
    st.markdown("\n".join(
        f"{number}. {TOP_DFT_BOOKS[place - 1][1]}, *{TOP_DFT_BOOKS[place - 1][0]}*: {use}"
        for number, (place, use) in enumerate(READING_ORDER, start=1)
    ))
    st.subheader("Original papers")
    st.write("Books are not enough for research. Read these papers too, and cite the ones whose method you use.")
    st.markdown("\n".join(
        f"- [{authors}, {journal}](https://doi.org/{doi}): {use}"
        for authors, journal, use, doi in DFT_PAPERS
    ))
    for subject, entries in BOOKS.items():
        st.header(subject)
        st.markdown("\n".join(
            f"- [{title}]({url or google_books(f'{title} {author}')}), {author}: {use}"
            + (" **(free)**" if url else "")
            for title, author, use, url in entries
        ))


def _upload() -> None:
    if st.session_state.pop("book_saved", False):
        st.success("The book was saved.")
    upload = st.file_uploader("Book PDF", type="pdf", key="book_file")
    st.caption(
        f"Up to {MAX_BOOK_BYTES // 1024**2} MB and {MAX_BOOK_PAGES} pages. Nothing is sent to the AI "
        "until you press Ask. Scanned pages without text cannot be searched. Upload only books that you may use."
    )
    if upload is None:
        return
    title = st.text_input("Title", value=Path(upload.name).stem, key=f"title_{upload.file_id}")
    subject = st.selectbox("Subject", [*BOOKS, "Other"])
    if not st.button("Save book", type="primary"):
        return
    content = upload.getvalue()
    try:
        with st.spinner("Reading the book. A long one can take a minute..."):
            pages = read_pages(content, MAX_BOOK_PAGES, MAX_BOOK_BYTES)
            new = books.save(get_settings().database_path, content, title, subject, pages)
    except (PdfError, ValueError) as error:
        st.error(str(error))
        return
    if not new:
        st.info("This book was already saved.")
        return
    st.session_state["book_saved"] = True
    st.rerun()


def _use(saved: dict[int, dict]) -> None:
    path = get_settings().database_path
    st.header("Saved books")
    st.dataframe(
        list(saved.values()), hide_index=True,
        column_order=["title", "subject", "pages", "created_at"],
        column_config={"title": "Title", "subject": "Subject", "pages": "Pages",
                       "created_at": "Added"},
    )
    st.header("Analyze results with your books")
    st.write("Find the pages that help to understand a result. This search works without AI.")
    known = {result.id: result for result in results.load(path)}
    with st.form("book_search"):
        chosen = st.multiselect(
            "Your results (optional)", known,
            format_func=lambda number: f"{known[number].material}: {known[number].property} = "
                                       f"{known[number].shown}, {known[number].source}",
            help="Results that you added to Material Comparison",
        )
        question = st.text_input(
            "Question or keywords", placeholder="Why does PBE underestimate the band gap?"
        )
        # Without a choice, all books are searched, also those added later.
        only = st.multiselect(
            "Only in these books (optional)", saved, format_func=lambda key: saved[key]["title"]
        )
        searched = st.form_submit_button("Find pages", type="primary")
    if searched:
        st.session_state.pop("book_pages", None)
        picked = [known[number] for number in chosen]
        words = " ".join([question, *(result.property for result in picked)])
        if not words.strip():
            st.error("Enter a question or choose a result.")
            return
        facts = [
            {name: getattr(result, name)
             for name in ("material", "property", "shown", "source", "method", "reference", "note")}
            for result in picked
        ]
        pages = books.search(path, words, only or list(saved))
        st.session_state["book_pages"] = (question.strip(), facts, pages)
    if "book_pages" in st.session_state:
        _show_pages(*st.session_state["book_pages"])


def _show_pages(question: str, facts: list[dict], pages: list[dict]) -> None:
    if not pages:
        st.info("No page contains these words. Try other keywords, in the language of the book.")
        return
    st.subheader("Pages found")
    st.caption("Best match first. Numbers count the pages of the PDF, not the printed ones.")
    for number, page in enumerate(pages, start=1):
        with st.expander(f"[{number}] {escape(page['book'])}, PDF page {page['page']}"):
            st.text(page["text"])
    ask_agent(
        "literature_agent",
        {"results": facts,
         "book_pages": [{"number": n, **page} for n, page in enumerate(pages, start=1)]},
        question or "What do these books say about my results?",
        name="books",
        task="explain_with_books",
    )
