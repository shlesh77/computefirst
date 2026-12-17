"""Document extraction, search, diff; exact math; statistics checked against references."""

from __future__ import annotations

import math

import pytest
import scipy.stats as st
from docx import Document
from helpers import call, make_pdf

from computefirst import config

# ---------- documents ----------


def test_pdf_extract_locators_and_blank_page(root):
    path = root / "report.pdf"
    path.write_bytes(make_pdf(["ComputeFirst page one", "", "Page three text"]))
    env = call("doc.extract", {"path": str(path), "locate": "page 1"})
    assert env["status"] == "SUCCESS_WITH_WARNINGS"
    assert "ComputeFirst page one" in env["result"]["matches"][0]["text"]
    assert any("no text layer on pages [2]" in w for w in env["warnings"])
    assert env["verification"] == "partial"
    assert env["result"]["segments"] == 3


def test_pdf_retrieval_by_page_via_artifact(root):
    path = root / "pages.pdf"
    path.write_bytes(make_pdf(["alpha", "beta", "gamma"]))
    from computefirst.registry import fetch_artifact

    env = call("doc.extract", {"path": str(path)})
    assert env["artifact_id"]
    chunk = fetch_artifact(env["artifact_id"], "1:3")
    assert chunk["status"] == "SUCCESS"
    assert "[page 2] beta" in chunk["result"]["text"]


def test_encrypted_pdf_is_unsupported(root):
    from pypdf import PdfReader, PdfWriter

    plain = root / "plain.pdf"
    plain.write_bytes(make_pdf(["secret words"]))
    writer = PdfWriter()
    for page in PdfReader(str(plain)).pages:
        writer.add_page(page)
    writer.encrypt("pw-for-test")
    locked = root / "locked.pdf"
    with locked.open("wb") as fh:
        writer.write(fh)
    env = call("doc.extract", {"path": str(locked)})
    assert env["status"] == "UNSUPPORTED"


def test_docx_sections_and_table(root):
    path = root / "paper.docx"
    doc = Document()
    doc.add_heading("Methods", level=1)
    doc.add_paragraph("We sampled 40 people.")
    doc.add_heading("Results", level=1)
    doc.add_paragraph("Effect was large.")
    table = doc.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "group"
    table.rows[0].cells[1].text = "n"
    doc.save(path)
    env = call("doc.extract", {"path": str(path), "locate": "Methods"})
    assert env["status"] == "SUCCESS"
    # locate matches the section label, so the heading and the body paragraph under it both come back
    assert "We sampled 40 people." in [m["text"] for m in env["result"]["matches"]]
    search = call("doc.search", {"path": str(path), "query": "LARGE"})
    assert search["result"]["total"] == 1
    assert search["result"]["hits"][0]["loc"].startswith("para")


def test_html_strips_scripts_and_styles(root):
    path = root / "page.html"
    path.write_text(
        "<html><head><style>p{color:red}</style><script>secret()</script></head>"
        "<body><h1>Title</h1><p>Visible words here.</p></body></html>",
        encoding="utf-8",
    )
    env = call("doc.extract", {"path": str(path)}, mode="balanced")
    text = " ".join(p["text"] for p in env["result"]["preview"])
    assert "Visible words here." in text
    assert "secret()" not in text
    assert "color:red" not in text


def test_markdown_search_counts_all_hits(root):
    path = root / "notes.md"
    path.write_text("# A\nalpha beta\n## B\nAlpha again, ALPHA!\n", encoding="utf-8")
    env = call("doc.search", {"path": str(path), "query": "alpha"})
    assert env["result"]["total"] == 3
    assert env["status"] == "SUCCESS"


def test_diff_counts_and_reconstruction(root):
    a = root / "a.txt"
    b = root / "b.txt"
    a.write_text("one\ntwo\nthree\n", encoding="utf-8")
    b.write_text("one\n2\nthree\nfour\n", encoding="utf-8")
    env = call("doc.diff", {"path_a": str(a), "path_b": str(b)})
    assert env["result"]["added_lines"] == 2
    assert env["result"]["removed_lines"] == 1
    assert any("rebuild b from a: match" in c for c in env["checks"])
    assert env["artifact_id"]


def test_non_utf8_text_is_unsupported(root):
    path = root / "bad.txt"
    path.write_bytes(b"caf\xe9\n" * 3)
    assert call("doc.extract", {"path": str(path)})["status"] == "UNSUPPORTED"


