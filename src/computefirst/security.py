"""Path confinement, read-only SQL validation and hashing."""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

from . import config
from .errors import OpError

# Keywords that have no place in a read-only, single-table SELECT. External access is
# also disabled in the database, so this is defence in depth, not the only control.
_SQL_FORBIDDEN = re.compile(
    r"\b(attach|detach|copy|install|load|pragma|set|reset|export|import|create|insert|"
    r"update|delete|drop|alter|call|checkpoint|vacuum|begin|commit|rollback|use|glob|"
    r"read_\w*|parquet_\w*|sniff_\w*|http\w*|s3|secret\w*)\b",
    re.IGNORECASE,
)


def resolve_input(value: object) -> Path:
    """Resolve a user path, following symlinks, and confine it to the allowed roots."""
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise OpError("VALIDATION_FAILED", "invalid path")
    candidate = Path(value).expanduser()
    if not candidate.is_absolute():
        candidate = Path.cwd() / candidate
    try:
        real = candidate.resolve(strict=True)
    except FileNotFoundError:
        raise OpError("ERROR", "file not found") from None
    except (OSError, RuntimeError):
        raise OpError("ERROR", "path cannot be resolved") from None
    if not real.is_file():
        raise OpError("VALIDATION_FAILED", "path is not a regular file")
    if not any(real.is_relative_to(root) for root in config.allowed_roots()):
        raise OpError("VALIDATION_FAILED", "path is outside the allowed roots (set COMPUTEFIRST_ROOTS)")
    size = real.stat().st_size
    if size > config.MAX_FILE_BYTES:
        raise OpError("VALIDATION_FAILED", f"file is {size} bytes; limit is {config.MAX_FILE_BYTES}")
    if not os.access(real, os.R_OK):
        raise OpError("ERROR", "permission denied")
    return real


def validate_select_sql(sql: object) -> str:
    """Accept one SELECT or WITH statement over the table `data`; reject everything else."""
    if not isinstance(sql, str) or not sql.strip():
        raise OpError("VALIDATION_FAILED", "sql must be a non-empty string")
    if len(sql) > config.MAX_SQL_CHARS:
        raise OpError("VALIDATION_FAILED", "sql is too long")
    text = sql.strip()
    if any(token in text for token in (";", "--", "/*", "*/", "\x00")):
        raise OpError("VALIDATION_FAILED", "sql must be one statement without comments or ';'")
    if not re.match(r"(?is)^(select|with)\b", text):
        raise OpError("VALIDATION_FAILED", "only SELECT or WITH queries are allowed")
    if _SQL_FORBIDDEN.search(text):
        raise OpError("VALIDATION_FAILED", "sql uses a keyword not allowed in read-only queries")
    return text


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()
