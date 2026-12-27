"""Uploaded books and the search in their text."""

import hashlib
import re
from pathlib import Path

from database.db import connect

# Words of a question that say nothing about its subject.
_COMMON = set(
    "a about an and are as at be because by can could do does for from has have how i if in is it "
    "its me mean means my of on or result results should show than that the their these this to "
    "value was were what when which why will with would you".split()
)


def save(path: Path, content: bytes, title: str, subject: str, pages: list[str]) -> bool:
    """Save a book's PDF and text. Returns False if this file was already saved."""
    title = title.strip()
    if not title:
        raise ValueError("Please enter the title of the book.")
    # The name comes from the content, so nothing is overwritten.
    file = path.parent / "books" / f"{hashlib.sha256(content).hexdigest()[:16]}.pdf"
    with connect(path) as db:
        if db.execute("SELECT 1 FROM books WHERE file = ?", (file.name,)).fetchone():
            return False
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)
        number = db.execute(
            "INSERT INTO books (file, title, subject, pages) VALUES (?, ?, ?, ?)",
            (file.name, title, subject, len(pages)),
        ).lastrowid
        db.executemany(
            "INSERT INTO book_pages (text, book, page) VALUES (?, ?, ?)",
            [(text, number, page) for page, text in enumerate(pages, start=1) if text.strip()],
        )
    return True


def load(path: Path) -> dict[int, dict]:
    """Return books by id, newest first."""
    with connect(path) as db:
        return {row["id"]: dict(row) for row in db.execute("SELECT * FROM books ORDER BY id DESC")}


def search(path: Path, words: str, chosen: list[int], limit: int = 8) -> list[dict]:
    """Return the pages that fit the words best, with book title and PDF page number."""
    terms = [w for w in re.findall(r"\w+", words.lower()) if w not in _COMMON]
    if not terms or not chosen:
        return []
    # Quotation marks make FTS5 read each word as text, never as a search operator.
    query = " OR ".join(f'"{term}"' for term in dict.fromkeys(terms))
    marks = ", ".join("?" * len(chosen))
    with connect(path) as db:
        rows = db.execute(
            "SELECT books.title AS book, page, text FROM book_pages"
            " JOIN books ON books.id = book_pages.book"
            f" WHERE book_pages MATCH ? AND book IN ({marks}) ORDER BY rank LIMIT ?",
            (query, *chosen, limit),
        )
        return [dict(row) for row in rows]
