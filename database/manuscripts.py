"""Saved manuscripts. Like projects, they have no delete function."""

import json
from pathlib import Path

from database.db import connect

EMPTY = {
    "title": "", "authors": "", "affiliation": "", "materials": [], "sources": [], "forms": [],
    "papers": [], "figures": [], "equations": [],
    "sections": {}, "previous": {}, "notes": {}, "models": {},
}


def create(path: Path, title: str) -> int:
    if not title.strip():
        raise ValueError("Enter a title.")
    with connect(path) as db:
        return db.execute("INSERT INTO manuscripts (data) VALUES (?)",
                          (json.dumps(EMPTY | {"title": title.strip()}),)).lastrowid


def load(path: Path) -> dict[int, dict]:
    """Return manuscripts by id, newest first."""
    with connect(path) as db:
        rows = db.execute("SELECT id, data FROM manuscripts ORDER BY id DESC")
        return {row["id"]: EMPTY | json.loads(row["data"]) for row in rows}


def update(path: Path, number: int, **changes) -> None:
    """Change some parts. The row is read again, so other parts stay as they are."""
    if unknown := changes.keys() - EMPTY.keys():
        raise ValueError(f"Unknown parts: {', '.join(unknown)}")
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT data FROM manuscripts WHERE id = ?", (number,)).fetchone()
        if row is None:
            raise ValueError("That manuscript no longer exists.")
        data = EMPTY | json.loads(row["data"]) | changes
        db.execute("UPDATE manuscripts SET data = ?, updated_at = datetime('now', 'localtime') "
                   "WHERE id = ?", (json.dumps(data), number))


def write_section(path: Path, number: int, name: str, text: str, model: str | None = None) -> None:
    """Replace a section and keep the version before it. `model` is set for AI drafts."""
    data = load(path)[number]
    old = data["sections"].get(name, "")
    if text == old:
        return
    models = data["models"] | ({name: model} if model else {})
    update(path, number, sections=data["sections"] | {name: text},
           previous=data["previous"] | {name: old}, models=models)