def test_overflow_saves_full_result_and_fetch_recovers_it(root, monkeypatch, sample_csv):
    from computefirst.registry import fetch_artifact

    monkeypatch.setattr(config, "MAX_OUTPUT_CHARS", 200)
    env = call("data.profile", {"path": str(sample_csv)})
    assert env["result"]["truncated"] is True
    assert env["status"] == "SUCCESS_WITH_WARNINGS"
    chunk = fetch_artifact(env["full_artifact_id"], "1:50")
    assert '"duplicate_rows":1' in chunk["result"]["text"]


def test_bad_artifact_ids_are_rejected():
    from computefirst.registry import fetch_artifact

    assert fetch_artifact("../../etc/passwd")["status"] == "VALIDATION_FAILED"
    assert fetch_artifact("0" * 24, "1:5")["status"] == "ERROR"
    assert fetch_artifact("0" * 24, "5:1")["status"] == "VALIDATION_FAILED"


# ---------- math ----------


def test_exact_arithmetic_and_constants():
    assert call("math.eval", {"expression": "1/3 + 1/6"})["result"]["exact"] == "1/2"
    assert call("math.eval", {"expression": "2^10"})["result"]["numeric"] == 1024.0
    assert call("math.eval", {"expression": "sqrt(8)"})["result"]["exact"] == "2*sqrt(2)"
    assert call("math.eval", {"expression": "pi/2"})["result"]["numeric"] == pytest.approx(math.pi / 2)
    assert call("math.eval", {"expression": "e^1"})["result"]["numeric"] == pytest.approx(math.e)


def test_derivative_is_checked_numerically():
    env = call("math.eval", {"expression": "x^3", "mode": "diff"})
    assert env["result"]["exact"] == "3*x**2"
    assert env["verification"] == "independent"


def test_limit_sin_over_x():
    env = call("math.eval", {"expression": "sin(x)/x", "mode": "limit", "point": "0"})
    assert env["result"]["exact"] == "1"
    assert env["verification"] == "independent"


def test_solve_verifies_roots():
    env = call("math.solve", {"equation": "x^2 - 4 = 0"})
    values = sorted(r["numeric"] for r in env["result"]["roots"])
    assert values == [-2.0, 2.0]
    assert all(r["residual_ok"] for r in env["result"]["roots"])
    assert env["verification"] == "internal"


def test_solve_complex_roots():
    env = call("math.solve", {"equation": "x^2 + 1 = 0"})
    assert env["result"]["count"] == 2
    assert env["status"] == "SUCCESS"


def test_solve_with_parameters_is_partial():
    env = call("math.solve", {"equation": "a*x - b = 0"})
    assert env["result"]["parameters"] == ["a", "b"]
    assert env["verification"] == "internal" or env["verification"] == "partial"


def test_syntax_and_mode_errors_are_validation_failures():
    assert call("math.eval", {"expression": "1 +"})["status"] == "VALIDATION_FAILED"
    assert call("math.eval", {"expression": "x", "mode": "integrate"})["status"] == "VALIDATION_FAILED"
    assert call("math.solve", {"equation": "x = 1 = 2"})["status"] == "VALIDATION_FAILED"


# ---------- statistics ----------


def _write_groups(root, a, b):
    path = root / "groups.csv"
    lines = ["grp,val"] + [f"a,{v}" for v in a] + [f"b,{v}" for v in b]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(path)


def test_describe_matches_python_reference(sample_csv):
    env = call("stats.describe", {"path": str(sample_csv), "column": "score"})
    assert env["verification"] == "independent"
    assert env["result"]["mean"] == pytest.approx(3.6)
    assert env["result"]["n"] == 5


def test_one_sample_t_matches_hand_and_scipy(root):
    path = root / "one.csv"
    path.write_text("x\n1\n2\n3\n4\n5\n", encoding="utf-8")
    env = call("stats.ttest", {"path": str(path), "column": "x", "mu": 0.0})
    expected_t = 3 / (math.sqrt(2.5) / math.sqrt(5))  # hand calculation
    assert env["result"]["t"] == pytest.approx(expected_t, rel=1e-12)
    ref = st.ttest_1samp([1, 2, 3, 4, 5], 0.0)
    assert env["result"]["p_value"] == pytest.approx(float(ref.pvalue), rel=1e-9)
    assert env["verification"] == "independent"


