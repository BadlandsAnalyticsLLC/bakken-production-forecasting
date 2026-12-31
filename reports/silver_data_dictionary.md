# Silver production data dictionary

Dataset: `data/processed/silver/production/year=YYYY/YYYY_MM.parquet`. Each row is one nonblank source worksheet row. The Parquet `year` partition is the source workbook year; use `production_month` for the reported period. The original workbooks and provenance remain in `data/raw/monthly_production/`.

| Column | Polars type | Meaning / unit |
| --- | --- | --- |
| source_workbook | String | Original XLSX filename. |
| source_sheet | String | Original worksheet title; Oil or SkimmedCrudeRecovery. |
| source_row | UInt32 | One-based Excel row number, including header row 1. |
| source_month | Date | First day of month encoded in source filename. |
| source_report_date | Date | Date from ReportDate cell, without time. |
| production_month | Date | First day of month from ReportDate cell; nullable if absent. |
| report_date_mismatch | Boolean | True when source report month differs from filename month. |
| api_number | String | API_WELLNO converted to text without numeric rounding. |
| file_no | String | FileNo converted to text. |
| company | String | Company as reported. |
| well_name | String | WellName as reported. |
| quarter | String | Quarter as reported, or null for a source marker. |
| section | Int32 | Section as integer; null for a source marker. |
| township | Int32 | Township as integer; null for a source marker. |
| range | Int32 | Range as integer; null for a source marker. |
| county | String | County code as reported. |
| field_name | String | FieldName as reported. |
| pool | String | Pool as reported. Multiple rows per well/month are retained. |
| oil_bbl | Int64 | Oil monthly volume, barrels. |
| water_bbl | Int64 | Wtr monthly volume, barrels. |
| producing_days | Int32 | Days reported produced, days. |
| runs_bbl | Int64 | Runs monthly oil removed/sold, barrels. |
| gas_mcf | Int64 | Gas monthly production, MCF. |
| gas_sold_mcf | Int64 | GasSold monthly volume, MCF. |
| flared_mcf | Int64 | Flared monthly volume, MCF. |
| latitude | Float64 | Lat in decimal degrees as reported. |
| longitude | Float64 | Long in decimal degrees as reported. |
| source_missing_codes | String | JSON map of normalized field name to original missing marker (BLANK, NULL, NR, NA, N/A); null if none. |
| repeated_api_month_pool | Boolean | True for every row in a repeated (API, production month, pool) group within its workbook. |
| positive_production_zero_days | Boolean | True when Days is zero and Oil, Wtr or Gas is positive. |

## Conversion rules

- `API_WELLNO` and `FileNo` are exported as strings. Excel already stored them as numeric cells, so any leading zeros absent from the workbook cannot be recovered.
- `ReportDate` is retained as `source_report_date` and truncated to the first day of its month for `production_month`; the filename month is retained separately. No rows are silently moved between source-year partitions.
- Source blank, `NULL`, `NR`, `NA` and `N/A` markers become typed nulls and are recorded in `source_missing_codes`. Numeric zero remains 0. No missing values are imputed.
- Integer measurement values are retained as integers, including negatives. Units are labels, not scale conversions. [DMR Form 5](https://www.dmr.nd.gov/oilgas/rules/forms/form5.PDF) identifies oil, water and runs in barrels; [DMR Form 5B](https://www.dmr.nd.gov/oilgas/rules/forms/form5B.PDF) identifies gas volumes in MCF. The XLSX headers themselves do not state units.
- Text such as pool, operator and county is not recoded. The separate recovery sheet remains identifiable. Repeated keys and zero-day positive production are flagged, never removed or corrected.
- Every monthly output has a JSON manifest with source/output SHA-256, source row counts, reconciled totals, and repeated-key examples. Existing valid outputs are skipped on rerun.
