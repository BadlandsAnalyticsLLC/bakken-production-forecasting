# Bakken production behavior: exploratory analysis

Run `python -m bakken_production.production_behavior` from the project root to reproduce this report and its interactive figures. This analysis reads the silver Parquet files and writes only under `reports/`. It does not train models or change the silver layer.

## Analytical population and eligibility

The silver dataset contains `Oil` and `SkimmedCrudeRecovery` sheets. There is no separate Gas sheet in these 128 workbooks: gas is a measurement on the Oil rows. The recovery sheet is excluded to avoid double counting. The primary Bakken definition is the exact Oil-sheet `Pool = BAKKEN` label; combined `BAKKEN/THREE FORKS` and other pools remain outside this population. This does not perfectly distinguish Bakken from Three Forks completions.

| Sequential criterion | Remaining rows | Remaining APIs | Rows removed | APIs removed |
| --- | --- | --- | --- | --- |
| All silver sheets | 2378235 | 24367 | 0 | 0 |
| Oil sheet only | 2344436 | 23912 | 33799 | 455 |
| Pool exactly BAKKEN | 1869564 | 19319 | 474872 | 4593 |
| API and matching production month | 1869564 | 19319 | 0 | 0 |
| Exact repeated keys collapsed for analysis | 1869539 | 19319 | 25 | 0 |
| Conflicting repeated keys quarantined | 1869539 | 19319 | 0 | 0 |
| Valid nonnegative oil and producing days | 1869527 | 19319 | 12 | 0 |
| Zero-day positive-volume rows set aside | 1867382 | 19317 | 2145 | 2 |
| First Bakken observation in 2016 or later | 531233 | 8682 | 1336149 | 10635 |
| First Bakken row has positive oil and days | 465442 | 7330 | 65791 | 1352 |
| No earlier Oil-sheet pool row | 286206 | 4322 | 179236 | 3008 |

At the first available month, May 2015, **9,847** Bakken APIs were already listed; **10,635** were first observed during May–December 2015. They are excluded from the inception-like cohort because earlier production may be outside the dataset. A later first observation is still not proof of first-ever production.

The final population requires a positive Oil value and positive producing days in its first Bakken row, no earlier Oil-sheet row under another pool, first Bakken observation from January 2016 onward, nonnegative Oil and valid producing days. Positive production with zero producing days is set aside for primary rate and decline metrics, but remains in silver and in the interruption-status review. Wells are retained if other months qualify.

Eligible first-observed cohorts:

| First-positive year | Eligible APIs | Valid observed pool-months | APIs with complete ages 0–11 |
| --- | --- | --- | --- |
| 2016 | 396 | 45055 | 390 |
| 2017 | 498 | 50771 | 461 |
| 2018 | 686 | 61038 | 593 |
| 2019 | 667 | 51779 | 629 |
| 2020 | 283 | 19008 | 242 |
| 2021 | 363 | 19495 | 327 |
| 2022 | 413 | 17207 | 409 |
| 2023 | 464 | 14137 | 460 |
| 2024 | 349 | 6426 | 331 |
| 2025 | 203 | 1290 | 17 |

## Repeated API–month–pool records

Across all silver pools, **68** repeated key groups have identical business values and **3** have differences. The primary BAKKEN pool has **25** identical groups and **0** conflicting groups. Its repeated rows involve **2** APIs.

Resolution policy for this analysis: retain the lowest source-row number from an exact repeated key; quarantine every row of a conflicting group until the source report is reviewed. Never sum repeated rows, and never alter the silver records. Source workbooks and Excel row numbers remain available for every case.

All three conflicting repeated groups are in the `CONFIDENTIAL` pool and differ only in `Runs`. Specific source rows and values are retained in the local audit, not this publication copy.

## Oil production by months since first observed positive oil

Oil is divided by calendar days in each report month to compare months of different length; it is not a producing-day rate. Missing months are absent from percentile calculations, while reported zero oil remains zero. Age zero may be a partial start month.

| Age month | Observed APIs | P10 bbl/d | Median bbl/d | P90 bbl/d |
| --- | --- | --- | --- | --- |
| 0 | 4322 | 7.4 | 207.8 | 960.4 |
| 6 | 4188 | 93.0 | 429.8 | 812.9 |
| 12 | 4110 | 59.3 | 222.7 | 484.9 |
| 24 | 3763 | 26.6 | 105.6 | 236.6 |
| 36 | 3294 | 13.8 | 69.0 | 161.4 |
| 60 | 2522 | 8.0 | 41.3 | 94.1 |

