# Verification report: ComputeFirst 0.1.0

Environment: macOS 27.2 (Darwin), Apple Silicon, Python 3.13.11. Two virtual environments: the development venv (`.venv`) and a fresh one (clean install with `[stats,dev]`).

## Commands and results

| Command | Result |
|---|---|
| `pip install -e ".[stats,dev]"` in a fresh venv | installed, no errors |
| `computefirst doctor` | SUCCESS, 13 operations, stats extra available |
| `pytest -q` (fresh venv) | **95 passed, 0 failed, 0 skipped** (22 s) |
| `pytest -q` (development venv) | 95 passed (4 s) |
| `ruff check src tests` | All checks passed |
| `python scripts/gen_capabilities.py` | wrote `docs/CAPABILITIES.md` |
| `python benchmarks/run_benchmarks.py` | completed, 5 repeats per task; see below |

Bugs found and fixed during verification: DuckDB rows as tuples broke cache equality (now lists); an explicit `limit: 0` was silently replaced by the default (now validated); a DOCX locate test asserted the wrong match (behaviour kept, test corrected); lint findings (`zip` strictness, unused variable).

## Test coverage by area

| File | Tests | Covers |
|---|---|---|
| `test_security.py` | 42 | path confinement, symlinks, traversal, size limit, 16 blocked SQL statements, DB lock, 11 blocked expressions, unknown args, batch nesting, prompt-injection text as data, declared zip bomb, query timeout |
| `test_inspect_and_data.py` | 15 | type detection for 7 formats, suffix mismatch, legacy/binary/encoding/corrupt cases, profile counts, aggregate vs Python reference, XLSX formulas and sheets, Parquet/JSON/TSV, Unicode and spaced paths, empty file |
| `test_docs_math_stats.py` | 27 | PDF locators and blank pages, encrypted PDF, DOCX sections and tables, HTML script stripping, search, diff reconstruction, artifact overflow and fetch, math exact values and checks, t-tests and chi-square vs scipy, OLS vs known coefficients, collinearity |
| `test_cache_cli_mcp.py` | 11 | cache hit/miss/invalidation/expiry, CLI JSON and exit codes, help, batch, no-network run, MCP handshake, three tools, tool-definition budget |

Accuracy references: hand calculation for one-sample t; scipy for Welch t, chi-square (with and without Yates), one-sample t p-value; numpy least squares for OLS coefficients; known exact coefficients (2, 3, -1.5) for OLS; Python `statistics` for descriptives.

## Measured

- **Tool definitions:** 921 characters for the three MCP tools, about 230 tokens by chars÷4 (estimate). Budget target was 1,000.
- **Skill file:** `SKILL.md` is 1,064 characters, about 265 tokens by chars÷4 (estimate). Budget target was 300.
- **Local timing** (`benchmarks/results/latest.json`, median of 5, subprocess per run):

| Task | ComputeFirst wall | Baseline script wall | ComputeFirst response (est. tokens) | Baseline response (est. tokens) |
|---|---|---|---|---|
| Group-by sum on 100k rows | 0.28 s | 0.11 s | 160 | 54 |
| OLS on 5k rows | 1.22 s | 0.06 s | 210 | 16 |
| Symbolic cubic solve | 0.24 s | not run | 95 | — |

## What these numbers do not show

- **No token savings are demonstrated.** On response size alone, ComputeFirst returned *more* tokens than the bare baseline script output in both comparable tasks. The baseline omits the tokens a model would spend writing that script and the Bash round trip, and the ComputeFirst numbers include structured status, checks and warnings. Real savings need a host run with model-reported usage, which has not been done.
- The baseline for OLS uses numpy, which is not in the stdlib-only baseline set, so timings are not identical in setup cost.
- Wall times include interpreter start-up. OLS includes the statsmodels import (about 1 s), which is why it is slower than the baseline.
- RSS is not reported: `ru_maxrss` for children is cumulative across runs and was dropped from the summary.

## Security evidence

Covered by automated tests (see SECURITY.md). Not covered: OS-level sandboxing (none is provided), fuzzing, and third-party audit. Known limit: declared archive sizes can be forged.

## Platforms and install methods tested

- Tested locally: macOS Apple Silicon, Python 3.13.11, editable install in a fresh venv.
- CI (GitHub Actions, private repo `shlesh77/computefirst`): matrix of ubuntu-latest, macos-latest, windows-latest × Python 3.11 and 3.13. Results are recorded in the Cross-platform CI section below.
- **Python 3.10 is not supported.** The first CI run failed on 3.10 because DuckDB 2.x has no 3.10 wheels, so `requires-python` is now `>=3.11`.
- **Not tested:** macOS Intel, Python 3.12 (not in the CI matrix).

## Host integration

- The MCP server was exercised through the official MCP Python client over stdio (protocol-level test).
- **Not tested:** installation as a Claude Code plugin in a real Claude Code session. The plugin manifest `.claude-plugin/plugin.json` and `.mcp.json` follow the documented layout (manifest in `.claude-plugin/`, components at the plugin root). The `.mcp.json` runs `computefirst serve`, so the package must be on the PATH of the environment that launches Claude Code. `CLAUDE_PLUGIN_ROOT` is not used.
- `.claude-plugin/marketplace.json` is for a local marketplace only. The official documentation indicates third-party plugin distribution now goes through claude.ai submission, so this file is not a distribution path.

## Known gaps and blockers for release

1. No real host measurement of tokens or savings (requires your approval for any paid or external runs).
2. CI results are not yet final for every job (see Cross-platform CI).
3. Plugin installation in Claude Code not exercised end to end.
4. mypy: passes on `src/computefirst` (one fix applied). Ruff passes.
5. Name search: `shlesh77/computefirst` is our private repo. Other public GitHub repositories also use the name (`321zz321/computefirst-skill`, `api-evangelist/computefirst-net`). Trademark status not checked.
6. `pip-audit` on the development environment reported no known vulnerabilities (2026-12-17).
7. Cached workbook formulas are never recalculated; formulas without cached values are reported and returned empty.

## Cross-platform CI

Run history for the private repository (GitHub Actions, `ci.yml`):

- Run 49966461136 (initial commit): Python 3.13 passed on macOS, Windows and Ubuntu. Python 3.10 failed on all three (DuckDB 2.x has no 3.10 wheels).
- Run 49968147854 (Python floor 3.11): Python 3.11 failed on install because `scipy>=1.18.1` and `ruff>=0.17` require 3.12+ and `pip-licenses` has no 3.11 wheel.
- Run 49970116450 (lowered floors, dev extra without pip-licenses): Python 3.11 and 3.13 passed on Ubuntu and Windows. The two macOS jobs were still queued when this report was written; see the final status in the repository's Actions tab.

## Release readiness

**Not ready for public release.** The private repository is published and CI is running. Remaining before any public release: item 1 (real token measurement), item 3 (plugin installation end to end, tested once earlier and uninstalled), and a final CI pass on macOS. The package remains alpha (0.1.0).
