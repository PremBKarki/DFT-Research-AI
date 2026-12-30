"""Checks of the database, agent catalogue and reference lists."""

import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from core.agent_manager import AGENTS, PHASES
from core.config import APP_VERSION, AUTHOR, CURRENT_PHASE, ROOT, setup_logging
from core.resources import BOOKS, DFT_PAPERS, READING_ORDER, TOP_DFT_BOOKS, WEBSITES, google_books
from core.software_registry import CODE_NAMES, DFT_CODES
from database import db
from ui.sidebar import PAGES


def test_database_rejects_bad_input(database):
    db.add_project(database, "Sc4N3")
    for name, status in [("  ", "Active"), ("sc4n3", "Active"), ("New", "Wrong")]:
        with pytest.raises(ValueError):
            db.add_project(database, name, status=status)
    with pytest.raises(ValueError):
        db.set_status(database, 999, "Active")
    assert len(db.list_projects(database)) == 1


def test_page_titles_and_agents_are_consistent():
    titles = {page.title for page in PAGES}
    assert len(titles) == len(PAGES) == 32
    assert len({agent.module for agent in AGENTS}) == len(AGENTS) == 29
    for agent in AGENTS:
        assert set(agent.pages) <= titles
        assert 1 <= agent.phase <= len(PHASES)


def test_agents_marked_ready_have_a_module():
    for agent in AGENTS:
        if agent.phase <= CURRENT_PHASE:
            assert (ROOT / "agents" / f"{agent.module}.py").exists()


def test_reference_lists_are_well_formed():
    assert len(set(CODE_NAMES)) == len(CODE_NAMES)
    urls = [code[3] for code in DFT_CODES]
    urls += [site[1] for sites in WEBSITES.values() for site in sites]
    urls += [book[3] or google_books(book[0]) for books in BOOKS.values() for book in books]
    urls += [book[4] or google_books(book[0]) for book in TOP_DFT_BOOKS]
    assert all(url.startswith(("https://", "http://")) for url in urls)
    top = [book[0] for book in TOP_DFT_BOOKS]
    assert len(set(top)) == 15
    assert not set(top) & {book[0] for books in BOOKS.values() for book in books}  # listed only once
    assert [TOP_DFT_BOOKS[place - 1][1] for place, _ in READING_ORDER] == [
        "R. Martin", "D. Sholl, J. Steckel", "J. G. Lee", "F. Giustino", "E. Engel, R. Dreizler"]
    assert all(paper[3].startswith("10.1103/") for paper in DFT_PAPERS)


def test_author_and_version_are_the_same_everywhere():
    name = AUTHOR.split(",")[0]
    given, family = name.rsplit(" ", 1)
    citation = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
    assert f'family-names: "{family}"' in citation and f'given-names: "{given}"' in citation
    assert f"version: {APP_VERSION}\n" in citation
    assert name in (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert AUTHOR in (ROOT / "README.md").read_text(encoding="utf-8")


def test_logging_is_set_up_once_for_many_tabs(log_folder):
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(setup_logging, ["INFO"] * 32))
    handlers = logging.getLogger("dft").handlers
    assert len(handlers) == 1
    assert Path(handlers[0].baseFilename).parent == log_folder
