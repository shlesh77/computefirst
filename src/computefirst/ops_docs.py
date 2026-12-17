"""Document operations: extract text with locators, search, and exact line diff."""

from __future__ import annotations

import difflib
from html.parser import HTMLParser
from pathlib import Path

from .context import Ctx, Op, Outcome
from .errors import OpError
from .identify import sniff

DOC_KINDS = {"pdf", "docx", "text", "markdown", "html"}
Segments = list[tuple[str, str]]  # (locator, text)


def _pdf_segments(path: Path) -> tuple[Segments, list[str]]:
    import pdfplumber
    from pypdf import PdfReader

    try:
        if PdfReader(str(path)).is_encrypted:
            raise OpError("UNSUPPORTED", "PDF is encrypted; passwords are not supported")
    except OpError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise OpError("ERROR", f"could not parse PDF ({type(exc).__name__})") from None
    segments: Segments = []
    empty: list[int] = []
    try:
        with pdfplumber.open(str(path)) as pdf:
            for number, page in enumerate(pdf.pages, 1):
                text = page.extract_text() or ""
                if not text.strip():
                    empty.append(number)
                segments.append((f"page {number}", text))
    except Exception as exc:  # noqa: BLE001
        raise OpError("ERROR", f"could not extract PDF text ({type(exc).__name__})") from None
    warnings = []
    if empty:
        warnings.append(f"no text layer on pages {empty[:30]}; scanned pages need OCR (not in v0.1)")
    return segments, warnings


def _docx_segments(path: Path) -> tuple[Segments, list[str]]:
    from docx import Document

    try:
        document = Document(str(path))
    except Exception as exc:  # noqa: BLE001
        raise OpError("ERROR", f"could not read DOCX ({type(exc).__name__})") from None
    segments: Segments = []
    section = "(start)"
    for number, para in enumerate(document.paragraphs, 1):
        text = para.text
        if not text.strip():
            continue
        style = (para.style.name if para.style is not None else "") or ""
        if style.lower().startswith("heading"):
            section = text.strip()
        segments.append((f"para {number} [{section}]", text))
    for t_index, table in enumerate(document.tables, 1):
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                segments.append((f"table {t_index}", " | ".join(cells)))
    return segments, []


def _text_segments(path: Path, markdown: bool) -> tuple[Segments, list[str]]:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise OpError("UNSUPPORTED", "text file is not valid UTF-8") from None
    segments: Segments = []
    section: str | None = None
    for number, line in enumerate(text.splitlines(), 1):
        if markdown and line.startswith("#"):
            section = line.lstrip("#").strip() or section
        if not line.strip():
            continue
        label = f"line {number}" + (f" [{section}]" if markdown and section else "")
        segments.append((label, line))
    return segments, []


class _HTMLText(HTMLParser):
    BLOCK = {
        "p",
        "div",
        "br",
        "li",
        "tr",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "section",
        "article",
        "table",
        "pre",
        "blockquote",
        "title",
    }

    def __init__(self) -> None:
        super().__init__()
        self.blocks: list[str] = []
        self._buf: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list) -> None:  # type: ignore[override]
        if tag in ("script", "style"):
            self._skip += 1
        if tag in self.BLOCK:
            self.flush()

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style") and self._skip:
            self._skip -= 1
        if tag in self.BLOCK:
            self.flush()

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self._buf.append(data)

    def flush(self) -> None:
        text = " ".join("".join(self._buf).split())
        if text:
            self.blocks.append(text)
        self._buf = []


def _html_segments(path: Path) -> tuple[Segments, list[str]]:
    try:
        source = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise OpError("UNSUPPORTED", "HTML file is not valid UTF-8") from None
    parser = _HTMLText()
    parser.feed(source)
    parser.flush()
    return [(f"block {i}", text) for i, text in enumerate(parser.blocks, 1)], []


def _segments(path: Path, kind: str) -> tuple[Segments, list[str]]:
    if kind == "pdf":
        return _pdf_segments(path)
    if kind == "docx":
        return _docx_segments(path)
    if kind in ("text", "markdown"):
        return _text_segments(path, kind == "markdown")
    if kind == "html":
        return _html_segments(path)
    raise OpError("UNSUPPORTED", f"'{kind}' is not a document type in v0.1")


def _load(ctx: Ctx, name: str = "path") -> tuple[str, Segments, list[str]]:
    path = ctx.path(name)
    kind = sniff(path)
    if kind not in DOC_KINDS:
        raise OpError("UNSUPPORTED", f"'{kind}' is not a document type in v0.1")
    segments, warnings = _segments(path, kind)
    return kind, segments, warnings


