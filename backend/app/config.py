"""Application settings, read from environment variables.

The repo-root .env file is loaded into the environment at import time (values already
set in the real environment win). Code never reads or logs the file's contents itself.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent

load_dotenv(REPO_ROOT / ".env", override=False)

DEV_JWT_SECRET = "dev-only-insecure-secret-change-me"


def _env_str(name: str, default: str) -> str:
    """An unset or empty variable means the default (compose and .env files pass empty values)."""
    return os.getenv(name) or default


def resolve_database_url(url: str) -> str:
    """Anchor a relative SQLite path to the repo root, so the database location never
    depends on the directory uvicorn was started from."""
    prefix = "sqlite:///"
    if url.startswith(prefix):
        path = url[len(prefix):]
        if path and path != ":memory:" and not path.startswith(("/", "file:")) and not Path(path).is_absolute():
            return prefix + str((REPO_ROOT / path).resolve())
    return url


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    return int(raw) if raw not in (None, "") else default


def _env_list(name: str, default: str) -> list[str]:
    raw = os.getenv(name) or default
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    database_url: str = field(
        default_factory=lambda: resolve_database_url(
            _env_str("DATABASE_URL", f"sqlite:///{BACKEND_DIR / 'orders.db'}")
        )
    )
    jwt_secret: str = field(
        default_factory=lambda: _env_str("JWT_SECRET", DEV_JWT_SECRET), repr=False
    )
    jwt_expire_minutes: int = field(default_factory=lambda: _env_int("JWT_EXPIRE_MINUTES", 60))
    bcrypt_rounds: int = field(default_factory=lambda: _env_int("BCRYPT_ROUNDS", 12))
    cors_origins: list[str] = field(
        default_factory=lambda: _env_list("CORS_ORIGINS", "http://localhost:5173")
    )
    max_upload_mb: int = field(default_factory=lambda: _env_int("MAX_UPLOAD_MB", 20))
    max_pages: int = field(default_factory=lambda: _env_int("MAX_PAGES", 50))
    # repr=False keeps the key out of logs and tracebacks that print Settings.
    anthropic_api_key: str = field(
        default_factory=lambda: _env_str("ANTHROPIC_API_KEY", ""), repr=False
    )
    anthropic_model: str = field(
        default_factory=lambda: _env_str("ANTHROPIC_MODEL", "claude-sonnet-5-5")
    )
    anthropic_timeout_seconds: int = field(
        default_factory=lambda: _env_int("ANTHROPIC_TIMEOUT_SECONDS", 120)
    )
    log_level: str = field(default_factory=lambda: _env_str("LOG_LEVEL", "INFO"))
