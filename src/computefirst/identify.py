"""Identify file types from content (magic bytes first), and map types to operations."""

from __future__ import annotations

import zipfile
from pathlib import Path

from . import config
from .errors import OpError

DOC_OPS = ("doc.extract", "doc.search", "doc.diff")
TABULAR_OPS = (
    "data.profile",
    "data.aggregate",
    "data.sql",
    "stats.describe",
    "stats.ttest",
    "stats.chi2",
    "stats.ols",
)
TABULAR_KINDS = {"csv", "tsv", "json", "parquet", "xlsx"}

SUPPORT: dict[str, tuple[str, ...]] = {
    "csv": TABULAR_OPS,
    "tsv": TABULAR_OPS,
    "json": TABULAR_OPS,
    "parquet": TABULAR_OPS,
    "xlsx": TABULAR_OPS,
    "pdf": DOC_OPS,
    "docx": DOC_OPS,
    "text": DOC_OPS,
    "markdown": DOC_OPS,
    "html": DOC_OPS,
}

_SUFFIX_KINDS = {
    ".csv": "csv",
    ".tsv": "tsv",
    ".json": "json",
    ".jsonl": "json",
    ".ndjson": "json",
    ".md": "markdown",
    ".markdown": "markdown",
    ".html": "html",
    ".htm": "html",
    ".txt": "text",
}
_IMAGE_MAGIC = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a")


def sniff(path: Path) -> str:
    """Return a coarse type name such as 'csv', 'xlsx', 'pdf', 'docx' or 'binary'."""
    with path.open("rb") as fh:
        head = fh.read(8192)
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"PK\x03\x04"):
        return _zip_kind(path)
    if head.startswith(b"PAR1"):
        return "parquet"
    if head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "ole_legacy"
    if head.startswith(_IMAGE_MAGIC):
        return "image"
    if b"\x00" in head:
        return "binary"
    try:
        head.decode("utf-8")
    except UnicodeDecodeError as exc:
        if exc.end < len(head):  # a multi-byte character cut at the chunk edge is fine
            return "unknown_encoding"
    suffix = path.suffix.lower()
    if suffix in _SUFFIX_KINDS:
        return _SUFFIX_KINDS[suffix]
    lead = head.lstrip().lower()
    if lead.startswith((b"<!doctype html", b"<html")):
        return "html"
    if lead[:1] in (b"{", b"["):
        return "json"
    return "text"


def _zip_kind(path: Path) -> str:
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        return "corrupt_zip"
    with archive:
        declared = sum(info.file_size for info in archive.infolist())
        if declared > config.MAX_ZIP_UNCOMPRESSED:
            raise OpError("VALIDATION_FAILED", "archive declares more data than the limit")
        names = set(archive.namelist())
    if "word/document.xml" in names:
        return "docx"
    if "xl/workbook.xml" in names:
        return "xlsx"
    return "zip"