def test_welch_t_matches_scipy(root):
    a = [1, 2, 3, 4, 5]
    b = [2, 4, 6, 8, 10, 12]
    path = _write_groups(root, a, b)
    env = call("stats.ttest", {"path": path, "column": "val", "group": "grp"})
    ref = st.ttest_ind(a, b, equal_var=False)
    assert env["result"]["t"] == pytest.approx(float(ref.statistic), rel=1e-9)
    assert env["result"]["p_value"] == pytest.approx(float(ref.pvalue), rel=1e-9)
    assert env["verification"] == "independent"


def test_ttest_needs_explicit_groups_when_more_than_two_levels(root):
    path = root / "three.csv"
    path.write_text("g,v\na,1\nb,2\nc,3\nc,4\n", encoding="utf-8")
    env = call("stats.ttest", {"path": str(path), "column": "v", "group": "g"})
    assert env["status"] == "VALIDATION_FAILED"
    env2 = call(
        "stats.ttest", {"path": str(path), "column": "v", "group": "g", "group_a": "a", "group_b": "c"}
    )
    assert env2["status"] == "VALIDATION_FAILED"  # group a has one value only


def test_chi2_2x2_matches_scipy_with_yates(root):
    rows = ["g,o"] + ["x,yes"] * 10 + ["x,no"] * 20 + ["y,yes"] * 30 + ["y,no"] * 40
    path = root / "tab.csv"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    env = call("stats.chi2", {"path": str(path), "col_a": "g", "col_b": "o"})
    ref = st.chi2_contingency([[10, 20], [30, 40]], correction=True)
    assert env["result"]["statistic"] == pytest.approx(float(ref.statistic), rel=1e-9)
    assert env["result"]["p_value"] == pytest.approx(float(ref.pvalue), rel=1e-9)
    assert env["result"]["yates_correction"] is True


def test_chi2_3x2_without_correction(root):
    rows = ["g,o"] + ["a,p"] * 12 + ["a,q"] * 8 + ["b,p"] * 5 + ["b,q"] * 15 + ["c,p"] * 9 + ["c,q"] * 11
    path = root / "tab3.csv"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    env = call("stats.chi2", {"path": str(path), "col_a": "g", "col_b": "o"})
    table = [[12, 8], [5, 15], [9, 11]]
    ref = st.chi2_contingency(table, correction=False)
    assert env["result"]["statistic"] == pytest.approx(float(ref.statistic), rel=1e-9)
    assert env["result"]["df"] == 2


def test_ols_recovers_known_coefficients(root):
    lines = ["y,x1,x2"]
    for i in range(1, 30):
        x1 = i
        x2 = (i * 7) % 5
        lines.append(f"{2 + 3 * x1 - 1.5 * x2},{x1},{x2}")
    path = root / "ols.csv"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    env = call("stats.ols", {"path": str(path), "y": "y", "x": ["x1", "x2"]})
    coefs = {c["term"]: c["estimate"] for c in env["result"]["coefficients"]}
    assert coefs["const"] == pytest.approx(2.0, abs=1e-8)
    assert coefs["x1"] == pytest.approx(3.0, abs=1e-8)
    assert coefs["x2"] == pytest.approx(-1.5, abs=1e-8)
    assert env["verification"] == "independent"


def test_ols_excludes_missing_rows_and_reports_it(root):
    path = root / "missing.csv"
    path.write_text("y,x\n1,1\n3,2\n,3\n7,4\n9,5\n11,6\n", encoding="utf-8")
    env = call("stats.ols", {"path": str(path), "y": "y", "x": ["x"], "robust": True})
    assert env["result"]["excluded_rows"] == 1
    assert env["result"]["se"] == "HC1"
    assert env["status"] == "SUCCESS_WITH_WARNINGS"


def test_ols_rejects_collinear_predictors(root):
    path = root / "col.csv"
    path.write_text("y,x1,x2\n1,1,2\n2,2,4\n3,3,6\n4,4,8\n5,5,10\n", encoding="utf-8")
    env = call("stats.ols", {"path": str(path), "y": "y", "x": ["x1", "x2"]})
    assert env["status"] == "VALIDATION_FAILED"
    assert "rank deficient" in env["result"]["message"]


def test_ols_rejects_non_numeric_predictor(sample_csv):
    env = call("stats.ols", {"path": str(sample_csv), "y": "value", "x": ["cat"]})
    assert env["status"] == "VALIDATION_FAILED"
