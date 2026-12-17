"""In-memory DuckDB access: load a file into table `data`, lock external access, run queries."""

from __future__ import annotations

import csv
import re
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Any

import duckdb

from . import config
from .errors import OpError


def lit(value: str) -> str:
    """SQL string literal. Only used for values we construct, never for raw user SQL."""
    return "'" + value.replace("'", "''") + "'"


def qid(name: str) -> str:
    """Quoted SQL identifier."""
    return '"' + str(name).replace('"', '""') + '"'


def open_db() -> duckdb.DuckDBPyConnection:
    if not re.fullmatch(r"\d+(MB|GB)", config.DB_MEMORY):
        raise OpError("ERROR", "COMPUTEFIRST_DB_MEMORY must look like 512MB or 1GB")
    con = duckdb.connect(":memory:")
    con.execute("SET autoinstall_known_extensions=false")
    con.execute("SET autoload_known_extensions=false")
    con.execute(f"SET memory_limit='{config.DB_MEMORY}'")
    return con


def lock_db(con: duckdb.DuckDBPyConnection) -> None:
    """Disable external file/network access and freeze the configuration.

    Order matters: the setting must be changed before the configuration is locked.
    """
    con.execute("SET enable_external_access=false")
    con.execute("SET lock_configuration=true")


def query(
    con: duckdb.DuckDBPyConnection, sql: str, timeout: float | None = None
) -> tuple[list[str], list[list[Any]]]:
    limit = config.OP_TIMEOUT_S if timeout is None else timeout
    timer = threading.Timer(limit, con.interrupt)
    timer.start()
    try:
        cursor = con.execute(sql)
        rows = [list(r) for r in cursor.fetchall()]
        names = [d[0] for d in cursor.description] if cursor.description else []
        return names, rows
    except duckdb.InterruptException:
        raise OpError("ERROR", f"query exceeded the {limit:g}s time limit") from None
    except duckdb.Error as exc:
        first = str(exc).splitlines()[0][:300] if str(exc) else "unknown error"
        raise OpError("VALIDATION_FAILED", f"query failed: {first}") from None
    finally:
        timer.cancel()


def load_table(
    con: duckdb.DuckDBPyConnection, path: Path, kind: str, sheet: str | None = None
) -> dict[str, Any]:
    """Materialise the file as table `data`. Returns sheet info, checks and warnings."""
    info: dict[str, Any] = {"sheets": None, "sheet": None, "checks": [], "warnings": []}
    source = lit(str(path))
    if kind in ("csv", "tsv"):
        delim = "\t" if kind == "tsv" else ","
        query(
            con,
            f"CREATE TABLE data AS SELECT * FROM read_csv({source}, delim={lit(delim)}, header=true, auto_detect=true)",
        )
        info["checks"].append(f"{kind} read by DuckDB CSV reader; types auto-detected")
    elif kind == "json":
        query(con, f"CREATE TABLE data AS SELECT * FROM read_json_auto({source})")
        info["checks"].append("json read by DuckDB JSON reader")
    elif kind == "parquet":
        query(con, f"CREATE TABLE data AS SELECT * FROM read_parquet({source})")
        info["checks"].append("parquet read by DuckDB Parquet reader")
    elif kind == "xlsx":
        _load_xlsx(con, path, sheet, info)
    else:
        raise OpError("UNSUPPORTED", f"cannot load '{kind}' as a table")
    return info


def _load_xlsx(con: duckdb.DuckDBPyConnection, path: Path, sheet: str | None, info: dict[str, Any]) -> None:
    from openpyxl import load_workbook

    try:
        wb_formulas = load_workbook(path, read_only=True, data_only=False)
        wb_values = load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001 - parser errors are reported, not raised
        raise OpError("ERROR", f"could not read workbook ({type(exc).__name__})") from None
    tmpdir = Path(tempfile.mkdtemp(prefix="computefirst-"))
    try:
        names = list(wb_values.sheetnames)
        info["sheets"] = names
        target = sheet or names[0]
        if target not in names:
            raise OpError("VALIDATION_FAILED", f"sheet '{target}' not found; sheets: {names[:20]}")
        info["sheet"] = target
        ws_values = wb_values[target]
        ws_formulas = wb_formulas[target]
        csv_path = tmpdir / "sheet.csv"
        formulas = 0
        uncached = 0
        header: list[str] | None = None
        with csv_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            for row_v, row_f in zip(
                ws_values.iter_rows(values_only=True), ws_formulas.iter_rows(values_only=True), strict=False
            ):
                for cell_f, cell_v in zip(row_f, row_v, strict=False):
                    if isinstance(cell_f, str) and cell_f.startswith("="):
                        formulas += 1
                        if cell_v is None:
                            uncached += 1
                if header is None:
                    header = _unique_header(row_v)
                    writer.writerow(header)
                    continue
                writer.writerow(
                    [
                        "" if v is None else v
                        for v in (list(row_v) + [None] * (len(header) - len(row_v)))[: len(header)]
                    ]
                )
        if header is None:
            raise OpError("VALIDATION_FAILED", "sheet is empty")
        query(
            con,
            f"CREATE TABLE data AS SELECT * FROM read_csv({lit(str(csv_path))}, header=true, auto_detect=true)",
        )
        info["checks"].append(
            f"sheet '{target}': {formulas} formula cells; cached values used, nothing recalculated"
        )
        if uncached:
            info["warnings"].append(f"{uncached} formula cells have no cached value and are empty in results")
    finally:
        wb_formulas.close()
        wb_values.close()
        shutil.rmtree(tmpdir, ignore_errors=True)


def _unique_header(row: tuple[Any, ...]) -> list[str]:
    seen: dict[str, int] = {}
    names: list[str] = []
    for i, cell in enumerate(row, 1):
        base = str(cell).strip() if cell is not None and str(cell).strip() else f"column_{i}"
        count = seen.get(base, 0)
        seen[base] = count + 1
        names.append(base if count == 0 else f"{base}_{count + 1}")
    return names
