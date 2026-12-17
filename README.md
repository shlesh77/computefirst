# ComputeFirst

*Compute locally. Reason intelligently.*

ComputeFirst is a local-first Claude Code plugin. Deterministic code on your machine inspects files, queries tables, extracts document text, does exact math and runs basic statistics. Claude receives a compact, verified result instead of the raw file.

**Status: v0.1, alpha.** 95 automated tests pass on macOS (Apple Silicon, Python 3.13). Claude Code host integration has not been tested end to end. See [VERIFICATION_REPORT.md](VERIFICATION_REPORT.md) before relying on it.

## Quick start

Requires Python 3.11 or newer (DuckDB 2.x does not install on 3.10).

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[stats]"
.venv/bin/computefirst doctor
```

Ask Claude something like "profile sales.csv and total value by region". Claude calls ComputeFirst's `inspect`, `run` and `fetch` tools. You can also use the CLI directly:

```bash
.venv/bin/computefirst inspect data/sales.csv
.venv/bin/computefirst run data.aggregate --args '{"path":"data/sales.csv","group_by":["region"],"metrics":[{"fn":"sum","column":"value"}]}'
.venv/bin/computefirst run math.solve --args '{"equation":"x^2 = 4"}'
```

Each call prints one compact JSON envelope with `status`, `verification`, `checks`, `warnings` and `result`.

## What it does (v0.1)

| Area | Supported |
|---|---|
| Identify | Any file, by content (magic bytes), not by suffix |
| Tables | CSV, TSV, JSON, Parquet, XLSX: profile, aggregate, read-only SQL |
| Documents | PDF with a text layer, DOCX, TXT, Markdown, HTML: extract with page or section locators, search, exact diff |
| Math | Exact arithmetic, simplify, derivative, limit, equation solving with substitution checks |
| Statistics | Describe, one-sample and Welch t-tests, chi-square, OLS (optional `stats` extra) |

Full list, with status per type: [docs/CAPABILITIES.md](docs/CAPABILITIES.md). Not in v0.1: OCR, images, media, archives, legacy Office formats, scientific formats, charts. See [ROADMAP.md](ROADMAP.md).

## Privacy and limits

- Computation is local. Results you send to Claude are not offline.
- No network access in the core. A test blocks sockets and runs every supported operation.
- Files must be under the allowed roots: `COMPUTEFIRST_ROOTS` (default: the current directory).
- No macros, no `eval`, no pickle. Math is parsed with an AST whitelist. SQL is one read-only `SELECT`, and external file access is disabled in the database.
- Caching is off by default (`COMPUTEFIRST_CACHE=1` turns it on), because cached results can contain sample rows.
- Limits: 200 MB per file (`COMPUTEFIRST_MAX_FILE_MB`), 30 s per query (`COMPUTEFIRST_TIMEOUT_S`), 1 GB database memory (`COMPUTEFIRST_DB_MEMORY`), 20 000 characters per inline response (`COMPUTEFIRST_MAX_OUTPUT_CHARS`). Larger output is saved as an artifact and returned by id.

Details: [SECURITY.md](SECURITY.md).

## Token use and benchmarks

Responses are compact by design, and the MCP tool definitions are about 230 tokens by a chars÷4 estimate. In the local benchmark, ComputeFirst's responses were **larger** than a bare stdlib script's printed output for the tasks tested (160 vs 54 estimated tokens for group-by; 210 vs 16 for OLS). The benchmark compares response size and local timing only. It does not measure model tokens, and it omits the tokens a model spends writing the script. Real savings must be measured in a host run. See [VERIFICATION_REPORT.md](VERIFICATION_REPORT.md) and `benchmarks/results/latest.json`.

Reproduce locally: `.venv/bin/python benchmarks/run_benchmarks.py`.

## Troubleshooting

- `UNSUPPORTED ... statistics extra not installed`: `pip install -e ".[stats]"`.
- `path is outside the allowed roots`: set `COMPUTEFIRST_ROOTS` to the folder that holds your files (separate several with `:`).
- `formula cells have no cached value`: the workbook was saved by a tool that did not store computed values. ComputeFirst never recalculates; open and save it in Excel or LibreOffice first.
- Diagnostics: `computefirst doctor`. Set `COMPUTEFIRST_DEBUG=1` to print tracebacks to stderr.

## Development

```bash
.venv/bin/pip install -e ".[stats,dev]"
.venv/bin/pytest -q
.venv/bin/ruff check src tests
.venv/bin/python scripts/gen_capabilities.py
```

Contributions: keep new operations typed, bounded, and tested with synthetic fixtures. Each supported format needs a test, and each claim in the docs needs a test behind it.

## License

MIT. See [LICENSE](LICENSE).
