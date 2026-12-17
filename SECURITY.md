# Security model (v0.1)

## Controls and where they are tested

| Control | Implementation | Tests |
|---|---|---|
| Path confinement | `security.resolve_input`: resolves symlinks, requires the target to be inside `COMPUTEFIRST_ROOTS` | `test_security.py`: outside path, `..` traversal, symlink escape, NUL byte, size limit |
| Read-only SQL | `security.validate_select_sql`: one `SELECT`/`WITH`, no `;` or comments, keyword denylist | `test_security.py`: 16 blocked statements, one accepted |
| Database lock | `db.lock_db`: `enable_external_access=false`, then `lock_configuration=true` | `test_security.py`: re-enabling and `read_csv` are refused |
| Expression safety | `mathparse`: AST whitelist, no `eval`, exponent cap 1000 | `test_security.py`: 11 blocked expressions |
| Argument validation | `registry._validate`: unknown keys, types, lengths rejected | `test_security.py` |
| No macros | openpyxl reads values and formulas only; nothing is executed | by design, not separately tested |
| No pickle or YAML loading | not used anywhere in the package | by design |
| Time and memory | `db.query` interrupts after `COMPUTEFIRST_TIMEOUT_S`; DuckDB memory cap | `test_security.py::test_long_query_hits_time_limit` |
| Output limit | over-limit results saved locally, id returned, nothing dropped | `test_docs_math_stats.py::test_overflow_saves_full_result...` |
| Input integrity | SHA-256 checked before and after each run; results keyed by hash | `test_cache_cli_mcp.py` (content change → miss) |
| No network | sockets blocked during a full run | `test_cache_cli_mcp.py::test_core_makes_no_network_calls` |
| Data as data | cell and document text is returned, never interpreted | `test_security.py::test_csv_cell_with_instructions...` |

## Known limits

- **Declared archive size only.** Zip-based files (DOCX, XLSX) are rejected when the declared uncompressed size exceeds 500 MB. Declared sizes can be forged, so a crafted archive can still expand more than the check implies. Treat untrusted archives with care; archive support is not in v0.1.
- **Keyword denylist.** The SQL check is conservative: a column named `set`, `update` or `http_x` in a query is rejected. Use an alias or rename the column.
- **Caching is opt-in.** When on, cached envelopes can contain sample rows. Clear with `computefirst cache clear`.
- **Artifacts** are written under `~/.cache/computefirst/artifacts` with mode 0600. They are not encrypted and not deleted automatically.
- **Host sandboxing** is not provided. The MCP server runs with your user's permissions. Confinement is by path check, not by OS sandbox.
- **No independent security audit** has been performed.

## Reporting

Report vulnerabilities by opening a private advisory on the repository once it is published. Do not include real personal data in reports.