[Interactive median and P10–P90 age curve (local-only)](figures/behavior/oil_age_curve.html)

## Decline at 6, 12, 24 and 36 months

Per-well decline is `100 × (1 − target calendar-day oil rate / baseline rate)`. Baseline is the mean rate at observed ages 1, 2 and 3; all three are required to reduce partial-month bias at age zero. The target month must also be observed. Negative values mean the target rate exceeds baseline. Different milestones have different available well sets.

| Target age | Wells | P10 decline % | Median decline % | P90 decline % |
| --- | --- | --- | --- | --- |
| 6 | 3793 | -59.3 | 37.0 | 76.0 |
| 12 | 3708 | -9.0 | 67.1 | 88.9 |
| 24 | 3381 | 39.7 | 83.0 | 95.2 |
| 36 | 2924 | 55.8 | 88.9 | 98.0 |

Median decline by first-positive cohort (cell shows median % and sample size):

| Cohort | Age 6 | Age 12 | Age 24 | Age 36 |
| --- | --- | --- | --- | --- |
| 2016 | 32.8% (n=386) | 58.5% (n=386) | 76.7% (n=386) | 83.7% (n=386) |
| 2017 | 30.0% (n=450) | 61.0% (n=452) | 79.6% (n=453) | 87.9% (n=453) |
| 2018 | 31.8% (n=572) | 65.8% (n=572) | 85.5% (n=572) | 88.5% (n=571) |
| 2019 | 44.4% (n=625) | 74.8% (n=625) | 84.6% (n=625) | 90.2% (n=625) |
| 2020 | 36.8% (n=198) | 68.7% (n=198) | 83.7% (n=198) | 90.4% (n=197) |
| 2021 | 25.5% (n=319) | 61.2% (n=319) | 81.1% (n=319) | 89.3% (n=319) |
| 2022 | 41.0% (n=373) | 69.9% (n=373) | 84.8% (n=373) | 90.8% (n=373) |
| 2023 | 39.4% (n=455) | 68.1% (n=455) | 85.6% (n=455) | — |
| 2024 | 38.3% (n=329) | 67.7% (n=328) | — | — |
| 2025 | 51.2% (n=86) | — | — | — |

[Interactive decline percentile bands (local-only)](figures/behavior/decline_milestones.html); [cohort × age heatmap (local-only)](figures/behavior/decline_by_cohort.html); detailed cohort percentiles and counts: [CSV](production_behavior_decline_cohorts.csv).

## First-production-year differences

For a common follow-up horizon, the table uses cumulative Oil across all 12 observed, valid ages 0–11. This complete-case comparison can favor wells with uninterrupted reporting.

| First-positive year | Wells | P10 bbl | Median bbl | P90 bbl |
| --- | --- | --- | --- | --- |
| 2016 | 390 | 47,902 | 103,899 | 203,371 |
| 2017 | 461 | 62,888 | 138,185 | 252,391 |
| 2018 | 593 | 86,890 | 164,791 | 275,955 |
| 2019 | 629 | 79,522 | 156,616 | 265,730 |
| 2020 | 242 | 93,723 | 176,347 | 286,506 |
| 2021 | 327 | 97,052 | 177,874 | 265,900 |
| 2022 | 409 | 95,730 | 178,169 | 250,237 |
| 2023 | 460 | 97,212 | 175,018 | 246,098 |
| 2024 | 331 | 112,580 | 196,143 | 277,823 |
| 2025 | 17 | 105,991 | 130,270 | 192,442 |

[Interactive cohort percentile bands (local-only)](figures/behavior/cohort_first12.html)

## Observed cumulative production

Cumulative Oil is summed per eligible API across its valid observed Bakken months. Follow-up varies by well, so this is not a lifetime recovery estimate and should not be compared across cohorts without a fixed horizon.

| Wells | P10 bbl | Median bbl | P90 bbl | Median observed months |
| --- | --- | --- | --- | --- |
| 4322 | 156,184 | 284,500 | 497,715 | 73 |

[Interactive cumulative distribution (local-only)](figures/behavior/cumulative_oil.html)

## Interruptions, absences and recovery

A calendar-month grid is built for eligible wells from their first positive Bakken month through the earlier of age 60 and December 2025. `Reported zero` means an Oil/BAKKEN row with Oil = 0; `absent` means no such source row. Null or negative Oil is `reported unknown`. This status view retains quality-flagged source rows, so it differs from the primary rate panel.

