# Changelog

## 0.1.0 (unreleased)
- Initial vertical slice: CLI, MCP stdio server (`inspect`, `run`, `fetch`), skill.
- File identification by content; explicit UNSUPPORTED for unknown, legacy, encrypted and corrupt files.
- Tables: profile, aggregate, read-only SQL over CSV/TSV/JSON/Parquet/XLSX.
- Documents: text extraction with locators, search, exact diff for PDF (text layer), DOCX, TXT, Markdown, HTML.
- Math: exact evaluation, simplify, derivative and limit with numeric checks; equation solving with substitution checks.
- Statistics: describe, one-sample and Welch t-tests, chi-square, OLS (optional extra).
- Opt-in SQLite cache keyed by input hashes and library versions; local artifact store.
- Security controls and tests as listed in SECURITY.md.
- Local benchmark script (response size and timing only).
