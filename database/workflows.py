"""Saved results of multi-agent workflows. Like projects, they have no delete function."""

import json
from pathlib import Path

from database.db import connect


def save(path: Path, title: str, outcome: dict) -> int:
    with connect(path) as db:
        return db.execute("INSERT INTO workflow_runs (title, data) VALUES (?, ?)",
                          (title, json.dumps(outcome, ensure_ascii=False, default=str))).lastrowid


def titles(path: Path) -> dict[int, str]:
    """Return saved runs, newest first."""
    with connect(path) as db:
        rows = db.execute("SELECT id, title, created_at FROM workflow_runs ORDER BY id DESC")
        return {row["id"]: f"{row['title']} ({row['created_at'][:16]})" for row in rows}


def load(path: Path, number: int) -> tuple[str, str, dict]:
    """Return (title, date, outcome)."""
    with connect(path) as db:
        row = db.execute("SELECT * FROM workflow_runs WHERE id = ?", (number,)).fetchone()
    if row is None:
        raise ValueError("That result no longer exists.")
    return row["title"], row["created_at"], json.loads(row["data"])
