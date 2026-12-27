"""Search many free research databases and library catalogues at the same time.

Only services that offer a public interface for programs are used, without an account. One that
fails is reported and does not stop the others.
"""

import logging
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from urllib.parse import quote
from xml.etree import ElementTree

from tools import literature_search
from tools.literature_search import RESULTS, Paper
from tools.web import ServiceError, fetch, fetch_json, plain_text

log = logging.getLogger("dft.web")
WAIT = 20  # seconds for one service

_ATOM = "{http://www.w3.org/2005/Atom}"
_DC = "{http://purl.org/dc/elements/1.1/}"
_RECORD = ".//{http://www.openarchives.org/OAI/2.0/oai_dc/}dc"
# Roles after a name: "Meyer, Eva [Verfasser]", "Sahni, Viraht. Auteur du texte"
_ROLE = re.compile(r"\s*\[.*?\]|\.+ (?:Auteur|Éditeur|Directeur|Traducteur|Préfacier|Collab).*$")
_SMALL = set("a an and are as at by do does for from how in is it not of on or the to what why "
             "with".split())


@dataclass(frozen=True)
class Book:
    title: str
    authors: str
    year: str
    url: str
    source: str
    online: bool  # can be opened online, at least on loan


@dataclass(frozen=True)
class Status:
    service: str
    found: int
    problem: str = ""


@dataclass(frozen=True)
class DeepResult:
    papers: list[Paper]
    books: list[Book]
    status: list[Status]


def search(query: str, openalex_key: str = "") -> DeepResult:
    """Ask all services at once. Raises ValueError if the query has no usable word."""
    # Plain words only: every service has other special characters.
    words = [w for w in re.findall(r"\w+", query) if w.lower() not in _SMALL]
    if not words:
        raise ValueError("Enter one or more keywords.")
    services = {**PAPERS, **BOOKS}

    def ask(name: str) -> tuple[list, str]:
        try:
            if name == "OpenAlex":
                return literature_search.openalex(" ".join(words), openalex_key), ""
            return services[name](words), ""
        except ServiceError as error:
            return [], str(error)
        except (AttributeError, IndexError, KeyError, TypeError, ValueError,
                ElementTree.ParseError) as error:
            log.error("%s: unexpected answer, %s", name, type(error).__name__)
            return [], f"{name} returned an unexpected answer."

    with ThreadPoolExecutor(len(services)) as pool:
        answers = dict(zip(services, pool.map(ask, services), strict=True))
    status = [Status(name, len(found), problem) for name, (found, problem) in answers.items()]
    papers = merge({name: answers[name][0] for name in PAPERS})
    # One book of each library in turn, so that no catalogue hides the others.
    shelves = [answers[name][0] for name in BOOKS]
    books = [shelf[place] for place in range(RESULTS) for shelf in shelves if place < len(shelf)]
    return DeepResult(papers, books, status)


def merge(lists: dict[str, list[Paper]]) -> list[Paper]:
    """Join the same paper from several services. Papers found high up and often come first."""
    groups: list[list[tuple[str, Paper]]] = []
    scores: list[float] = []
    known: dict[str, int] = {}
    for service, papers in lists.items():
        for rank, paper in enumerate(papers):
            keys = _keys(paper)
            number = next((known[key] for key in keys if key in known), None)
            if number is None:
                number = len(groups)
                groups.append([])
                scores.append(0.0)
            for key in keys:
                known.setdefault(key, number)
            if service not in [name for name, _ in groups[number]]:
                scores[number] += 1 / (60 + rank)  # reciprocal rank fusion
            groups[number].append((service, paper))
    order = sorted(range(len(groups)), key=lambda number: -scores[number])
    return [_join(groups[number]) for number in order]


def _keys(paper: Paper) -> list[str]:
    title = re.sub(r"\W+", "", paper.title.lower())
    keys = [f"doi:{paper.doi.lower()}"] if paper.doi else []
    # Short titles such as "Introduction" do not identify a paper.
    return keys + ([f"title:{title}"] if len(title) >= 25 else [])


def _join(group: list[tuple[str, Paper]]) -> Paper:
    papers = [paper for _, paper in group]

    def first(name: str):
        return next((value for paper in papers if (value := getattr(paper, name))), None)

    counts = [paper.citations for paper in papers if paper.citations is not None]
    return replace(
        papers[0],
        authors=first("authors") or "", year=first("year"), venue=first("venue") or "",
        doi=first("doi") or "", url=first("url") or "", abstract=first("abstract") or "",
        citations=max(counts, default=None), retracted=any(paper.retracted for paper in papers),
        sources=tuple(dict.fromkeys(name for name, _ in group)),
    )


