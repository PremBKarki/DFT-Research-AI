"""A copy of everything of value in the data folder, except the calculations."""

import io
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path

from database.db import connect

FOLDERS = ("books", "papers", "structures", "jobs")  # calculations can have many GB


def create(path: Path) -> bytes:
    """Return a ZIP file. Unpacked into the data folder, it restores the database and files."""
    target = io.BytesIO()
    with (
        tempfile.TemporaryDirectory() as temporary,
        zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive,
    ):
        copy = Path(temporary) / path.name
        # SQLite's own copy is complete even if another browser tab is saving at this moment.
        with connect(path) as source, closing(sqlite3.connect(copy)) as destination:
            source.backup(destination)
        archive.write(copy, path.name)
        for name in FOLDERS:
            for file in sorted((path.parent / name).rglob("*")):
                # POTCAR is licensed, and a backup is easily passed on.
                if file.is_file() and file.name != ".gitkeep" and not file.name.startswith("POTCAR"):
                    archive.write(file, file.relative_to(path.parent))
    return target.getvalue()
