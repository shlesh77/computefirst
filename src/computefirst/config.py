"""Runtime limits and locations. Read from environment variables with safe defaults."""

from __future__ import annotations

import os
from pathlib import Path


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


MAX_FILE_BYTES = _env_int("COMPUTEFIRST_MAX_FILE_MB", 200) * 1024 * 1024
MAX_ZIP_UNCOMPRESSED = 500 * 1024 * 1024  # declared sizes; see SECURITY.md
MAX_OUTPUT_CHARS = _env_int("COMPUTEFIRST_MAX_OUTPUT_CHARS", 20000)
OP_TIMEOUT_S = float(os.environ.get("COMPUTEFIRST_TIMEOUT_S", "30"))
DB_MEMORY = os.environ.get("COMPUTEFIRST_DB_MEMORY", "1GB")
MAX_SQL_CHARS = 4000
MAX_EXPR_CHARS = 500
MAX_GROUPS = 1000
MAX_BATCH = 20
CACHE_TTL_S = 30 * 86400

MODE_ROWS = {"minimal": 5, "balanced": 25, "full": 5000}
MODE_TEXT = {"minimal": 300, "balanced": 1000, "full": 10000}
MODES = tuple(MODE_ROWS)


def home_dir() -> Path:
    """Directory for the cache database and artifacts."""
    base = os.environ.get("COMPUTEFIRST_HOME")
    return Path(base).expanduser() if base else Path.home() / ".cache" / "computefirst"


def cache_enabled() -> bool:
    """Caching is opt-in because cached results can contain sample rows from data files."""
    return os.environ.get("COMPUTEFIRST_CACHE") == "1"


def allowed_roots() -> list[Path]:
    """Directories that operations may read from. Defaults to the current directory."""
    raw = os.environ.get("COMPUTEFIRST_ROOTS")
    items = [p for p in raw.split(os.pathsep) if p.strip()] if raw else [os.getcwd()]
    return [Path(p).expanduser().resolve() for p in items]