def _paper(title, authors, year, venue="", doi="", url="", citations=None, abstract="") -> Paper:
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", (doi or "").strip())
    if doi:
        url = "https://doi.org/" + quote(doi, safe="/:;()._-")
    digits = re.match(r"\d{4}", str(year or ""))
    return Paper(
        plain_text(title) or "Untitled", ", ".join(filter(None, authors)),
        int(digits[0]) if digits else None, plain_text(venue), doi, _web(url), citations,
        plain_text(abstract), retracted=False,
    )


def _web(url: str | None) -> str:
    """Accept only web addresses, without characters that could break the link."""
    url = (url or "").strip()
    return quote(url, safe="/:?&=#%()._-~+,;") if re.match(r"https?://", url) else ""


def _first(value) -> str:
    """Services give one text or a list of them."""
    if isinstance(value, list):
        value = value[0] if value else ""
    return str(value or "")


def _all(value) -> str:
    return ", ".join(map(str, value)) if isinstance(value, list) else str(value or "")


def _json(service: str, url: str, params: dict) -> dict:
    return fetch_json(service, url, params, timeout=WAIT)


def _xml(service: str, url: str, params: dict) -> ElementTree.Element:
    return ElementTree.fromstring(fetch(service, url, params, timeout=WAIT).content)


def _arxiv(words: list[str]) -> list[Paper]:
    feed = _xml("arXiv", "https://export.arxiv.org/api/query", {
        "search_query": " AND ".join(f"all:{word}" for word in words), "max_results": RESULTS,
    })
    return [
        _paper(
            entry.findtext(f"{_ATOM}title"),
            [name.text for name in entry.iterfind(f"{_ATOM}author/{_ATOM}name")],
            entry.findtext(f"{_ATOM}published"), "arXiv",
            entry.findtext("{http://arxiv.org/schemas/atom}doi"), entry.findtext(f"{_ATOM}id"),
            abstract=entry.findtext(f"{_ATOM}summary"),
        )
        for entry in feed.iterfind(f"{_ATOM}entry")
    ]


def _semantic_scholar(words: list[str]) -> list[Paper]:
    data = _json("Semantic Scholar", "https://api.semanticscholar.org/graph/v1/paper/search", {
        "query": " ".join(words), "limit": RESULTS,
        "fields": "title,year,authors,externalIds,abstract,venue,citationCount,url",
    })
    return [
        _paper(p["title"], [a.get("name") for a in p.get("authors") or []], p.get("year"),
               p.get("venue"), (p.get("externalIds") or {}).get("DOI"), p.get("url"),
               p.get("citationCount"), p.get("abstract"))
        for p in data.get("data") or []
    ]


def _europe_pmc(words: list[str]) -> list[Paper]:
    data = _json("Europe PMC", "https://www.ebi.ac.uk/europepmc/webservices/rest/search", {
        "query": " ".join(words), "format": "json", "pageSize": RESULTS, "resultType": "core",
    })
    return [
        _paper(p.get("title"), [p.get("authorString")], p.get("pubYear"),
               ((p.get("journalInfo") or {}).get("journal") or {}).get("title"), p.get("doi"),
               f"https://europepmc.org/article/{p['source']}/{p['id']}", p.get("citedByCount"),
               p.get("abstractText"))
        for p in data["resultList"]["result"]
    ]


def _doaj(words: list[str]) -> list[Paper]:
    address = "https://doaj.org/api/search/articles/" + quote(" ".join(words))
    papers = []
    for item in _json("DOAJ", address, {"pageSize": RESULTS})["results"]:
        p = item["bibjson"]
        doi = next((i.get("id") for i in p.get("identifier") or [] if i.get("type") == "doi"), "")
        links = p.get("link") or [{}]
        papers.append(_paper(
            p.get("title"), [a.get("name") for a in p.get("author") or []], p.get("year"),
            (p.get("journal") or {}).get("title"), doi, links[0].get("url"),
            abstract=p.get("abstract"),
        ))
    return papers


def _core(words: list[str]) -> list[Paper]:
    data = _json("CORE", "https://api.core.ac.uk/v3/search/works",
                 {"q": " ".join(words), "limit": RESULTS})
    return [
        _paper(p.get("title"), [a.get("name") for a in p.get("authors") or []],
               p.get("yearPublished"), p.get("publisher"), p.get("doi"),
               p.get("downloadUrl") or f"https://core.ac.uk/works/{p['id']}",
               abstract=p.get("abstract"))
        for p in data["results"]
    ]


def _hal(words: list[str]) -> list[Paper]:
    data = _json("HAL", "https://api.archives-ouvertes.fr/search/", {
        "q": " ".join(words), "rows": RESULTS, "wt": "json",
        "fl": "title_s,authFullName_s,doiId_s,uri_s,publicationDateY_i,journalTitle_s,abstract_s",
    })
    return [
        _paper(_first(p.get("title_s")), p.get("authFullName_s") or [],
               p.get("publicationDateY_i"), p.get("journalTitle_s"), p.get("doiId_s"),
               p.get("uri_s"), abstract=_first(p.get("abstract_s")))
        for p in data["response"]["docs"]
    ]


