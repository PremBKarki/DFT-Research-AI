"""Saved references and paper analyses."""

import json
from pathlib import Path

from core.llm import Completion
from database.db import connect
from tools.literature_search import Paper


def save_reference(path: Path, paper: Paper, bibtex: str) -> bool:
    """Save a paper. Returns False if it was already saved."""
    with connect(path) as db:
        cursor = db.execute(
            "INSERT OR IGNORE INTO saved_papers"
            " (url, doi, title, authors, year, venue, bibtex) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (paper.url, paper.doi, paper.title, paper.authors, paper.year, paper.venue, bibtex),
        )
        return cursor.rowcount == 1


def references(path: Path) -> list[dict]:
    with connect(path) as db:
        return [dict(r) for r in db.execute("SELECT * FROM saved_papers ORDER BY id DESC")]


def save_analysis(path: Path, file: str, data: dict, info: Completion) -> int:
    """Save an analysis with the PDF's name and the model used. Old ones are kept."""
    with connect(path) as db:
        return db.execute(
            "INSERT INTO analyses (file, data, model) VALUES (?, ?, ?)",
            (file, json.dumps(data), info.model),
        ).lastrowid


def analyses(path: Path) -> dict[int, dict]:
    """Return analyses by id, newest first."""
    with connect(path) as db:
        rows = db.execute("SELECT * FROM analyses ORDER BY id DESC")
        return {r["id"]: {**dict(r), "data": json.loads(r["data"])} for r in rows}
