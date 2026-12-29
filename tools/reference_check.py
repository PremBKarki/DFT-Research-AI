"""Check whether the references of a text exist, for example references that an AI wrote.

Each reference is compared with the records of doi.org and Crossref. The idea of such a check comes from
https://github.com/atomgptlab/hallucination_detector. This code is separate work with other rules.
"""

import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass
from urllib.parse import quote

from tools import references
from tools.web import ServiceError, fetch, fetch_json, plain_text

LIMIT = 30  # references in one check; Crossref needs about 10 seconds for each
FOUND, PARTLY, NOT_FOUND, NOT_CHECKED = "Found", "Differences", "Not found", "Not checked"

_DOI = re.compile(r"\b10\.\d{4,9}/[^\s\"<>{}]+", re.I)
_ARXIV = re.compile(r"arxiv[:\s./]*(?:abs/|pdf/)?(\d{4}\.\d{4,5}|[a-z-]+/\d{7})", re.I)
_YEAR = re.compile(r"(?<![\d./-])(?:19|20)\d\d(?![\d-])")
_NUMBERED = re.compile(r"^\s*(?:\[\d{1,3}\]|\(\d{1,3}\)|\d{1,3}[.)])\s+", re.M)
_FIELDS = "DOI,title,author,editor,issued,container-title,volume,page,article-number,updated-by"
_CSL = "application/vnd.citationstyles.csl+json"


@dataclass(frozen=True)
class Record:
    """What a service knows about a publication."""

    title: str
    families: tuple[str, ...]  # family names of the authors
    given: tuple[str, ...]
    year: int | None
    venue: str
    volume: str
    page: str  # first page or number of the article
    doi: str
    retracted: bool
    corrected: bool

    def __str__(self) -> str:
        authors = ", ".join(self.families[:3]) + (" et al." if len(self.families) > 3 else "")
        place = " ".join(filter(None, [self.venue, self.volume and f"{self.volume},", self.page]))
        return ". ".join(part.rstrip(".") for part in (authors, self.title, place) if part) + (f" ({self.year})" if self.year else "")


@dataclass(frozen=True)
class Result:
    text: str
    status: str
    record: Record | None
    notes: tuple[str, ...]


def split(text: str) -> list[str]:
    """Return the single references of a list or of a BibTeX file."""
    if starts := [m.start() for m in re.finditer(r"^\s*@(?!comment|string|preamble)\w+\s*\{", text, re.M | re.I)]:
        return [text[a:b].strip() for a, b in zip(starts, [*starts[1:], len(text)], strict=True)]
    if len(_NUMBERED.findall(text)) > 1 or _NUMBERED.match(text):
        parts = _NUMBERED.split(text)
    elif re.search(r"\S\s*\n\s*\n\s*\S", text):
        parts = re.split(r"\n\s*\n", text)
    else:
        parts = text.splitlines()
    return [part for part in (" ".join(p.split()) for p in parts) if len(re.findall(r"\w", part)) > 5]


def check(items: list[str]) -> Iterator[Result]:
    """Yield one result after the other, because the services are slow."""
    for item in items:
        try:
            yield _check(item)
        except ServiceError as error:  # no answer is not the same as "not found"
            yield Result(item, NOT_CHECKED, None, (str(error),))


def _check(item: str) -> Result:
    text = item
    if item.startswith("@"):
        values = references.fields(item)
        wanted = ("author", "title", "journal", "booktitle", "publisher", "volume", "pages", "year", "doi", "eprint")
        text = ". ".join(_plain(values[name]) for name in wanted if values.get(name))
        if values.get("eprint") and "arxiv" in item.lower():
            text += f" arXiv:{values['eprint']}"
    notes = []
    if doi := _doi(text):
        record = _by_doi(doi)
        if record is None:
            notes.append(f"The DOI {doi} does not exist.")
        else:
            same, differences = compare(text, record)
            if same:
                status = PARTLY if differences else FOUND
                return Result(item, status, record, (*differences, *_warnings(record)))
            if len(_words(text.replace(doi, ""))) < 3:  # only a DOI was given
                return Result(item, FOUND, record, _warnings(record))
            notes.append(f"The DOI {doi} belongs to another publication: {record}.")
    best = _best(text, _search({"query.bibliographic": text[:600], "rows": 8}))
    year = _YEAR.search(_DOI.sub(" ", _ARXIV.sub(" ", text)))
    if best is None and year and (author := _first_author(text)):
        # Without a title, the first search often misses the paper. So search for the author near this year.
        best = _best(text, _search({
            "query.author": author, "query.bibliographic": _journal(text, author) or author, "rows": 60,
            "filter": f"from-pub-date:{int(year[0]) - 1},until-pub-date:{int(year[0]) + 1}"}))
    if best is None:
        return Result(item, NOT_FOUND, None, tuple(notes))
    record, differences = best
    notes += differences
    return Result(item, PARTLY if notes else FOUND, record, (*notes, *_warnings(record)))


