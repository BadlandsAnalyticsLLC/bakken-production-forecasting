# Gold forecasting data dictionary

Run `python -m bakken_production.gold` to create `data/processed/gold/bakken_oil/features.parquet`, `labels.parquet`, and `manifest.json`. Keys are strings for `api_number` and `file_no`; months are first-of-month dates. The feature key is (`api_number`, `production_month`) and the label key adds `horizon_months`. Volumes are monthly barrels (`*_bbl`) or thousand cubic feet (`*_mcf`), following the silver data dictionary. The source workbook, sheet, and row in each feature record identify its origin; the gold manifest records the checksums of every silver input and source workbook.

## Features

| Columns | Definition at forecast origin |
| --- | --- |
| `api_number`, `file_no`, `production_month` | Well identifiers and latest observed production month. API is the well key; FileNo is retained as a string. |
| `source_workbook`, `source_sheet`, `source_row` | Trace to the exact Oil-sheet Bakken record after exact duplicate collapse. |
| `first_month`, `first_year`, `first_operator` | First **observed** eligible Bakken month and operator, not verified first-ever production. |
| `observed_age_months` | Calendar months from first observed Bakken month to origin, starting at zero. |
| `as_of_date`, `target_start_month` | Approximate source availability date (origin month-end plus 45 days) and first full future calendar month. These depend only on origin date. |
| `company`, `field_name`, `county`, `section`, `township`, `range`, `latitude`, `longitude` | Values recorded on the origin month's row. They are not backfilled from later reports. |
| `status`, `oil_bbl`, `gas_mcf`, `water_bbl`, `producing_days` | Valid origin values. A reported numeric zero remains zero; invalid/absent values remain null. Every feature origin has a valid oil and days record. Gas/water can be null. |
| `lag{1,2,3,6,12}_{oil_bbl,gas_mcf,water_bbl,producing_days}` | Value at the exact prior calendar month offset. Null if absent or invalid. |
| `lag{1,2,3,6,12}_status` | `reported_positive`, `reported_zero`, `absent`, `invalid_oil`, `invalid_days`, or `flagged_zero_day_positive` at the prior calendar month. |
| `trailing{3,6,12}_{sum,avg}_{oil_bbl,gas_mcf,water_bbl}` | Window through origin; SQL aggregates use valid months only. Inspect the corresponding valid-month counts before interpreting incomplete windows. |
| `trailing{3,6,12}_valid_{oil_bbl,gas_mcf,water_bbl}_months` | Count of non-null valid values in the calendar window. |
| `trailing{3,6,12}_{min,max,stddev_samp}_oil_bbl` | Oil statistics over valid months in the window; sample SD is null with fewer than two valid values. |
| `historical_cumulative_oil_bbl`, `historical_valid_oil_months` | Sum and count of valid months from first observed month through origin, inclusive. Not lifetime production. |
| `historical_absent_months`, `historical_reported_zero_months`, `historical_invalid_months` | Prior-through-origin counts. Invalid includes null/negative oil, invalid days, and positive volumes with zero days. |
| `months_since_positive_oil` | Calendar months since most recent valid positive-oil month, as known at origin. |
| `decline_vs_{1,3,6,12}m` | `1 - current oil / exact calendar lag oil`, only if current is valid and lag oil is positive. Can be negative on recovery. |
| `gas_oil_ratio_mcf_bbl` | Valid current gas divided by positive valid current oil. Null for zero oil or invalid gas. |
| `water_cut` | Valid current water / (valid oil + valid water), if both values are nonnegative and denominator positive. |

Trailing aggregates and historical cumulative values can understate physical production when reports are missing. The count/status fields make this explicit. All windows use a calendar-month spine, never the previous available row as an implicit month.

## Labels

| Column | Definition |
| --- | --- |
| `api_number`, `origin_month` | Join to features on API and `production_month`. |
| `horizon_months` | 3, 6, or 12 full calendar months. |
| `target_start_month`, `target_end_month` | Inclusive target window after the assumed availability date. |
| `target_split` | `train`, `validation`, `test`, or null if the whole window is outside or crosses a split boundary. |
| `observed_target_months`, `missing_target_months`, `invalid_target_months` | Window counts; an absent month is distinct from a reported zero. |
| `target_complete` | True only if all months are observed, valid, and inside one split. |
| `cumulative_future_oil_bbl` | Sum of Oil-sheet Bakken oil barrels over the complete future window; null otherwise. |

Do not use labels, completeness, split, or target counts as model input features. A split identifier belongs in experiment metadata. No future well history length or future operating status is a feature.
