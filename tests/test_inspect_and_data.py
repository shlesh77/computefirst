"""File identification and tabular operations, including xlsx, parquet, json, tsv and edge cases."""

from __future__ import annotations

import json
import statistics

import duckdb
import openpyxl
import pytest
from docx import Document
from helpers import call, make_pdf


def test_identify_common_types(root, sample_csv):
    (root / "data.json").write_text('[{"a": 1}, {"a": 2}]', encoding="utf-8")
    (root / "notes.md").write_text("# Title\n\nbody\n", encoding="utf-8")
    (root / "page.html").write_text("<html><body><p>hi</p></body></html>", encoding="utf-8")
    (root / "plain.txt").write_text("hello world\n", encoding="utf-8")
    (root / "doc.pdf").write_bytes(make_pdf(["Hello"]))
    doc = Document()
    doc.add_paragraph("hello")
    doc.save(root / "doc.docx")
    expected = {
        "sales data.csv": "csv",
        "data.json": "json",
        "notes.md": "markdown",
        "page.html": "html",
        "plain.txt": "text",
        "doc.pdf": "pdf",
        "doc.docx": "docx",
    }
    for name, kind in expected.items():
        env = call("file.inspect", {"path": str(root / name)})
        assert env["status"] in ("SUCCESS", "SUCCESS_WITH_WARNINGS"), name
        assert env["result"]["kind"] == kind, name
        assert len(env["result"]["sha256"]) == 64


def test_suffix_mismatch_is_warned(root):
    path = root / "fake.pdf"
    path.write_text("a,b\n1,2\n", encoding="utf-8")
    env = call("file.inspect", {"path": str(path)})
    assert any("does not match" in w or "looks like" in w for w in env["warnings"])


def test_legacy_office_is_unsupported(root):
    path = root / "old.doc"
    path.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 512)
    env = call("file.inspect", {"path": str(path)})
    assert env["status"] == "UNSUPPORTED"
    assert env["result"]["kind"] == "ole_legacy"


def test_binary_and_non_utf8_are_unsupported(root):
    binary = root / "x.bin"
    binary.write_bytes(b"\x01\x02\x00\x03")
    assert call("file.inspect", {"path": str(binary)})["status"] == "UNSUPPORTED"
    latin = root / "latin.txt"
    latin.write_bytes(b"caf\xe9 au lait " * 50)
    env = call("file.inspect", {"path": str(latin)})
    assert env["result"]["kind"] == "unknown_encoding"


def test_corrupt_zip_is_unsupported(root):
    path = root / "broken.zip"
    path.write_bytes(b"PK\x03\x04" + b"garbage" * 20)
    env = call("file.inspect", {"path": str(path)})
    assert env["status"] == "UNSUPPORTED"


def test_profile_counts_missing_and_duplicates(sample_csv):
    env = call("data.profile", {"path": str(sample_csv)}, mode="balanced")
    result = env["result"]
    assert env["status"] == "SUCCESS_WITH_WARNINGS"
    assert result["rows"] == 5
    assert result["duplicate_rows"] == 1
    missing = {c["name"]: c["missing"] for c in result["columns"]}
    assert missing["value"] == 1
    assert missing["id"] == 0
    assert result["sample"]["rows"][0][0] == 1


def test_aggregate_matches_python_reference(sample_csv):
    env = call(
        "data.aggregate",
        {
            "path": str(sample_csv),
            "group_by": ["cat"],
            "metrics": [{"fn": "sum", "column": "value"}, {"fn": "count"}],
        },
    )
    rows = {r[0]: r[1:] for r in env["result"]["rows"]}
    values_a = [10.5, 20.0, 20.0]  # includes the duplicate row, by design of the fixture
    assert rows["a"][0] == pytest.approx(sum(values_a))
    assert rows["a"][1] == 3
    assert rows["b"][0] == pytest.approx(30.0)  # one missing value excluded
    assert rows["b"][1] == 2
    assert statistics.fmean([10.5, 20.0]) == pytest.approx(15.25)


