"""Local artifact store for full results and extracted text. IDs are hex, never paths."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from typing import Any

from . import config
from .errors import OpError

_ID = re.compile(r"[0-9a-f]{24}")


def _dir() -> Path:
    path = config.home_dir() / "artifacts"
    path.mkdir(parents=True, exist_ok=True)
    return path


def save(artifact_id: str, text: str, ext: str) -> None:
    target = _dir() / f"{artifact_id}.{ext}"
    fd, tmp = tempfile.mkstemp(dir=str(_dir()), prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.chmod(tmp, 0o600)
    os.replace(tmp, target)


def read_lines(artifact_id: Any, start: int, end: int) -> dict[str, Any]:
    if not isinstance(artifact_id, str) or not _ID.fullmatch(artifact_id):
        raise OpError("VALIDATION_FAILED", "invalid artifact id")
    path = None
    for ext in ("txt", "json"):
        candidate = _dir() / f"{artifact_id}.{ext}"
        if candidate.exists():
            path = candidate
            break
    if path is None:
        raise OpError("ERROR", "artifact not found (it may have been cleared)")
    lines = path.read_text(encoding="utf-8").splitlines()
    total = len(lines)
    stop = min(end, total)
    chunk: list[str] = []
    chars = 0
    last = start - 1
    for index in range(start - 1, stop):
        line = lines[index]
        if chunk and chars + len(line) + 1 > config.MAX_OUTPUT_CHARS:
            break
        chunk.append(line)
        chars += len(line) + 1
        last = index + 1
    next_range = f"{last + 1}:{stop}" if last < stop else None
    return {
        "artifact_id": artifact_id,
        "lines": [start, last],
        "total_lines": total,
        "text": "\n".join(chunk),
        "next_range": next_range,
    }
