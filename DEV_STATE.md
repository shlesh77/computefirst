# DEV_STATE

## Phase
G1–G4 complete; G5 (benchmark run) complete with limitations; G6 (audit checklist) partly done. Release blocked (see VERIFICATION_REPORT.md).

## Decisions
- Scope v0.1 as in the lean prompt: CSV/TSV/JSON/Parquet/XLSX tables; PDF (text layer), DOCX, TXT/MD/HTML documents; SymPy math; t-test, chi-square, OLS.
- MCP: exactly three tools (`inspect`, `run`, `fetch`). `run` covers help and batch through `op`.
- MCP SDK pinned to v1 (`mcp>=1.30,<2`) for the FastMCP API. v2 renamed it.
- Cache is opt-in (`COMPUTEFIRST_CACHE=1`) because cached envelopes can hold sample rows.
- Inline output limit 20,000 chars; larger results saved as artifacts, never dropped.
- Math parsed by an AST whitelist walker (no eval). SQL validated by keyword denylist plus DuckDB external-access lock.
- Verification levels: `independent` when a second implementation agrees (scipy, numpy, statistics module, finite differences); `internal` otherwise.
- PyMuPDF excluded (AGPL). OCR and other formats in ROADMAP.md.

## Completed
- Package `src/computefirst` (registry, security, db, identify, ops for files/data/docs/math/stats, cache, artifacts, CLI, MCP server).
- Plugin files: `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json` (local only), `.mcp.json`, `skills/computefirst/SKILL.md`.
- Tests: 95 passing in a fresh venv; ruff clean.
- Benchmarks: `benchmarks/run_benchmarks.py`, results in `benchmarks/results/latest.json`.
- Docs: README, SECURITY, ROADMAP, CHANGELOG, LICENSE (MIT), docs/CAPABILITIES.md (generated), docs/DEPENDENCIES.md, VERIFICATION_REPORT.md.

## Blockers
- No real token measurement; benchmark shows response size only, and ComputeFirst responses were larger in the two comparable tasks.
- Claude Code plugin install not tested end to end.
- No CI, no Windows/Linux runs, no mypy, no dependency vulnerability scan, name availability not checked.

## Next steps
1. Install the plugin in a Claude Code session on this Mac and run the three example requests; record results in VERIFICATION_REPORT.md.
2. Decide with the user whether to run a paid host benchmark (needs explicit approval).
3. Reduce response size for the stats ops (drop the duplicated `result` keys in minimal mode) and re-benchmark.
4. Add CI matrix once the user confirms it.
