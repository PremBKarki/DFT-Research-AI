"""The local SQLite file, and the research projects stored in it.

There is deliberately no delete function: projects are archived instead.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

STATUSES = ("Planned", "Active", "Completed", "Archived")

_SCHEMA = (
    """
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    material TEXT NOT NULL DEFAULT '',
    code TEXT NOT NULL DEFAULT 'VASP',
    status TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
)
""",
    """
CREATE TABLE IF NOT EXISTS conversations (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
)
""",
    """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    conversation_id INTEGER NOT NULL REFERENCES conversations (id),
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    model TEXT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    truncated INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
)
""",
    """
CREATE TABLE IF NOT EXISTS saved_papers (
    id INTEGER PRIMARY KEY,
    url TEXT NOT NULL UNIQUE,
    doi TEXT NOT NULL,
    title TEXT NOT NULL,
    authors TEXT NOT NULL,
    year INTEGER,
    venue TEXT NOT NULL,
    bibtex TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
)
""",
    """
CREATE TABLE IF NOT EXISTS analyses (
    id INTEGER PRIMARY KEY,
    file TEXT NOT NULL,
    data TEXT NOT NULL,
    model TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
)
""",
    """
CREATE TABLE IF NOT EXISTS results (
    id INTEGER PRIMARY KEY,
    material TEXT NOT NULL,
    property TEXT NOT NULL,
    value REAL,
    shown TEXT NOT NULL,
    source TEXT NOT NULL,
    method TEXT NOT NULL,
    reference TEXT NOT NULL,
    form TEXT NOT NULL,
    note TEXT NOT NULL,
    hidden INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
)
""",
    """
CREATE TABLE IF NOT EXISTS manuscripts (
    id INTEGER PRIMARY KEY,
    data TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
)
""",
    """
CREATE TABLE IF NOT EXISTS books (
    id INTEGER PRIMARY KEY,
    file TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    subject TEXT NOT NULL,
    pages INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
)
""",
    """
CREATE VIRTUAL TABLE IF NOT EXISTS book_pages USING fts5(
    text, book UNINDEXED, page UNINDEXED, tokenize = 'porter unicode61'
)
""",
    """
CREATE TABLE IF NOT EXISTS workflow_runs (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    data TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
)
""",
)


@contextmanager
def connect(path: Path) -> Iterator[sqlite3.Connection]:
    """Open the database, commit on success, roll back on error, always close."""
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            for statement in _SCHEMA:
                connection.execute(statement)
            yield connection
    finally:
        connection.close()


def _check_status(status: str) -> None:
    if status not in STATUSES:
        raise ValueError(f"Unknown project status: {status}")


def add_project(
    path: Path,
    name: str,
    material: str = "",
    status: str = "Planned",
    notes: str = "",
    code: str = "VASP",
) -> int:
    """Save a project and return its id. Raises ValueError for invalid input."""
    name = name.strip()
    if not name:
        raise ValueError("Please enter a project name.")
    _check_status(status)
    try:
        with connect(path) as db:
            cursor = db.execute(
                "INSERT INTO projects (name, material, status, notes, code)"
                " VALUES (?, ?, ?, ?, ?)",
                (name, material.strip(), status, notes.strip(), code),
            )
            return cursor.lastrowid
    except sqlite3.IntegrityError as error:
        raise ValueError(f'A project named "{name}" already exists.') from error


def list_projects(path: Path) -> list[dict]:
    """Return all projects, newest first."""
    with connect(path) as db:
        return [dict(r) for r in db.execute("SELECT * FROM projects ORDER BY id DESC")]


def set_status(path: Path, project_id: int, status: str) -> None:
    """Change the status of one project."""
    _check_status(status)
    with connect(path) as db:
        cursor = db.execute(
            "UPDATE projects SET status = ? WHERE id = ?", (status, project_id)
        )
        if cursor.rowcount == 0:
            raise ValueError("That project no longer exists.")
