"""file.inspect: identify a file by content and list the operations that support it."""

from __future__ import annotations

from pathlib import Path

from .context import Ctx, Op, Outcome
from .errors import OpError
from .identify import SUPPORT, sniff
from .security import sha256_file

_EXPECTED_BY_SUFFIX = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".xlsx": "xlsx",
    ".tsv": "tsv",
    ".parquet": "parquet",
}


def _pdf_info(path: Path) -> tuple[bool, int | None]:
    from pypdf import PdfReader

    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            return True, None
        return False, len(reader.pages)
    except Exception as exc:  # noqa: BLE001 - any parser failure becomes ERROR
        raise OpError("ERROR", f"could not parse PDF ({type(exc).__name__})") from None


def _xlsx_sheets(path: Path) -> list[str]:
    from openpyxl import load_workbook

    try:
        wb = load_workbook(path, read_only=True)
        try:
            return list(wb.sheetnames)
        finally:
            wb.close()
    except Exception as exc:  # noqa: BLE001
        raise OpError("ERROR", f"could not read workbook ({type(exc).__name__})") from None


def _inspect(ctx: Ctx) -> Outcome:
    path = ctx.path()
    kind = sniff(path)
    details: dict[str, object] = {}
    warnings: list[str] = []
    status = None
    if kind == "pdf":
        encrypted, pages = _pdf_info(path)
        if encrypted:
            kind = "pdf_encrypted"
            warnings.append("PDF is encrypted; passwords are not supported")
        else:
            details["pages"] = pages
    elif kind == "xlsx":
        details["sheets"] = _xlsx_sheets(path)
    operations = SUPPORT.get(kind, ())
    if not operations:
        status = "UNSUPPORTED"
        warnings.append(f"no ComputeFirst operation for '{kind}' in v0.1")
    expected = _EXPECTED_BY_SUFFIX.get(path.suffix.lower())
    if expected and expected != kind and not kind.startswith("pdf_"):
        warnings.append(f"suffix {path.suffix} but content looks like {kind}")
    result = {
        "kind": kind,
        "size_bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "details": details,
        "operations": list(operations),
    }
    return Outcome(result, ["type from magic bytes", "sha256 of full content"], warnings, "internal", status)


OPS = [
    Op(
        name="file.inspect",
        fn=_inspect,
        params={"path": ("str", True, None)},
        summary="Identify a file by content: type, size, sha256, pages or sheets, supported operations.",
        file_params=("path",),
        cacheable=False,
    )
]
