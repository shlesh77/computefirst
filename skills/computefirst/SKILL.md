---
name: computefirst
description: Local computation for files and math. Use for inspecting files, querying or aggregating CSV/TSV/JSON/Parquet/XLSX, extracting PDF/DOCX/text with page locators, searching or diffing documents, exact math and equation solving, and t-tests, chi-square and OLS. Prefer it for large files or exact results; native tools are fine for tiny reads.
---

# ComputeFirst

Tools: `inspect(path)`, `run(op, args, mode)`, `fetch(artifact_id, range)`.

- Discover operations with `run(op="help")`; one operation with `run(op="help", args={"name": "stats.ols"})`.
- Batch several calls with `run(op="batch", args={"calls": [{"op": ..., "args": {...}}]})`.
- Modes: `minimal` (default), `balanced`, `full`. Use `fetch` for saved text or full results.
- Read `status`, `verification` and `warnings` before answering. Report them.
- Never invent values that are missing from a result. On UNSUPPORTED or ERROR, say so and fall back to native tools.
- Paths must be under the configured roots (`COMPUTEFIRST_ROOTS`, default: the working directory).
