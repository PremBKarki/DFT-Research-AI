"""Paths, settings and logging. The only module that reads environment variables."""

import logging
import os
from dataclasses import dataclass, field
from logging.handlers import RotatingFileHandler
from pathlib import Path

from dotenv import load_dotenv

APP_NAME = "DFT Research AI"
TAGLINE = "Intelligent Computational Materials Science Research Assistant"
CURRENT_PHASE = 1
ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    database_path: Path
    log_level: str
    # repr=False keeps the key out of logs and error messages.
    anthropic_api_key: str = field(default="", repr=False)

    @property
    def has_api_key(self) -> bool:
        return bool(self.anthropic_api_key)


def get_settings() -> Settings:
    """Read settings from .env (real environment variables take priority)."""
    load_dotenv(ROOT / ".env")
    level = os.getenv("LOG_LEVEL", "INFO").strip().upper()
    if level not in {"DEBUG", "INFO", "WARNING", "ERROR"}:
        level = "INFO"
    return Settings(
        database_path=Path(
            os.getenv("DFT_DATABASE_PATH") or ROOT / "data" / "dft_research.db"
        ),
        log_level=level,
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", "").strip(),
    )


def setup_logging(level: str) -> None:
    """Log to logs/app.log. Safe to call on every Streamlit rerun."""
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
