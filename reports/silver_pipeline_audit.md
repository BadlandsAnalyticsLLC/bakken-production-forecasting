# Silver production normalization audit

Run `python -m bakken_production.silver` to regenerate the year-partitioned Parquet dataset from the 128 local workbooks. Each workbook was hash-checked against its original provenance sidecar before and after processing. Files were read individually; conversion used bounded Polars batches and atomic output replacement.

Validated workbooks: **128**. Total source and Parquet rows: **2,378,235**. Monthly row counts and all six volume totals reconciled for both sheets; see [the monthly reconciliation CSV](silver_monthly_reconciliation.csv) and per-workbook manifests.

| Year | Sheet | Rows | Repeated-key rows | Zero-day positive production | Oil bbl | Gas MCF |
| --- | --- | --- | --- | --- | --- | --- |
| 2015 | Oil | 115439 | 0 | 595 | 273897751 | 385278733 |
| 2015 | SkimmedCrudeRecovery | 1506 | 0 | 1054 | 1547679 | 0 |
| 2016 | Oil | 179609 | 0 | 289 | 362919338 | 583554307 |
| 2016 | SkimmedCrudeRecovery | 2530 | 0 | 1512 | 2017855 | 0 |
| 2017 | Oil | 188461 | 8 | 298 | 364389043 | 647411340 |
| 2017 | SkimmedCrudeRecovery | 2763 | 0 | 1601 | 3459032 | 0 |
| 2018 | Oil | 200906 | 0 | 235 | 426598297 | 815145378 |
| 2018 | SkimmedCrudeRecovery | 2895 | 0 | 1654 | 4963584 | 0 |
| 2019 | Oil | 215017 | 10 | 181 | 486065504 | 1018862145 |
| 2019 | SkimmedCrudeRecovery | 3184 | 0 | 1798 | 5649978 | 0 |
| 2020 | Oil | 225057 | 24 | 348 | 410546915 | 950833081 |
| 2020 | SkimmedCrudeRecovery | 3206 | 0 | 1670 | 4028874 | 0 |
| 2021 | Oil | 228340 | 24 | 182 | 388141119 | 1049457965 |
| 2021 | SkimmedCrudeRecovery | 3450 | 0 | 1700 | 3003535 | 0 |
| 2022 | Oil | 233504 | 70 | 206 | 364614180 | 1041168594 |
| 2022 | SkimmedCrudeRecovery | 3648 | 0 | 1880 | 3184632 | 0 |
| 2023 | Oil | 242822 | 6 | 220 | 404492518 | 1149735196 |
| 2023 | SkimmedCrudeRecovery | 3846 | 0 | 2038 | 2695473 | 0 |
| 2024 | Oil | 253600 | 0 | 585 | 406742941 | 1211315729 |
| 2024 | SkimmedCrudeRecovery | 3413 | 0 | 1579 | 1281427 | 0 |
| 2025 | Oil | 261681 | 0 | 536 | 385585449 | 1209176177 |
| 2025 | SkimmedCrudeRecovery | 3358 | 0 | 1632 | 1291763 | 0 |

## Transformations

- The ordered source columns map to the typed fields in [the data dictionary](silver_data_dictionary.md). API and FileNo are strings; month values are first-of-month dates. Source sheet, workbook, Excel row and source date are retained.
- `NULL`, `NR`, `NA`, `N/A` and blank source cells become null; `source_missing_codes` records their original markers by field. Numeric zero remains zero. Unknown numeric text stops processing rather than being discarded.
- Pool rows are retained individually, including the separate `SkimmedCrudeRecovery` sheet. No imputation, deduplication or unit conversion was applied; source volumes were labeled using DMR-confirmed barrels and MCF.
- `repeated_api_month_pool`, `positive_production_zero_days` and `report_date_mismatch` are flags only. They do not modify measurements.

## Unresolved data quality issues

Candidate-key groups with more than one row: **71**; extra rows: **71**. Flags cover every row in each repeated group.

| Field differing within a repeated key | Extra rows with difference |
| --- | --- |
| Runs | 3 |

Compared source-row pairs captured in manifests: 71; identical across source columns: 68; with at least one differing source value: 3.

The local monthly manifests retain source-row numbers and differing values. This publication copy omits the row-level examples. The three conflicting groups differ only in `Runs` within the `CONFIDENTIAL` pool.



Oil-sheet rows with positive oil, water or gas and zero producing days: **3,675**. These and any negative values remain unchanged. Review reporting timing, allocation and amendments before using them as training targets.

The source coverage log records four unavailable months, January–April 2015. They are absent from silver; they are not represented as zero-production months. Pool names, well names and operator names are retained as reported. Bakken versus Three Forks cannot be separated reliably from `Pool = BAKKEN` alone.
Zero-day flags on `SkimmedCrudeRecovery` describe recovery facility rows and should not be interpreted as producing oil-well anomalies.
