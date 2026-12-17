# Roadmap

Nothing below is supported until it has tests.

## Next (v0.2 candidates)
- Real host measurement: run equivalent tasks in Claude Code with and without the plugin, record model-reported usage, and publish medians.
- Cross-platform CI (macOS, Windows, Linux × Python 3.10–3.13). Not configured in v0.1.
- Scanned PDF and image text through optional OCR (Tesseract), with uncertainty flags.
- Weighted aggregation, pivots and joins for tables.
- Archive inventory (ZIP, TAR, GZ) without extraction.

## Later
- Legacy Office formats (.doc, .xls, .ppt) via optional converters.
- Scientific formats: SAV, DTA, HDF5, NetCDF, with labels and missing-value codes.
- Charts (PNG/SVG) with axis and unit validation.
- Panel data, difference-in-differences and time-series methods, each with its own checks.
- Code and log analysis: symbol search, test failure summaries.
- Richer document diff (structural, table-aware).

## Explicitly not planned for the core
- Unrestricted Python or R execution.
- Network access of any kind in the core.
- Automatic heavyweight downloads.