def _best(text: str, records: list[Record]) -> tuple[Record, list[str]] | None:
    fits = [(record, differences) for record in records
            for same, differences in [compare(text, record)] if same]
    return min(fits, key=lambda fit: len(fit[1]), default=None)


def _first_author(text: str) -> str:
    """Return the first word that looks like a family name, not an initial."""
    found = re.search(r"\b[^\W\d_a-z][^\W\d_]+(?:-[^\W\d_]+)?", text)
    return found[0] if found else ""


def _journal(text: str, author: str) -> str:
    """Leave out numbers, initials and the author; the name of the journal remains, with other names."""
    text = re.sub(r"\S*\d\S*|\b[A-Z]\.|\bet al\b\.?|\band\b|[,;:()]", " ", _DOI.sub(" ", text))
    return " ".join(text.replace(author, " ").split())[:300]


def compare(text: str, record: Record) -> tuple[bool, list[str]]:
    """Return whether the reference means this record, and what differs."""
    # Numbers inside a DOI or a link say nothing about the volume and the page.
    plain = _ARXIV.sub(" ", _DOI.sub(" ", re.sub(r"https?://\S+", " ", text)))
    letters, numbers = _letters(plain), set(re.findall(r"[a-z]?\d+", _simple(plain)))
    title = _title_in(record.title, text)
    author = any(_letters(name) in letters for name in record.families[:1])
    others = any(_letters(name) in letters for name in record.families[1:] if len(_letters(name)) > 3)
    volume = bool(record.volume) and _simple(record.volume) in numbers
    page = bool(record.page) and _simple(record.page) in numbers
    years = {int(year) for year in _YEAR.findall(plain)}
    year = record.year in years
    if record.page.isdigit() and int(record.page) == record.year:
        page = False  # one number cannot confirm both
    if not (title and (author or others or (volume and page) or not record.families)
            or volume and page and (author or others) and _venue_in(record.venue, plain) or _doi(text).lower() == record.doi.lower() != "" and (
                title or author and year)):
        return False, []

    differences = []
    if not title and _more_words(text, record) >= 4:
        differences.append(f"The title differs. The record says: {record.title}.")
    if record.families and not author:
        differences.append(f"The first author is not in your reference. The record says: {record.families[0]}.")
    if years and record.year and not year:
        # Papers often appear online in the year before the printed volume.
        near = " This can be the year online or in print." if any(abs(y - record.year) == 1 for y in years) else ""
        differences.append(f"The year differs. The record says: {record.year}.{near}")
    rest = numbers - {str(y) for y in years}
    if record.volume and record.page and rest and _place_given(text) and not (volume and page):
        differences.append(f"Volume or page differ. The record says: {record.volume}, {record.page}.")
    return True, differences


def _warnings(record: Record) -> tuple[str, ...]:
    if record.retracted:
        return ("This publication was retracted.",)
    return ("A correction of this publication exists.",) if record.corrected else ()


def scholar(text: str) -> str:
    """Return a link for a search by hand."""
    return "https://scholar.google.com/scholar?q=" + quote(" ".join(re.sub(r"[@{}=]", " ", text).split())[:250])


# ---- Records ----


def _doi(text: str) -> str:
    if found := _DOI.search(text):
        doi = found[0].rstrip(".,;:'")
        while doi.endswith(")") and doi.count(")") > doi.count("("):
            doi = doi[:-1].rstrip(".,;")
        return doi
    if found := _ARXIV.search(text):
        return f"10.48550/arXiv.{found[1]}"
    return ""


def _by_doi(doi: str) -> Record | None:
    try:
        answer = fetch("doi.org", f"https://doi.org/{quote(doi, safe='/():;.-_')}", accept=_CSL)
        return _record(answer.json())
    except ServiceError as error:
        if error.status == 404:
            return None
        raise
    except (ValueError, TypeError, AttributeError, KeyError, IndexError) as error:
        raise ServiceError("doi.org returned an unreadable answer.") from error