def extract(ctx: Ctx) -> Outcome:
    kind, segments, warnings = _load(ctx)
    full = "\n".join(f"[{loc}] {text}" for loc, text in segments)
    limit = ctx.text_limit
    result: dict[str, object] = {
        "kind": kind,
        "segments": len(segments),
        "chars": sum(len(text) for _, text in segments),
    }
    locate = ctx.args["locate"]
    if locate:
        hits = [(loc, text) for loc, text in segments if locate.lower() in loc.lower()]
        if not hits:
            warnings.append(f"no segment matches locate '{locate}'")
        result["matches_total"] = len(hits)
        result["matches"] = [{"loc": loc, "text": text[:limit]} for loc, text in hits[: ctx.row_limit]]
    else:
        result["preview"] = [{"loc": loc, "text": text[:limit]} for loc, text in segments[: ctx.row_limit]]
    partial = any("no text layer" in w for w in warnings)
    checks = [
        f"{kind} text extracted from {len(segments)} segments",
        "full text saved as artifact with locators",
    ]
    return Outcome(result, checks, warnings, "partial" if partial else "internal", text=full)


def search(ctx: Ctx) -> Outcome:
    query = ctx.args["query"]
    if not query.strip():
        raise OpError("VALIDATION_FAILED", "query must not be empty")
    _, segments, warnings = _load(ctx)
    needle = query.lower()
    limit = 20 if ctx.args["max_hits"] is None else ctx.args["max_hits"]
    if limit < 1:
        raise OpError("VALIDATION_FAILED", "max_hits must be at least 1")
    hits: list[dict[str, str]] = []
    total = 0
    for loc, text in segments:
        haystack = text.lower()
        start = 0
        while True:
            index = haystack.find(needle, start)
            if index < 0:
                break
            total += 1
            if len(hits) < limit:
                a = max(0, index - 80)
                b = min(len(text), index + len(query) + 80)
                hits.append({"loc": loc, "snippet": text[a:b]})
            start = index + len(needle)
    if total > limit:
        warnings.append(f"{total} hits; showing the first {limit}")
    return Outcome(
        {"query": query, "total": total, "hits": hits},
        ["case-insensitive literal match"],
        warnings,
        "internal",
    )


def _lines(segments: Segments) -> list[str]:
    out: list[str] = []
    for _, text in segments:
        out.extend(line for line in text.splitlines() if line.strip())
    return out


def _apply_opcodes(a: list[str], b: list[str], ops: list) -> list[str]:
    rebuilt: list[str] = []
    for tag, i1, i2, j1, j2 in ops:
        if tag == "equal":
            rebuilt.extend(a[i1:i2])
        elif tag in ("replace", "insert"):
            rebuilt.extend(b[j1:j2])
    return rebuilt


def diff(ctx: Ctx) -> Outcome:
    _, segs_a, warnings_a = _load(ctx, "path_a")
    _, segs_b, warnings_b = _load(ctx, "path_b")
    lines_a, lines_b = _lines(segs_a), _lines(segs_b)
    matcher = difflib.SequenceMatcher(None, lines_a, lines_b, autojunk=False)
    opcodes = matcher.get_opcodes()
    reconstructed_ok = _apply_opcodes(lines_a, lines_b, opcodes) == lines_b
    diff_lines = list(difflib.unified_diff(lines_a, lines_b, "a", "b", lineterm="", n=1))
    changed = [line for line in diff_lines if line[:1] in ("+", "-") and not line.startswith(("+++", "---"))]
    added = sum(1 for line in changed if line.startswith("+"))
    removed = len(changed) - added
    limit = ctx.text_limit
    result = {
        "added_lines": added,
        "removed_lines": removed,
        "lines_a": len(lines_a),
        "lines_b": len(lines_b),
        "preview": [line[:limit] for line in changed[: ctx.row_limit * 4]],
    }
    warnings = warnings_a + warnings_b
    checks = ["exact line diff (difflib)"]
    verification = "internal"
    if reconstructed_ok:
        checks.append("opcodes rebuild b from a: match")
    else:
        warnings.append("opcode reconstruction mismatch; diff not trusted")
        verification = "unverified"
    return Outcome(result, checks, warnings, verification, text="\n".join(diff_lines))


_PATH = ("str", True, None)

OPS = [
    Op(
        name="doc.extract",
        fn=extract,
        params={"path": _PATH, "locate": ("str", False, None)},
        summary="Extract text from PDF (text layer), DOCX, TXT, MD, HTML with locators. locate=substring of a locator (e.g. 'page 3').",
        file_params=("path",),
    ),
    Op(
        name="doc.search",
        fn=search,
        params={"path": _PATH, "query": ("str", True, None), "max_hits": ("int", False, None)},
        summary="Case-insensitive search with locators and snippets.",
        file_params=("path",),
    ),
    Op(
        name="doc.diff",
        fn=diff,
        params={"path_a": _PATH, "path_b": _PATH},
        summary="Exact line diff between two documents, with a reconstruction check.",
        file_params=("path_a", "path_b"),
    ),
]
