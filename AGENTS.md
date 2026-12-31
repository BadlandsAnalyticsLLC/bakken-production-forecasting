# Development standards

- Use Python 3.11+ and the `src/` package layout. Keep reusable code in `src/bakken_production/` and experiments in `notebooks/`.
- Preserve downloaded DMR workbooks byte for byte in `data/raw/`. Never edit or overwrite an existing raw workbook. Store source URL, retrieval time, size, and SHA-256 alongside it.
- Treat data availability and network failures as explicit outcomes. Do not silently change providers or fabricate missing months.
- Make data transformations reproducible: document inputs, assumptions, parameters, and output schema. Keep interim and processed data separate from raw data.
- Use streaming I/O, Polars lazy operations, DuckDB, and columnar Parquet where practical to limit memory use.
- Add focused pytest tests for behavior with external side effects and error paths. Use fakes for network unit tests.
- Run `pytest` and `ruff check .` before committing. Do not commit data downloads, generated models, or local environment files.
- Do not implement forecasting models until the data ingestion and evaluation design are established.
