"""Saved results for comparisons. They are hidden, not deleted."""

from dataclasses import astuple, fields
from pathlib import Path

from database.db import connect
from tools.material_comparison import Result, with_id

_COLUMNS = [f.name for f in fields(Result) if f.name not in ("id", "created_at")]


def save(path: Path, results: list[Result]) -> int:
    """Save results and return how many are new. An identical one is not saved twice."""
    new = 0
    with connect(path) as db:
        for result in results:
            values = astuple(result)[: len(_COLUMNS)]
            same = " AND ".join(f"{column} IS ?" for column in _COLUMNS if column != "note")
            keys = [v for c, v in zip(_COLUMNS, values, strict=True) if c != "note"]
            row = db.execute(f"SELECT id, hidden FROM results WHERE {same}", keys).fetchone()
            if row is None:
                marks = ", ".join("?" * len(_COLUMNS))
                db.execute(f"INSERT INTO results ({', '.join(_COLUMNS)}) VALUES ({marks})", values)
                new += 1
            elif row["hidden"]:
                db.execute("UPDATE results SET hidden = 0 WHERE id = ?", (row["id"],))
                new += 1
    return new


def load(path: Path, hidden: bool = False) -> list[Result]:
    with connect(path) as db:
        rows = db.execute("SELECT * FROM results WHERE hidden = ? ORDER BY id", (hidden,))
        return [
            with_id(Result(*(row[column] for column in _COLUMNS)), row["id"], row["created_at"])
            for row in rows
        ]


def set_hidden(path: Path, numbers: list[int], hidden: bool) -> None:
    with connect(path) as db:
        db.executemany(
            "UPDATE results SET hidden = ? WHERE id = ?", [(hidden, n) for n in numbers]
        )
