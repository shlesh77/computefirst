"""Bounded error type. Every failure maps to one status code."""

from __future__ import annotations


class OpError(Exception):
    def __init__(self, status: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