| Age | Potential wells | Positive | Reported zero | Absent | Unknown |
| --- | --- | --- | --- | --- | --- |
| 0 | 4322 | 4322 | 0 | 0 | 0 |
| 6 | 4207 | 3973 | 215 | 19 | 0 |
| 12 | 4119 | 3907 | 204 | 8 | 0 |
| 24 | 3770 | 3592 | 171 | 7 | 0 |
| 36 | 3306 | 3097 | 201 | 8 | 0 |
| 60 | 2530 | 2360 | 162 | 8 | 0 |

Consecutive-month episodes and the next observed status:

| Status | Episodes | Wells | Median length (months) | Immediately followed by positive |
| --- | --- | --- | --- | --- |
| absent | 268 | 268 | 3.0 | 238 |
| reported_positive | 9196 | 4322 | 17.0 | 0 |
| reported_zero | 4984 | 2513 | 1.0 | 4636 |

[Interactive status chart (local-only)](figures/behavior/interruption_status.html)

## Gas-to-oil ratio and water cut

GOR is `1,000 × Gas MCF / Oil bbl` in scf/bbl when Oil > 0 and Gas ≥ 0. Water cut is `100 × Wtr / (Oil + Wtr)` when Oil and Wtr are nonnegative and the denominator is positive. Null or invalid operands are excluded per ratio; no winsorization is applied.

| Age | GOR n | GOR P10 | GOR median | GOR P90 | Water-cut n | Water P10 % | Water median % | Water P90 % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 4322 | 207.6 | 973.0 | 2,233.1 | 4322 | 21.3 | 64.1 | 91.6 |
| 6 | 3973 | 742.4 | 1,478.4 | 3,178.1 | 3983 | 31.3 | 53.4 | 71.2 |
| 12 | 3907 | 815.2 | 1,944.0 | 4,957.1 | 3912 | 33.0 | 55.8 | 74.1 |
| 24 | 3592 | 875.8 | 2,551.5 | 7,508.1 | 3597 | 35.6 | 59.5 | 77.6 |
| 36 | 3097 | 980.2 | 3,025.8 | 9,635.0 | 3101 | 36.4 | 61.1 | 79.9 |
| 60 | 2360 | 1,181.7 | 4,101.1 | 14,468.2 | 2364 | 38.4 | 63.0 | 83.3 |

[Interactive ratio percentile bands (local-only)](figures/behavior/gor_water_cut.html)

## Major operator variability

Operator is the name on the first observed Bakken row, not a stable ownership history. The comparison fixes age to cumulative months 0–11 and separates first-positive years. Major operators have at least 100 wells with complete first-year data; plotted cells require at least 10 wells. This adjusts the displayed comparison for well age and cohort composition by stratification, but does not identify an operator effect or establish causality.

| First recorded operator | Complete first-year wells | Cohort cells plotted |
| --- | --- | --- |
| CONTINENTAL RESOURCES, INC. | 460 | 9 |
| MARATHON OIL COMPANY | 447 | 9 |
| HESS BAKKEN INVESTMENTS II, LLC | 379 | 6 |
| WHITING OIL AND GAS CORPORATION | 266 | 6 |
| BURLINGTON RESOURCES OIL & GAS COMPANY LP | 232 | 8 |
| XTO ENERGY INC. | 212 | 4 |
| SLAWSON EXPLORATION COMPANY, INC. | 210 | 6 |
| WPX ENERGY WILLISTON, LLC | 178 | 6 |
| KRAKEN OPERATING, LLC | 143 | 6 |
| XTO ENERGY INC | 138 | 5 |

[Interactive operator × cohort heatmap (local-only)](figures/behavior/operator_cohort_first12.html); cell percentiles and counts: [CSV](production_behavior_operator_cohorts.csv).

## Unresolved issues and interpretation limits

- First observed positive oil is an age proxy. The available data begin in May 2015 and do not verify any well's first-ever production or completion date.
- The exact `BAKKEN` pool may contain wells completed in Three Forks; combined Bakken/Three Forks rows are excluded from this primary population.
- Missing source rows and reported zeros have different meanings. A missing row can reflect listing changes, reporting gaps, pool changes or cessation; it is never imputed as zero here.
- Decline calculations require observed baseline and target months. Well survivorship, amended volumes, negative values and zero-day positive volumes can affect cohort comparisons.
- Monthly oil is a reported volume, not a reservoir-normalized rate. Calendar-day normalization does not remove downtime, first-month partial production or allocation effects.
- Operator names are not normalized for corporate changes. Geology, completion design, geography, vintage, selection and reporting differences are uncontrolled. Operator comparisons are descriptive, not causal.
- All findings use pool-level silver records unchanged; no forecasting features or models were created.
