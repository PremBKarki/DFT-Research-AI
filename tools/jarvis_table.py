"""A small local table of all 3D entries of JARVIS-DFT, made from the official file.

The online service cannot list all compounds of an element: "HAS ALL" returns only compounds with
exactly these elements, and "HAS ANY" leaves out compounds in which the element is the last one in the
alphabet, such as SiC for Si. So a complete search needs the file.
"""

import hashlib
import json
import re
import sqlite3
import tempfile
import zipfile
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import httpx2

from tools.web import ServiceError

NAME = "jdft_3d-9-24-2025.json.zip"
URL = "https://ndownloader.figshare.com/files/64391379"
PAGE = "https://figshare.com/articles/dataset/jdft_3d-7-7-2018_json/6815699"
SIZE, MD5 = 48_447_610, "c3179161ef0d029cf1fa70da463aac6e"
# "ehull" is left out: in this file it is wrong. For 265 of 270 entries it differs from the online service,
# e.g. 4.7 instead of 0.1 eV/atom for WC. All other values were equal (30 December 2026).
VALUES = ("optb88vdw_bandgap", "mbj_bandgap", "bulk_modulus_kv", "shear_modulus_gv", "density", "magmom_oszicar",
          "formation_energy_peratom", "exfoliation_energy", "Tc_supercon")
_CHUNK = 1 << 20
_SPACE = {False: re.compile(r"\s*\[?\s*"), True: re.compile(r"[\s,]*")}  # before the first entry, and later


def path(data_folder: Path) -> Path:
    return data_folder / "jarvis_3d.db"


def download(target: Path) -> int:
    """Download the file, check it and write the table. Returns the number of entries."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="jarvis_", dir=target.parent, ignore_cleanup_errors=True) as folder:
        archive, checksum, size = Path(folder) / "file.zip", hashlib.md5(usedforsecurity=False), 0
        try:
            with httpx2.stream("GET", URL, timeout=60, follow_redirects=True) as answer, archive.open("wb") as file:
                if not answer.is_success:
                    raise ServiceError(f"figshare returned an error ({answer.status_code}).", answer.status_code)
                for part in answer.iter_bytes():
                    size += len(part)
                    if size > SIZE:
                        break
                    checksum.update(part)
                    file.write(part)
        except httpx2.HTTPError as error:
            raise ServiceError("The JARVIS file could not be downloaded. Try again later.") from error
        if size != SIZE or checksum.hexdigest() != MD5:
            raise ServiceError("The downloaded JARVIS file is incomplete or was changed, so it is not used.")
        return build(archive, target)


def build(archive: Path, target: Path) -> int:
    """Write the table from the zip file. An older table stays until the new one is complete."""
    new = target.with_suffix(".new")
    new.unlink(missing_ok=True)
    columns = ", ".join(f'"{name}" REAL' for name in VALUES)
    try:
        with closing(sqlite3.connect(new)) as db, zipfile.ZipFile(archive) as files:
            db.execute(f"CREATE TABLE entries (jid TEXT PRIMARY KEY, formula TEXT, elements TEXT, count INTEGER, "
                       f"kind TEXT, space_group TEXT, {columns})")
            with files.open(next(name for name in files.namelist() if name.endswith(".json"))) as file:
                db.executemany(f"INSERT INTO entries VALUES ({', '.join('?' * (6 + len(VALUES)))})",
                               (_row(entry) for entry in _entries(file)))
            db.commit()
            number = db.execute("SELECT count(*) FROM entries").fetchone()[0]
        new.replace(target)
    except (OSError, ValueError, KeyError, StopIteration, sqlite3.Error, zipfile.BadZipFile) as error:
        new.unlink(missing_ok=True)
        raise ServiceError("The table could not be made from the JARVIS file.") from error
    return number


def _entries(file) -> Iterator[dict]:
    """Read a JSON list one entry at a time: all at once would need gigabytes of memory."""
    decoder, text, started = json.JSONDecoder(), "", False
    while part := file.read(_CHUNK):
        text, place = text + part.decode("ascii"), 0  # other letters are written as \\u....
        while True:
            place = _SPACE[started].match(text, place).end()
            started = True
            try:
                entry, place = decoder.raw_decode(text, place)
            except ValueError:  # the entry goes on in the next part
                break
            yield entry
        text = text[place:]
    if text.strip() != "]":
        raise ValueError("The list is not complete.")


def _row(entry: dict) -> tuple:
    inside = sorted(set(re.findall(r"[A-Z][a-z]?", entry["formula"])))
    numbers = [value if isinstance(value := entry.get(name), int | float) and value != -99999 else None
               for name in VALUES]
    return (entry["jid"], entry["formula"], f"-{'-'.join(inside)}-", len(inside), entry.get("typ"),
            entry.get("spg_symbol"), *numbers)


def rows(table: Path, value: str, elements: tuple[str, ...], without: tuple[str, ...], only: bool) -> list[tuple]:
    """Return jid, formula, kind, space group and value of all entries that fit."""
    if value not in VALUES:
        raise ValueError(f"{value}: not in the table.")
    parts = ["elements LIKE ?"] * len(elements) + ["elements NOT LIKE ?"] * len(without)
    filled = [f"%-{element}-%" for element in (*elements, *without)]
    if only:
        parts, filled = [*parts, "count = ?"], [*filled, len(set(elements))]
    try:
        with closing(sqlite3.connect(f"{table.resolve().as_uri()}?mode=ro", uri=True)) as db:
            db.execute("PRAGMA case_sensitive_like = ON")
            return db.execute(f'SELECT jid, formula, kind, space_group, "{value}" FROM entries '
                              f"WHERE {' AND '.join(parts) or '1'}", filled).fetchall()
    except sqlite3.Error as error:
        raise ServiceError("The local JARVIS table cannot be read. Download it again.") from error
