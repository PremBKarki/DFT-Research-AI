"""Uploaded books: storage, search and the Research Resources page."""

import json

import pytest

from core.resources import google_books
from database import books, results
from tests.test_literature import _open, _press
from tests.test_tools import make_pdf
from tools.material_comparison import THEORY, Result
from tools.pdf_reader import PdfError, read_pages

GAP = "The PBE functional underestimates band gaps of semiconductors. " * 5
PHONON = "Imaginary phonon frequencies show a dynamical instability. " * 5


def _add(database, title="Solids", pages=(GAP, PHONON), content=b"1"):
    return books.save(database, content, title, "Other", list(pages))


def _result():
    values = {"material": "Sc2C", "property": "Band gap", "value": 1.8, "shown": "1.8 eV",
              "source": THEORY, "method": "PBE", "reference": "x", "form": "Layer", "note": ""}
    return Result(**values)


def test_book_is_saved_once_with_its_pdf(database):
    assert _add(database)
    assert not _add(database)
    [book] = books.load(database).values()
    assert (book["title"], book["pages"]) == ("Solids", 2)
    assert (database.parent / "books" / book["file"]).read_bytes() == b"1"
    with pytest.raises(ValueError, match="title"):
        _add(database, title=" ", content=b"2")


def test_search_finds_the_page_in_the_chosen_book(database):
    _add(database)
    _add(database, "Other book", (PHONON,), b"2")
    [page] = books.search(database, "Why is the band gap too small?", [1, 2])
    assert (page["book"], page["page"]) == ("Solids", 1)
    [page] = books.search(database, "phonons", [2])  # other word form
    assert (page["book"], page["page"]) == ("Other book", 1)
    assert books.search(database, "phonons", []) == []


@pytest.mark.parametrize("words", ["", "what is the", '"', "NEAR( * :", 'x" OR "', "text:", "-"])
def test_any_words_are_safe_to_search(database, words):
    _add(database)
    assert books.search(database, words, [1]) == []


def test_books_may_be_longer_than_papers():
    content = make_pdf(*[GAP] * 101)
    with pytest.raises(PdfError, match="100 pages"):
        read_pages(content)
    assert len(read_pages(content, max_pages=200)) == 101


def test_google_search_address():
    assert google_books("band & gap") == "https://www.google.com/search?tbm=bks&q=band+%26+gap"


def test_book_upload_on_the_page(database):
    app = _open("resources")
    assert not app.exception
    assert "No books" in app.info[0].value
    app.file_uploader[0].upload("Solids.pdf", make_pdf(GAP, PHONON), "application/pdf").run()
    app = _press(app, "Save book")
    assert not app.exception
    assert "saved" in app.success[0].value
    [book] = books.load(database).values()
    assert (book["title"], book["pages"]) == ("Solids", 2)
    assert books.search(database, "phonons", [1])[0]["page"] == 2


def test_results_are_explained_with_book_pages(database, claude):
    _add(database)
    results.save(database, [_result()])
    app = _open("resources")
    assert "Enter a question" in _press(app, "Find pages").error[0].value
    app.multiselect[0].set_value([1])
    app = _press(app, "Find pages")
    assert not app.exception
    assert "PDF page 1" in app.expander[0].label
    assert claude.requests == []  # nothing is sent before Ask
    app = _press(app, "Ask")
    assert not app.exception
    [request] = claude.requests
    sent = json.dumps(request["body"])
    assert "1.8 eV" in sent and "underestimates band gaps" in sent
    assert "textbooks" in json.dumps(request["body"]["system"])
