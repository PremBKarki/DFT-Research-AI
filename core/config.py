"""Paths, settings and logging. The only module that reads environment variables."""

import logging
import os
import re
import threading
from contextvars import ContextVar
from dataclasses import dataclass, field
from logging.handlers import RotatingFileHandler
from pathlib import Path

from dotenv import dotenv_values

APP_NAME = "DFT Research AI"
TAGLINE = "Intelligent Computational Materials Science Research Assistant"
CURRENT_PHASE = 9
DEFAULT_CLAUDE_MODEL = "claude-opus-5-6"
ROOT = Path(__file__).resolve().parent.parent
_logging_lock = threading.Lock()
# Set only by the online demo, where every visitor has separate data.
_visitor: ContextVar["Settings | None"] = ContextVar("visitor", default=None)


@dataclass(frozen=True)
class Settings:
    database_path: Path
    log_level: str
    # repr=False keeps the key out of logs and error messages.
    anthropic_api_key: str = field(default="", repr=False)
    openalex_api_key: str = field(default="", repr=False)
    claude_model: str = DEFAULT_CLAUDE_MODEL
    llm_provider: str = "claude"
    exports_path: Path = ROOT / "outputs" / "exports"
    demo: bool = False

    @property
    def has_api_key(self) -> bool:
        return bool(self.anthropic_api_key)


def use_settings(settings: Settings | None) -> None:
    """Use these settings for the current visitor instead of .env."""
    _visitor.set(settings)


def get_settings() -> Settings:
    """Read settings from .env (real environment variables take priority).

    The file is read on every call, so changes apply without restarting the app.
    """
    if visitor := _visitor.get():
        return visitor
    values = {**dotenv_values(ROOT / ".env"), **os.environ}

    def read(name: str, default: str = "") -> str:
        return (values.get(name) or "").strip() or default

    level = read("LOG_LEVEL", "INFO").upper()
    if level not in {"DEBUG", "INFO", "WARNING", "ERROR"}:
        level = "INFO"
    return Settings(
        database_path=Path(
            read("DFT_DATABASE_PATH") or ROOT / "data" / "dft_research.db"
        ),
        log_level=level,
        anthropic_api_key=read("ANTHROPIC_API_KEY"),
        openalex_api_key=read("OPENALEX_API_KEY"),
        claude_model=read("CLAUDE_MODEL", DEFAULT_CLAUDE_MODEL),
        llm_provider=read("LLM_PROVIDER", "claude").lower(),
    )


def save_api_key(key: str) -> None:
    """Write the Claude key to .env and keep the other lines. Raises ValueError if it looks wrong."""
    key = key.strip().strip("\"'")
    if not re.fullmatch(r"sk-ant-[\w-]{20,}", key, flags=re.ASCII):
        raise ValueError("This does not look like a Claude API key. It starts with sk-ant- and is "
                         "shown once, when you create it.")
    file = ROOT / ".env"
    text = file.read_text(encoding="utf-8") if file.exists() else ""
    line = f"ANTHROPIC_API_KEY={key}"
    text, changed = re.subn(r"^\s*ANTHROPIC_API_KEY\s*=.*$", line, text, flags=re.M)
    if not changed:
        text = f"{text.rstrip()}\n{line}\n".lstrip()
    file.write_text(text, encoding="utf-8")


def setup_logging(level: str) -> None:
    """Log to logs/app.log. Safe to call on every Streamlit rerun."""
    with _logging_lock:  # several browser tabs can start at the same moment
        logger = logging.getLogger("dft")
        logger.setLevel(level)
        if logger.handlers:
            return
        log_dir = ROOT / "logs"
        log_dir.mkdir(exist_ok=True)
        handler = RotatingFileHandler(
            log_dir / "app.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        )
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
        )
        logger.addHandler(handler)
