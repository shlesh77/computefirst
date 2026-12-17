"""Shared dataclasses: operation definitions, call context and outcomes."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import config


@dataclass
class Outcome:
    """What an operation returns. The registry wraps it in the response envelope."""

    result: dict[str, Any]
    checks: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    verification: str = "internal"  # independent | internal | partial | unverified
    status: str | None = None  # None means SUCCESS or SUCCESS_WITH_WARNINGS
    text: str | None = None  # full text, saved locally as an artifact


@dataclass
class Ctx:
    mode: str
    args: dict[str, Any]
    paths: dict[str, Path] = field(default_factory=dict)

    @property
    def row_limit(self) -> int:
        return config.MODE_ROWS[self.mode]

    @property
    def text_limit(self) -> int:
        return config.MODE_TEXT[self.mode]

    def path(self, name: str = "path") -> Path:
        return self.paths[name]


@dataclass(frozen=True)
class Op:
    name: str
    fn: Callable[[Ctx], Outcome]
    params: dict[str, tuple[str, bool, Any]]  # name -> (type, required, default)
    summary: str
    file_params: tuple[str, ...] = ()
    cacheable: bool = True
