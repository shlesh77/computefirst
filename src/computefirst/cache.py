"""SQLite result cache. Opt-in (COMPUTEFIRST_CACHE=1). Keys include input hashes and versions."""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import closing
from typing import Any

from . import config


def _connect() -> sqlite3.Connection:
    config.home_dir().mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(config.home_dir() / "cache.sqlite")
    con.execute(
        "CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, value TEXT NOT NULL, created REAL NOT NULL)"
    )
    return con


def get(key: str) -> dict[str, Any] | None:
    with closing(_connect()) as con:
        row = con.execute("SELECT value, created FROM cache WHERE key = ?", (key,)).fetchone()
    if row is None or time.time() - row[1] > config.CACHE_TTL_S:
        return None
    return json.loads(row[0])


def put(key: str, envelope: dict[str, Any]) -> None:
    value = json.dumps(envelope, separators=(",", ":"), default=str)
    with closing(_connect()) as con, con:
        con.execute(
            "INSERT OR REPLACE INTO cache (key, value, created) VALUES (?, ?, ?)",
            (key, value, time.time()),
        )


def status() -> dict[str, Any]:
    with closing(_connect()) as con:
        count, size = con.execute("SELECT count(*), coalesce(sum(length(value)), 0) FROM cache").fetchone()
    return {"entries": count, "bytes": size, "enabled": config.cache_enabled(), "dir": str(config.home_dir())}


def clear() -> int:
    with closing(_connect()) as con, con:
        return con.execute("DELETE FROM cache").rowcount