def _search(params: dict) -> list[Record]:
    data = fetch_json("Crossref", "https://api.crossref.org/works", {**params, "select": _FIELDS})
    try:
        return [_record(item) for item in data["message"]["items"] if item.get("title")]
    except (TypeError, AttributeError, KeyError, IndexError) as error:
        raise ServiceError("Crossref returned data in an unexpected form.") from error


def _record(item: dict) -> Record:
    def first(name: str) -> str:
        value = item.get(name) or ""
        return plain_text(str((value or [""])[0] if isinstance(value, list) else value))

    people = item.get("author") or item.get("editor") or []
    date = ((item.get("issued") or {}).get("date-parts") or [[None]])[0]
    updates = {update.get("type") for update in item.get("updated-by") or []}
    title = first("title")
    return Record(
        title=re.sub(r"^RETRACTED(?: ARTICLE)?:\s*", "", title, flags=re.I),
        families=tuple(p.get("family") or p.get("literal") or p.get("name") or "" for p in people),
        given=tuple(p.get("given") or "" for p in people),
        year=int(date[0]) if date and date[0] else None,
        venue=first("container-title"),
        volume=str(item.get("volume") or ""),
        page=re.split(r"[-–]", str(item.get("page") or item.get("article-number") or ""))[0].strip(),
        doi=str(item.get("DOI") or ""),
        retracted="retraction" in updates or title.upper().startswith("RETRACTED"),
        corrected=bool(updates & {"correction", "erratum", "corrigendum"}),
    )


# ---- Text ----


def _plain(value: str) -> str:
    """Remove LaTeX: {\\"u} becomes u, and $_{3}$ becomes 3."""
    value = re.sub(r"\\[\"'`^~=.uvHcdbk](?=[\s{\\A-Za-z])\s*", "", value)
    value = re.sub(r"\\(?:textsubscript|textsuperscript|mathrm|text|textit|emph)\b", "", value)
    return " ".join(re.sub(r"[{}$_^\\]", "", value).split())


def _simple(text: str) -> str:
    text = text.replace("ß", "ss").replace("ø", "o").replace("Ø", "O").replace("ł", "l").replace("Ł", "L")
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def _letters(text: str) -> str:
    return re.sub(r"[\W_]", "", _simple(text))


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W\d_]{4,}", _simple(text))


def _title_in(title: str, text: str) -> bool:
    """Whether the text contains the title. Short titles such as "Phonons" prove nothing."""
    words = re.findall(r"\w+", _simple(title))
    if len(words) < 3 or len(_letters(title)) < 15:
        return False
    if _letters(title) in _letters(text):
        return True
    # Small differences of spelling are allowed; another key word is not.
    known = set(re.findall(r"\w+", _simple(text)))
    long = [word for word in words if len(word) > 3]
    return len(long) >= 5 and sum(word in known for word in long) >= 0.9 * len(long)


def _venue_in(venue: str, text: str) -> bool:
    """Whether the text names the journal, also in a short form: Phys. Rev. Lett. or PRL."""
    words = [w for w in re.findall(r"[^\W\d_]+", _simple(venue)) if w not in ("of", "the", "and", "for", "in", "on")]
    if not words:
        return True
    if len(words) > 1 and re.search(rf"\b{''.join(w[0] for w in words)}\b", _simple(text).replace(".", "")):
        return True
    known = re.findall(r"[^\W\d_]+", _simple(text))
    # "Natl." and "Commun." leave letters out, so equal beginnings of two letters are enough for a part.
    same = sum(any(len(k) > 1 and (w.startswith(k) or k.startswith(w)) or k == w for k in known) for w in words)
    return same >= 0.5 * len(words)


def _more_words(text: str, record: Record) -> int:
    """Count words that are neither authors nor journal: they are probably a title."""
    known = set(_words(" ".join([*record.families, *record.given])))
    venue = _words(record.venue)
    text = re.sub(r"https?://\S+", " ", _DOI.sub(" ", text))
    names = {"http", "https", "journal", "volume", "pages", "available", "online", "accessed", "vol"}
    return sum(word not in known | names and not any(v.startswith(word) for v in venue) for word in _words(text))


def _place_given(text: str) -> bool:
    """Whether the reference states a volume and a page, besides the year."""
    text = _YEAR.sub(" ", _ARXIV.sub(" ", _DOI.sub(" ", re.sub(r"https?://\S+", " ", text))))
    return re.search(r"\b\d{1,4}\b\s*(?:\(\s*[\d-]+\s*\))?\s*[,:.]?\s*(?:pp?\.?\s*)?[a-zA-Z]?\d+", text) is not None
