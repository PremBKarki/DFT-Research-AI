"""Read text from PDF papers and books, and check quotations against it."""

import re
import unicodedata

import pymupdf

MAX_BYTES = 50 * 1024 * 1024
MAX_PAGES = 100
MAX_BOOK_BYTES = 200 * 1024 * 1024  # also the upload limit of Streamlit
MAX_BOOK_PAGES = 3000


class PdfError(Exception):
    """A problem with a PDF, in words that can be shown to the user."""


def read_pages(
    content: bytes, max_pages: int = MAX_PAGES, max_bytes: int = MAX_BYTES
) -> list[str]:
    """Return the text of each page. The file is only read, never executed."""
    if not content.startswith(b"%PDF-"):
        raise PdfError("This file is not a PDF.")
    if len(content) > max_bytes:
        raise PdfError(f"The PDF is larger than {max_bytes // 1024**2} MB.")
    try:
        with pymupdf.open(stream=content, filetype="pdf") as document:
            if document.needs_pass:
                raise PdfError("The PDF is protected by a password.")
            if len(document) > max_pages:
                raise PdfError(f"The PDF has more than {max_pages} pages.")
            pages = [page.get_text() for page in document]
    except (RuntimeError, ValueError) as error:
        raise PdfError("The PDF is damaged and could not be read.") from error
    if sum(len(page.strip()) for page in pages) < 200:
        raise PdfError("Almost no text was found. The PDF may be a scanned image.")
    return pages


def quote_is_on_page(quote: str, pages: list[str], number: int) -> bool:
    """Check that a quotation appears on a page (counted from 1).

    Spaces, line breaks and capital letters are ignored. Minus signs are not, because
    they change a value. A quotation may continue on the next page.
    """
    wanted = _simplify(quote)
    if len(wanted) < 5 or not 1 <= number <= len(pages):
        return False
    return wanted in _simplify("\n".join(pages[number - 1 : number + 1]))


def value_is_in_quote(value: str, quote: str) -> bool:
    """Check that a value appears in a quotation as a whole number, not part of one."""
    wanted = _simplify(value)
    pattern = rf"(?<![\d.-]){re.escape(wanted)}(?!\d|\.\d)"
    if wanted.startswith("-"):
        pattern = rf"{re.escape(wanted)}(?!\d|\.\d)"
    return bool(wanted) and re.search(pattern, _simplify(quote)) is not None


def _simplify(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"[\u2010-\u2015\u2212]", "-", text)
    text = re.sub(r"(?<=[a-z])-\s*\n\s*(?=[a-z])", "", text)  # word split over lines
    return re.sub(r"\s+", "", text.replace("\u00ad", ""))
