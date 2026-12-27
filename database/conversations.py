"""Saved conversations with agents. Everything stays in the local database."""

from pathlib import Path

from core.llm import Completion
from database.db import connect

_TITLE_LENGTH = 60


def start(path: Path, question: str) -> int:
    """Create a conversation from its first question and return its id."""
    title = " ".join(question.split())
    if len(title) > _TITLE_LENGTH:
        title = title[: _TITLE_LENGTH - 1] + "…"
    with connect(path) as db:
        conversation_id = db.execute(
            "INSERT INTO conversations (title) VALUES (?)", (title,)
        ).lastrowid
        _insert(db, conversation_id, "user", question)
    return conversation_id


def add_question(path: Path, conversation_id: int, question: str) -> None:
    with connect(path) as db:
        _insert(db, conversation_id, "user", question)


def add_answer(path: Path, conversation_id: int, text: str, info: Completion) -> None:
    """Save an answer with the model that wrote it, for reproducibility."""
    with connect(path) as db:
        _insert(db, conversation_id, "assistant", text, info)


def _insert(db, conversation_id, role, content, info: Completion | None = None) -> None:
    db.execute(
        "INSERT INTO messages (conversation_id, role, content, model, input_tokens,"
        " output_tokens, truncated) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            conversation_id,
            role,
            content,
            info and info.model,
            info and info.input_tokens,
            info and info.output_tokens,
            bool(info and info.truncated),
        ),
    )


def titles(path: Path) -> dict[int, str]:
    """Return conversation titles by id, newest first."""
    with connect(path) as db:
        rows = db.execute("SELECT id, title FROM conversations ORDER BY id DESC")
        return {row["id"]: row["title"] for row in rows}


def messages(path: Path, conversation_id: int) -> list[dict]:
    """Return the messages of a conversation, oldest first."""
    with connect(path) as db:
        rows = db.execute(
            "SELECT * FROM messages WHERE conversation_id = ? ORDER BY id",
            (conversation_id,),
        )
        return [dict(row) for row in rows]
