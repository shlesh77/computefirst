# Dependencies

Direct runtime dependencies (tested versions, macOS arm64, Python 3.13.11):

| Package | Tested | License | Used for |
|---|---|---|---|
| duckdb | 2.0.1 | MIT | in-memory tables, SQL |
| openpyxl | 3.1.5 | MIT | XLSX reading (values and formulas) |
| pypdf | 7.4.0 | BSD-3-Clause | PDF encryption check and page count |
| pdfplumber | 0.11.11 | MIT | PDF text layer extraction |
| python-docx | 1.2.0 | MIT | DOCX reading |
| sympy | 1.14.0 | BSD-3-Clause | exact math |
| mcp | 1.30.0 (<2) | MIT | MCP stdio server (v1 FastMCP API) |

Optional `stats` extra: scipy 1.18.1 (BSD-3-Clause), statsmodels 0.15.0 (BSD-3-Clause); numpy comes with them.

Dev only: pytest (MIT), ruff (MIT). pip-licenses was used once for the license review and is not a project dependency.

Checked in the installed environment with `pip-licenses`: no AGPL or GPL-only package is present. PyMuPDF is **not** used (AGPL-3.0 or commercial). Apache Tika and LibreOffice are not used.

Transitive packages include pandas (pulled by statsmodels), pydantic (by mcp) and pypdfium2 (by pdfplumber/pypdf tooling). Their licenses are permissive (BSD, MIT, Apache-2.0 or MPL-2.0 for certifi).

Vulnerability scan: `pip-audit` on the development environment reported no known vulnerabilities (run date 2026-12-17). Re-run before any release.