def _zenodo(words: list[str]) -> list[Paper]:
    data = _json("Zenodo", "https://zenodo.org/api/records",
                 {"q": " AND ".join(words), "size": RESULTS})
    papers = []
    for record in data["hits"]["hits"]:
        p = record["metadata"]
        kind = (p.get("resource_type") or {}).get("title") or "Record"
        papers.append(_paper(
            p.get("title"), [c.get("name") for c in p.get("creators") or []],
            p.get("publication_date"), f"Zenodo ({kind})", record.get("doi"),
            f"https://zenodo.org/records/{record['id']}", abstract=p.get("description"),
        ))
    return papers


def _open_library(words: list[str]) -> list[Book]:
    data = _json("Open Library", "https://openlibrary.org/search.json", {
        "q": " ".join(words), "limit": RESULTS,
        "fields": "title,author_name,first_publish_year,key,ebook_access",
    })
    return [
        Book(plain_text(b["title"]), _all(b.get("author_name")),
             str(b.get("first_publish_year") or ""), _web(f"https://openlibrary.org{b['key']}"),
             "Open Library", b.get("ebook_access") in ("public", "borrowable"))
        for b in data["docs"]
    ]


def _archive(words: list[str]) -> list[Book]:
    data = _json("Internet Archive", "https://archive.org/advancedsearch.php", {
        "q": f"title:({' AND '.join(words)}) AND mediatype:texts AND NOT identifier:arxiv*", "rows": RESULTS,
        "fl[]": ["identifier", "title", "creator", "year"], "output": "json",
    })
    return [
        Book(plain_text(_first(b.get("title"))), _all(b.get("creator")), _first(b.get("year")),
             _web(f"https://archive.org/details/{b['identifier']}"), "Internet Archive", True)
        for b in data["response"]["docs"]
    ]


def _dublin_core(service: str, url: str, params: dict) -> list[Book]:
    """Read library records in the common Dublin Core format."""
    books = []
    for record in _xml(service, url, params).iterfind(_RECORD):
        texts = {
            name: [e.text for e in record.iterfind(f"{_DC}{name}") if e.text]
            for name in ("title", "creator", "contributor", "date", "identifier")
        }
        people = [_ROLE.sub("", name) for name in texts["creator"] or texts["contributor"]]
        links = [text for text in texts["identifier"] if text.startswith("http")]
        if not links and service == "German National Library":  # only the record number is given
            links = [f"https://d-nb.info/{text}" for text in texts["identifier"]
                     if re.fullmatch(r"\d+[\dX]", text)]
        books.append(Book(plain_text(_first(texts["title"])) or "Untitled", ", ".join(people),
                          _first(texts["date"]), _web(_first(links)), service, False))
    return books


def _dnb(words: list[str]) -> list[Book]:
    return _dublin_core("German National Library", "https://services.dnb.de/sru/dnb", {
        "version": "1.1", "operation": "searchRetrieve", "maximumRecords": RESULTS,
        "query": " and ".join([*(f"tit={word}" for word in words), "mat=books"]),
        "recordSchema": "oai_dc",
    })


def _bnf(words: list[str]) -> list[Book]:
    return _dublin_core("French National Library", "https://catalogue.bnf.fr/api/SRU", {
        "version": "1.2", "operation": "searchRetrieve", "maximumRecords": RESULTS,
        "query": f'bib.title all "{" ".join(words)}"', "recordSchema": "dublincore",
    })


def _libris(words: list[str]) -> list[Book]:
    data = _json("Libris (Sweden)", "https://libris.kb.se/xsearch",
                 {"query": " ".join(words), "format": "json", "n": RESULTS})
    return [
        Book(plain_text(_first(b.get("title"))) or "Untitled", _all(b.get("creator")),
             _first(b.get("date")), _web(b.get("identifier")), "Libris (Sweden)", False)
        for b in data["xsearch"]["list"] if b.get("type") in ("book", "E-book")
    ]


# In order of trust: details of a paper come from the first service that has them.
PAPERS: dict[str, Callable[[list[str]], list[Paper]]] = {
    "OpenAlex": lambda words: literature_search.openalex(" ".join(words), ""),
    "Crossref": lambda words: literature_search.crossref(" ".join(words)),
    "Semantic Scholar": _semantic_scholar,
    "arXiv": _arxiv,
    "Europe PMC": _europe_pmc,
    "DOAJ": _doaj,
    "CORE": _core,
    "HAL": _hal,
    "Zenodo": _zenodo,
}
BOOKS: dict[str, Callable[[list[str]], list[Book]]] = {
    "Open Library": _open_library,
    "Internet Archive": _archive,
    "German National Library": _dnb,
    "French National Library": _bnf,
    "Libris (Sweden)": _libris,
}
