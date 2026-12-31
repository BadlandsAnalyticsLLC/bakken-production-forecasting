# Gold dataset for existing-well oil forecasting

## Scope and reproducibility

The gold layer uses the 128 validated monthly silver workbooks from May 2015 through December 2025. Run `.venv/bin/python -m bakken_production.gold` from the project root. It writes separate feature and label Parquet files in `data/processed/gold/bakken_oil/` and a manifest with source workbook and silver checksums. On a rerun with identical verified inputs and output checksums, it returns the existing artifacts. The build reads silver Parquet with a 2 GB DuckDB memory limit and does not edit silver or raw data. No forecasting models are trained.

## Population and duplicate policy

The starting population is the validated behavior-analysis population in `production_behavior.build_population`. It uses Oil-sheet records with pool exactly `BAKKEN`, a valid API and matching report/production month. It collapses exact repeated API–month–pool rows to the first source row and quarantines conflicting repeated keys. Across silver, 68 repeated groups were exact and 3 conflicting groups concerned confidential pool `Runs`; the 25 repeated Bakken groups were exact. It excludes negative/null oil, invalid producing days, and positive production with zero days from forecast origins. A well must first appear in the Bakken Oil sheet from January 2016 onward, have positive oil and days in that first row, and lack an earlier Oil-sheet row in another pool. These criteria yielded **4,322 wells and 286,206 eligible origin rows**. The record-by-record filter counts and caveats are in `reports/production_behavior_analysis.md` and the gold manifest.

The calendar spine covers every month from each eligible well's first observed month through December 2025. Missing records are `absent`; a reported numeric zero is `reported_zero`. Bad days, null/negative oil, and zero-day positive volumes have separate invalid states. Only valid reported rows become forecast origins, but gaps and invalid months remain visible to lagged and historical features. Pool-level records are never combined. API is the well key and FileNo is retained for traceability, without treating FileNo as a universally reliable unique key.

## Forecast timing and point-in-time rule

An origin is a valid observed production month. We approximate report availability as the **last day of that month plus 45 days**. The target starts with the first full calendar month after that date. For example, January 2022 production has an assumed availability date of March 17 and a first target month of April 2022. The delay is an explicit sensitivity assumption, not a documented publication timestamp for every historical report. A deployment should replace it with actual release dates.

Every feature is calculated on calendar months at or before its origin. Lagged columns use exact calendar offsets; a missing month stays null. Rolling values include the current month and carry valid-month counts. Historical cumulative oil includes only observed valid records to date. Decline and ratios have guarded denominators. Operator and field values come from the origin row. No feature uses future production, eventual well history length, target completeness, or known future operations.

The current silver reports are historical workbook snapshots and may contain later revisions. Consequently the feature values cannot be certified as the exact values a forecaster would have seen on the assumed `as_of_date`. The 45-day delay protects the *time indexing* of the backtest, but it cannot remove revision leakage without archived report vintages. This is the main limitation of a prospective accuracy claim.

## Targets and chronological evaluation

Labels are cumulative Bakken oil barrels for the next **3, 6, or 12 full target months**. A label is available only when all calendar months in its window have valid Oil-sheet Bakken records. A reported zero contributes zero and counts as observed; an absent or invalid report makes the label null. No absent month is imputed and no future termination is assumed. Feature origins remain in the dataset even when labels are null.

Splits are assigned by the **entire target window**: train = January 2015–December 2022, validation = January–December 2023, test = January 2024–December 2025. A window crossing a boundary receives a null split and is excluded from evaluation. This definition allows a 12-month validation window (January–December 2023) from a late-2022 origin; assigning splits only by origin year would eliminate all 12-month validation labels under the no-crossing rule. Within each horizon and split, evaluate only `target_complete = true`. The same well may occur in multiple chronological splits; evaluation measures forecasting *existing wells over time*, not generalization to previously unseen wells. Any model-fitting pipeline must fit preprocessing only on train labels, use validation for tuning, and leave test untouched until final assessment.

## Sample sizes and missing windows

The table gives complete labels / all candidate origins in each split. Other origins have windows that cross a boundary or extend beyond available reports.

| Horizon | Train | Validation | Test | Boundary or future |
| --- | ---: | ---: | ---: | ---: |
| 3 months | 129,275 / 129,785 | 33,852 / 33,902 | 87,288 / 87,578 | 0 / 34,941 |
| 6 months | 119,997 / 120,656 | 23,269 / 23,329 | 74,536 / 75,011 | 0 / 67,210 |
| 12 months | 102,294 / 103,183 | 3,210 / 3,230 | 49,675 / 50,297 | 0 / 129,496 |

The calendar spine has 1,467 absent months, 17,652 reported-zero months, 181 flagged zero-day-positive months, and 268,554 reported-positive months. These are among the 4,322 eligible wells; the gold features contain only the 286,206 valid observed origins. The 12-month validation set is especially narrow in origin timing and may not represent all 2023 operating conditions.

## Selection bias and use limits

Requiring a positive first observed Bakken month and no earlier Oil-sheet production removes left-censored and pool-transition wells. It favors wells with identifiable, initially producing histories. Requiring a complete future target window selects wells with continuous valid reporting and can favor surviving or active wells; the missing-window and invalid-window columns quantify this selection by horizon. The sample starts after the known 2015 coverage gap, so `first_month` is first **observed**, not verified first-ever production. Well shut-ins, future pooling changes, and reporting interruptions may make labels unavailable; they are not silently assigned zero. Geography and operator information are descriptive and may reflect reporting or cohort composition. All production is source-reported, not independently metered or audited here.

The accompanying [gold data dictionary](gold_data_dictionary.md) defines each feature family, units, null rules, and label schema. Explicit synthetic tests cover future-value perturbation, date alignment, missing versus zero, and split boundaries.