def test_aggregate_rejects_non_numeric_sum(sample_csv):
    env = call("data.aggregate", {"path": str(sample_csv), "metrics": [{"fn": "sum", "column": "cat"}]})
    assert env["status"] == "VALIDATION_FAILED"


def test_aggregate_rejects_bad_metric_and_limit(sample_csv):
    bad_fn = call("data.aggregate", {"path": str(sample_csv), "metrics": [{"fn": "eval", "column": "value"}]})
    assert bad_fn["status"] == "VALIDATION_FAILED"
    bad_limit = call("data.aggregate", {"path": str(sample_csv), "metrics": [{"fn": "count"}], "limit": 0})
    assert bad_limit["status"] == "VALIDATION_FAILED"


def test_xlsx_formulas_are_reported_not_recalculated(root):
    path = root / "book.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sales"
    ws.append(["item", "qty", "price", "total"])
    for i in range(2, 5):
        ws.append([f"p{i}", i, 2.5, f"=B{i}*C{i}"])
    other = wb.create_sheet("Other")
    other.append(["x"])
    other.append([1])
    wb.save(path)

    env = call("data.profile", {"path": str(path)}, mode="balanced")
    assert env["status"] == "SUCCESS_WITH_WARNINGS"
    assert env["result"]["sheets"] == ["Sales", "Other"]
    assert env["result"]["sheet"] == "Sales"
    assert any("3 formula cells" in c for c in env["checks"])
    assert any("no cached value" in w for w in env["warnings"])
    assert env["result"]["rows"] == 3


def test_xlsx_unknown_sheet_is_rejected(root):
    path = root / "book2.xlsx"
    wb = openpyxl.Workbook()
    wb.active.append(["a"])
    wb.active.append([1])
    wb.save(path)
    env = call("data.profile", {"path": str(path), "sheet": "Nope"})
    assert env["status"] == "VALIDATION_FAILED"
    assert "sheets" in env["result"]["message"]


def test_parquet_and_json_and_tsv_load(root, sample_csv):
    parquet = root / "t.parquet"
    con = duckdb.connect()
    con.execute(f"COPY (SELECT * FROM read_csv('{sample_csv}')) TO '{parquet}' (FORMAT PARQUET)")
    json_path = root / "t.json"
    json_path.write_text(json.dumps([{"a": 1, "b": "x"}, {"a": 2, "b": "y"}]), encoding="utf-8")
    tsv = root / "t.tsv"
    tsv.write_text("a\tb\n1\t2\n3\t4\n", encoding="utf-8")
    assert call("data.profile", {"path": str(parquet)})["result"]["rows"] == 5
    assert call("data.profile", {"path": str(json_path)})["result"]["rows"] == 2
    assert call("data.profile", {"path": str(tsv)})["result"]["rows"] == 2


def test_unicode_and_spaced_paths_work(root):
    path = root / "données été 2024.csv"
    path.write_text("nom,valeur\nélise,3\nzoë,4\n", encoding="utf-8")
    env = call("stats.describe", {"path": str(path), "column": "valeur"})
    assert env["status"] == "SUCCESS"
    assert env["result"]["mean"] == pytest.approx(3.5)


def test_header_only_csv_has_zero_rows(root):
    path = root / "empty.csv"
    path.write_text("a,b\n", encoding="utf-8")
    env = call("data.profile", {"path": str(path)})
    assert env["status"] in ("SUCCESS", "SUCCESS_WITH_WARNINGS")
    assert env["result"]["rows"] == 0


def test_sql_result_is_truncated_with_warning(sample_csv):
    env = call("data.sql", {"path": str(sample_csv), "sql": "SELECT * FROM data", "limit": 2})
    assert env["result"]["truncated"] is True
    assert len(env["result"]["rows"]) == 2
    assert env["status"] == "SUCCESS_WITH_WARNINGS"
