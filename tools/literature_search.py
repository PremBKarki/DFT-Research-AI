"""Search for papers with OpenAlex, or Crossref when OpenAlex is unavailable."""

import re
from dataclasses import dataclass

from tools.web import ServiceError, fetch, fetch_json, plain_text

RESULTS = 20


@dataclass(frozen=True)
class Paper:
    title: str
    authors: str
    year: int | None
    venue: str
    doi: str  # without https://doi.org/
    url: str
    citations: int | None
    abstract: str
    retracted: bool
    sources: tuple[str, ...] = ()  # services that found it, in a deep search


def search(query: str, api_key: str = "") -> tuple[str, list[Paper]]:
    """Return the name of the service used and the papers it found."""
    try:
        return "OpenAlex", openalex(query, api_key)
    except ServiceError:
        return "Crossref", crossref(query)


def openalex(query: str, api_key: str) -> list[Paper]:
    params = {"search": query, "per-page": RESULTS}
    if api_key:
        params["api_key"] = api_key
    data = fetch_json("OpenAlex", "https://api.openalex.org/works", params)
    papers = []
    for work in data.get("results") or []:
        doi = (work.get("doi") or "").removeprefix("https://doi.org/")
        source = (work.get("primary_location") or {}).get("source") or {}
        names = [
            (item.get("author") or {}).get("display_name") or ""
            for item in work.get("authorships") or []
        ]
        papers.append(
            Paper(
                title=plain_text(work.get("title")) or "Untitled",
                authors=", ".join(filter(None, names)),
                year=work.get("publication_year"),
                venue=plain_text(source.get("display_name")),
                doi=doi,
                url=work.get("doi") or work.get("id") or "",
                citations=work.get("cited_by_count"),
                abstract=_abstract(work.get("abstract_inverted_index")),
                retracted=bool(work.get("is_retracted")),
            )
        )
    return papers


def _abstract(index: dict | None) -> str:
    """OpenAlex stores abstracts as {word: [positions]}; restore the text."""
    words = [(place, word) for word, places in (index or {}).items() for place in places]
    return plain_text(" ".join(word for _, word in sorted(words)))


def crossref(query: str) -> list[Paper]:
    data = fetch_json(
        "Crossref",
        "https://api.crossref.org/works",
        {
            "query.bibliographic": query,
            "rows": RESULTS,
            "filter": "type:journal-article",
        },
    )
    papers = []
    for item in (data.get("message") or {}).get("items") or []:
        names = [
            " ".join(filter(None, [a.get("given"), a.get("family")])) or a.get("name", "")
            for a in item.get("author") or []
        ]
        date = (item.get("issued") or {}).get("date-parts") or [[None]]
        papers.append(
            Paper(
                title=plain_text(" ".join(item.get("title") or [])) or "Untitled",
                authors=", ".join(filter(None, names)),
                year=date[0][0] if date[0] else None,
                venue=plain_text(" ".join(item.get("container-title") or [])),
                doi=item.get("DOI") or "",
                url=item.get("URL") or "",
                citations=item.get("is-referenced-by-count"),
                abstract=plain_text(item.get("abstract")),
                retracted=False,  # Crossref results do not state this reliably
            )
        )
    return papers


def bibtex(doi: str) -> str:
    """Return the publisher's BibTeX record from doi.org."""
    if not re.fullmatch(r"10\.\d{4,9}/[^\s?#]+", doi):
        raise ServiceError("This paper has no valid DOI, so no BibTeX is available.")
    text = fetch("doi.org", f"https://doi.org/{doi}", accept="application/x-bibtex").text
    if not text.strip().startswith("@"):
        raise ServiceError("doi.org did not return BibTeX for this paper.")
    return text.strip()
