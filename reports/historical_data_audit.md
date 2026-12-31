# Historical ND DMR monthly production audit

Range: January 2015–December 2025, using only the reported `YYYY_MM.xlsx` URL pattern and locally retained workbooks. Run `python -m bakken_production.historical_audit` to reproduce. Each workbook is hash-checked against its provenance JSON and processed individually in read-only mode.

## Dataset coverage

A 404/410 is marked *unavailable under this URL pattern*. Other request or validation errors are *failed*. A successful workbook already present before the range run is *existing*. The download command used a minimum one-second interval and two retries, as recorded in [the machine-readable coverage log (local-only)](historical_download_coverage.json). No alternate source was substituted.

| Year | Available | Downloaded | Existing | Unavailable | Failed | Audit failed |
| --- | --- | --- | --- | --- | --- | --- |
| 2015 | 8 | 8 | 0 | 4 | 0 | 0 |
| 2016 | 12 | 12 | 0 | 0 | 0 | 0 |
| 2017 | 12 | 12 | 0 | 0 | 0 | 0 |
| 2018 | 12 | 12 | 0 | 0 | 0 | 0 |
| 2019 | 12 | 12 | 0 | 0 | 0 | 0 |
| 2020 | 12 | 12 | 0 | 0 | 0 | 0 |
| 2021 | 12 | 12 | 0 | 0 | 0 | 0 |
| 2022 | 12 | 12 | 0 | 0 | 0 | 0 |
| 2023 | 12 | 12 | 0 | 0 | 0 | 0 |
| 2024 | 12 | 12 | 0 | 0 | 0 | 0 |
| 2025 | 12 | 9 | 3 | 0 | 0 | 0 |

Unavailable, failed, or unauditable months:

| Month | Status | HTTP | Detail |
| --- | --- | --- | --- |
| 2015-01 | unavailable | 404 | HTTP 404 for https://www.dmr.nd.gov/oilgas/mpr/2015_01.xlsx |
| 2015-02 | unavailable | 404 | HTTP 404 for https://www.dmr.nd.gov/oilgas/mpr/2015_02.xlsx |
| 2015-03 | unavailable | 404 | HTTP 404 for https://www.dmr.nd.gov/oilgas/mpr/2015_03.xlsx |
| 2015-04 | unavailable | 404 | HTTP 404 for https://www.dmr.nd.gov/oilgas/mpr/2015_04.xlsx |

## Records, wells and pools by year

Well counts are distinct `API_WELLNO` values within the year and sheet. Row counts remain at pool level. A reported zero stays zero; no gaps or anomalies are imputed or removed.

| Year | Sheet | Rows | Unique APIs | BAKKEN | BAKKEN/THREE FORKS | THREE FORKS | CONFIDENTIAL | Other pools |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2015 | Oil | 115439 | 14696 | 82134 | 384 | 16 | 1070 | 31835 |
| 2015 | SkimmedCrudeRecovery | 1506 | 232 | 0 | 0 | 0 | 0 | 1506 |
| 2016 | Oil | 179609 | 15306 | 131449 | 560 | 16 | 1023 | 46561 |
| 2016 | SkimmedCrudeRecovery | 2530 | 247 | 0 | 0 | 0 | 0 | 2530 |
| 2017 | Oil | 188461 | 16200 | 140385 | 561 | 21 | 1670 | 45824 |
| 2017 | SkimmedCrudeRecovery | 2763 | 265 | 0 | 0 | 0 | 0 | 2763 |
| 2018 | Oil | 200906 | 17365 | 152507 | 656 | 22 | 2053 | 45668 |
| 2018 | SkimmedCrudeRecovery | 2895 | 273 | 0 | 0 | 0 | 0 | 2895 |
| 2019 | Oil | 215017 | 18477 | 167168 | 660 | 12 | 2007 | 45170 |
| 2019 | SkimmedCrudeRecovery | 3184 | 301 | 0 | 0 | 0 | 0 | 3184 |
| 2020 | Oil | 225057 | 18958 | 179171 | 663 | 12 | 1209 | 44002 |
| 2020 | SkimmedCrudeRecovery | 3206 | 312 | 0 | 0 | 0 | 0 | 3206 |
| 2021 | Oil | 228340 | 19373 | 185359 | 672 | 12 | 880 | 41417 |
| 2021 | SkimmedCrudeRecovery | 3450 | 318 | 0 | 0 | 0 | 0 | 3450 |
| 2022 | Oil | 233504 | 19942 | 192861 | 672 | 8 | 1062 | 38901 |
| 2022 | SkimmedCrudeRecovery | 3648 | 345 | 0 | 0 | 0 | 0 | 3648 |
| 2023 | Oil | 242822 | 20732 | 203026 | 672 | 0 | 1385 | 37739 |
| 2023 | SkimmedCrudeRecovery | 3846 | 379 | 0 | 0 | 0 | 0 | 3846 |
| 2024 | Oil | 253600 | 21548 | 213516 | 672 | 0 | 1754 | 37658 |
| 2024 | SkimmedCrudeRecovery | 3413 | 320 | 0 | 0 | 0 | 0 | 3413 |
| 2025 | Oil | 261681 | 22194 | 221988 | 678 | 0 | 1986 | 37029 |
| 2025 | SkimmedCrudeRecovery | 3358 | 307 | 0 | 0 | 0 | 0 | 3358 |

`Pool` identifies Bakken and a combined Bakken/Three Forks category. `BAKKEN` is not a reliable Three Forks exclusion: well names may contain `TFH` while `Pool` remains `BAKKEN`. `SkimmedCrudeRecovery` is a separate facility/recovery sheet and should not enter a producing-well panel.

## Historical schema changes

A schema variant is the ordered set of workbook column headers for a sheet. Type changes below are observed Python cell types, which can reflect missing-value text as well as structural changes.

| Sheet | Months | First | Last | Columns |
| --- | --- | --- | --- | --- |
| Oil | 128 | 2015-05 | 2025-12 | ReportDate, API_WELLNO, FileNo, Company, WellName, Quarter, Section, Township, Range, County, FieldName, Pool, Oil, Wtr, Days, Runs, Gas, GasSold, Flared, Lat, Long |
| SkimmedCrudeRecovery | 128 | 2015-05 | 2025-12 | ReportDate, API_WELLNO, FileNo, Company, WellName, Quarter, Section, Township, Range, County, FieldName, Pool, Oil, Wtr, Days, Runs, Gas, GasSold, Flared, Lat, Long |

Observed type-set changes:

| Sheet | Column | Variants |
| --- | --- | --- |
| Oil | Range | int: 126 months (2015-05–2025-12); int, str: 2 months (2020-02–2020-03) |
| Oil | Section | int: 126 months (2015-05–2025-12); int, str: 2 months (2020-02–2020-03) |
| Oil | Township | int: 126 months (2015-05–2025-12); int, str: 2 months (2020-02–2020-03) |
| SkimmedCrudeRecovery | Days | int: 6 months (2015-05–2016-01); int, str: 122 months (2015-10–2025-12) |
| SkimmedCrudeRecovery | Oil | int: 6 months (2015-05–2016-01); int, str: 122 months (2015-10–2025-12) |
| SkimmedCrudeRecovery | Quarter | NoneType, str: 106 months (2016-07–2025-12); str: 22 months (2015-05–2024-06) |
| SkimmedCrudeRecovery | Wtr | int: 6 months (2015-05–2016-01); int, str: 122 months (2015-10–2025-12) |

The location-field `int, str` variants in February–March 2020 contain literal `NULL` values. The skimmed-sheet production type variants also arise from `NULL` markers. Header layout is unchanged across the available workbooks.

## Key uniqueness and zero-day production

The candidate key is (`API_WELLNO`, `ReportDate` month, `Pool`) across all sheets of each workbook. Missing key components and repeated keys are counted separately. The zero-day production flag means `Days == 0` and at least one positive `Oil`, `Wtr`, or `Gas` value; positive `Runs`, `GasSold`, or `Flared` are reported separately because they can reflect movements rather than current production.

| Year | Repeated key rows | Missing key rows | Oil rows | Oil zero-day rows | Oil zero-day + production | Share of Oil rows | Oil zero-day + other volume |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2015 | 0 | 0 | 115439 | 12691 | 595 | 0.52% | 1219 |
| 2016 | 0 | 0 | 179609 | 21689 | 289 | 0.16% | 1281 |
| 2017 | 4 | 0 | 188461 | 22203 | 298 | 0.16% | 1508 |
| 2018 | 0 | 0 | 200906 | 22702 | 235 | 0.12% | 1561 |
| 2019 | 5 | 0 | 215017 | 26422 | 181 | 0.08% | 2486 |
| 2020 | 12 | 0 | 225057 | 44193 | 348 | 0.15% | 4379 |
| 2021 | 12 | 0 | 228340 | 29076 | 182 | 0.08% | 2108 |
| 2022 | 35 | 0 | 233504 | 27348 | 206 | 0.09% | 2905 |
| 2023 | 3 | 0 | 242822 | 26732 | 220 | 0.09% | 2692 |
| 2024 | 0 | 0 | 253600 | 26461 | 585 | 0.23% | 2756 |
| 2025 | 0 | 0 | 261681 | 31139 | 536 | 0.20% | 3467 |

Examples of repeated candidate keys were reviewed in the local source audit. Well identifiers and row-level examples are omitted from this publication copy.



Leading Oil-sheet pools among zero-day positive-production rows:

| Year | Pool | Flagged rows |
| --- | --- | --- |
| 2015 | PIERRE | 343 |
| 2015 | MADISON | 118 |
| 2015 | BAKKEN | 84 |
| 2016 | BAKKEN | 118 |
| 2016 | MADISON | 110 |
| 2016 | BIRDBEAR | 24 |
| 2017 | BAKKEN | 175 |
| 2017 | MADISON | 77 |
| 2017 | BIRDBEAR | 23 |
| 2018 | BAKKEN | 115 |
| 2018 | MADISON | 55 |
| 2018 | PIERRE | 41 |
| 2019 | BAKKEN | 73 |
| 2019 | PIERRE | 55 |
| 2019 | MADISON | 37 |
| 2020 | BAKKEN | 258 |
| 2020 | MADISON | 50 |
| 2020 | RED RIVER | 13 |
| 2021 | BAKKEN | 127 |
| 2021 | MADISON | 37 |
| 2021 | RED RIVER | 7 |
| 2022 | BAKKEN | 141 |
| 2022 | MADISON | 43 |
| 2022 | RED RIVER | 6 |
| 2023 | BAKKEN | 155 |
| 2023 | MADISON | 40 |
| 2023 | DUPEROW | 6 |
| 2024 | BAKKEN | 472 |
| 2024 | MADISON | 63 |
| 2024 | BAKKEN/THREE FORKS | 18 |
| 2025 | BAKKEN | 428 |
| 2025 | MADISON | 69 |
| 2025 | BAKKEN/THREE FORKS | 19 |

The flags call for investigation of reporting conventions, timing and corrections. They are preserved in the raw data and should not be silently changed to positive producing days or zero production.

## Missing and invalid values by year

Counts distinguish blank, `NULL`, `NR`, `NA`, numeric zero, unexpected text, negatives, and producing days above the calendar month. Missing-value markers are never converted to zero in this audit.

### Oil

| Year | Field | Blank | NULL | NR | NA | Zero | Unexpected text | Negative | Days > month |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2015 | Oil | 0 | 1070 | 0 | 0 | 14436 | 0 | 10 | — |
| 2015 | Wtr | 0 | 1070 | 0 | 0 | 15348 | 0 | 2 | — |
| 2015 | Gas | 0 | 1070 | 0 | 0 | 18306 | 0 | 0 | — |
| 2015 | Days | 0 | 1070 | 0 | 0 | 12691 | 0 | 0 | 1 |
| 2015 | Runs | 0 | 0 | 0 | 0 | 17230 | 0 | 0 | — |
| 2015 | GasSold | 0 | 0 | 0 | 0 | 32022 | 0 | 19 | — |
| 2015 | Flared | 0 | 1070 | 0 | 0 | 52387 | 0 | 3 | — |
| 2016 | Oil | 0 | 1023 | 0 | 0 | 24318 | 0 | 6 | — |
| 2016 | Wtr | 0 | 1023 | 0 | 0 | 25628 | 0 | 0 | — |
| 2016 | Gas | 0 | 1023 | 0 | 0 | 29463 | 0 | 0 | — |
| 2016 | Days | 0 | 1023 | 0 | 0 | 21689 | 0 | 0 | 5 |
| 2016 | Runs | 0 | 0 | 0 | 0 | 28338 | 0 | 0 | — |
| 2016 | GasSold | 0 | 0 | 0 | 0 | 48076 | 0 | 0 | — |
| 2016 | Flared | 0 | 1023 | 0 | 0 | 90690 | 0 | 0 | — |
| 2017 | Oil | 0 | 1670 | 0 | 0 | 25024 | 0 | 2 | — |
| 2017 | Wtr | 0 | 1670 | 0 | 0 | 26226 | 0 | 0 | — |
| 2017 | Gas | 0 | 1670 | 0 | 0 | 30589 | 0 | 0 | — |
| 2017 | Days | 0 | 1670 | 0 | 0 | 22203 | 0 | 0 | 2 |
| 2017 | Runs | 0 | 0 | 0 | 0 | 28502 | 0 | 0 | — |
| 2017 | GasSold | 0 | 0 | 0 | 0 | 51126 | 0 | 0 | — |
| 2017 | Flared | 0 | 1670 | 0 | 0 | 97820 | 0 | 0 | — |
| 2018 | Oil | 0 | 2053 | 0 | 0 | 25982 | 0 | 2 | — |
| 2018 | Wtr | 0 | 2053 | 0 | 0 | 27232 | 0 | 0 | — |
| 2018 | Gas | 0 | 2053 | 0 | 0 | 32552 | 0 | 0 | — |
| 2018 | Days | 0 | 2053 | 0 | 0 | 22702 | 0 | 0 | 4 |
| 2018 | Runs | 0 | 0 | 0 | 0 | 29694 | 0 | 0 | — |
| 2018 | GasSold | 0 | 0 | 0 | 0 | 53973 | 0 | 0 | — |
| 2018 | Flared | 0 | 2053 | 0 | 0 | 98352 | 0 | 0 | — |
| 2019 | Oil | 0 | 2007 | 0 | 0 | 29885 | 0 | 0 | — |
| 2019 | Wtr | 0 | 2007 | 0 | 0 | 30635 | 0 | 0 | — |
| 2019 | Gas | 0 | 2007 | 0 | 0 | 35901 | 0 | 0 | — |
| 2019 | Days | 0 | 2007 | 0 | 0 | 26422 | 0 | 0 | 0 |
| 2019 | Runs | 0 | 0 | 0 | 0 | 32821 | 0 | 0 | — |
| 2019 | GasSold | 0 | 0 | 0 | 0 | 61848 | 0 | 0 | — |
| 2019 | Flared | 0 | 2007 | 0 | 0 | 95414 | 0 | 0 | — |
| 2020 | Oil | 0 | 1209 | 0 | 0 | 48532 | 0 | 0 | — |
| 2020 | Wtr | 0 | 1209 | 0 | 0 | 49341 | 0 | 0 | — |
| 2020 | Gas | 0 | 1209 | 0 | 0 | 51507 | 0 | 0 | — |
| 2020 | Days | 0 | 1209 | 0 | 0 | 44193 | 0 | 0 | 0 |
| 2020 | Runs | 0 | 0 | 0 | 0 | 53398 | 0 | 0 | — |
| 2020 | GasSold | 0 | 0 | 0 | 0 | 77711 | 0 | 0 | — |
| 2020 | Flared | 0 | 1209 | 0 | 0 | 117384 | 0 | 0 | — |
| 2021 | Oil | 0 | 880 | 0 | 0 | 32738 | 0 | 0 | — |
| 2021 | Wtr | 0 | 880 | 0 | 0 | 33143 | 0 | 0 | — |
| 2021 | Gas | 0 | 880 | 0 | 0 | 36535 | 0 | 0 | — |
| 2021 | Days | 0 | 880 | 0 | 0 | 29076 | 0 | 0 | 0 |
| 2021 | Runs | 0 | 0 | 0 | 0 | 35804 | 0 | 0 | — |
| 2021 | GasSold | 0 | 0 | 0 | 0 | 61862 | 0 | 0 | — |
| 2021 | Flared | 0 | 880 | 0 | 0 | 109821 | 0 | 0 | — |
| 2022 | Oil | 0 | 1062 | 0 | 0 | 30940 | 0 | 0 | — |
| 2022 | Wtr | 0 | 1062 | 0 | 0 | 31218 | 0 | 1 | — |
| 2022 | Gas | 0 | 1062 | 0 | 0 | 35211 | 0 | 0 | — |
| 2022 | Days | 0 | 1062 | 0 | 0 | 27348 | 0 | 0 | 3 |
| 2022 | Runs | 0 | 0 | 0 | 0 | 33921 | 0 | 0 | — |
| 2022 | GasSold | 0 | 0 | 0 | 0 | 58947 | 0 | 0 | — |
| 2022 | Flared | 0 | 1062 | 0 | 0 | 107320 | 0 | 0 | — |
| 2023 | Oil | 0 | 1385 | 0 | 0 | 30551 | 0 | 0 | — |
| 2023 | Wtr | 0 | 1385 | 0 | 0 | 30881 | 0 | 0 | — |
| 2023 | Gas | 0 | 1385 | 0 | 0 | 34535 | 0 | 0 | — |
| 2023 | Days | 0 | 1385 | 0 | 0 | 26732 | 0 | 0 | 0 |
| 2023 | Runs | 0 | 0 | 0 | 0 | 33801 | 0 | 0 | — |
| 2023 | GasSold | 0 | 0 | 0 | 0 | 58192 | 0 | 0 | — |
| 2023 | Flared | 0 | 1385 | 0 | 0 | 103140 | 0 | 0 | — |
| 2024 | Oil | 0 | 1754 | 0 | 0 | 30067 | 0 | 0 | — |
| 2024 | Wtr | 0 | 1754 | 0 | 0 | 30370 | 0 | 0 | — |
| 2024 | Gas | 0 | 1754 | 0 | 0 | 33494 | 0 | 0 | — |
| 2024 | Days | 0 | 1754 | 0 | 0 | 26461 | 0 | 0 | 5 |
| 2024 | Runs | 0 | 0 | 0 | 0 | 33777 | 0 | 0 | — |
| 2024 | GasSold | 0 | 0 | 0 | 0 | 57417 | 0 | 0 | — |
| 2024 | Flared | 0 | 1754 | 0 | 0 | 98510 | 0 | 0 | — |
| 2025 | Oil | 0 | 1986 | 0 | 0 | 34412 | 0 | 0 | — |
| 2025 | Wtr | 0 | 1986 | 0 | 0 | 35019 | 0 | 0 | — |
| 2025 | Gas | 0 | 1986 | 0 | 0 | 38041 | 0 | 0 | — |
| 2025 | Days | 0 | 1986 | 0 | 0 | 31139 | 0 | 0 | 0 |
| 2025 | Runs | 0 | 0 | 0 | 0 | 37861 | 0 | 0 | — |
| 2025 | GasSold | 0 | 0 | 0 | 0 | 61947 | 0 | 0 | — |
| 2025 | Flared | 0 | 1986 | 0 | 0 | 102196 | 0 | 0 | — |

### SkimmedCrudeRecovery

| Year | Field | Blank | NULL | NR | NA | Zero | Unexpected text | Negative | Days > month |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2015 | Oil | 0 | 3 | 0 | 0 | 451 | 0 | 0 | — |
| 2015 | Wtr | 0 | 3 | 0 | 0 | 1264 | 0 | 0 | — |
| 2015 | Gas | 0 | 0 | 1506 | 0 | 0 | 0 | 0 | — |
| 2015 | Days | 0 | 3 | 0 | 0 | 1503 | 0 | 0 | 0 |
| 2015 | Runs | 0 | 0 | 0 | 0 | 676 | 0 | 0 | — |
| 2015 | GasSold | 0 | 0 | 1506 | 0 | 0 | 0 | 0 | — |
| 2015 | Flared | 0 | 0 | 1506 | 0 | 0 | 0 | 0 | — |
| 2016 | Oil | 0 | 11 | 0 | 0 | 1009 | 0 | 0 | — |
| 2016 | Wtr | 0 | 11 | 0 | 0 | 2145 | 0 | 0 | — |
| 2016 | Gas | 0 | 0 | 2530 | 0 | 0 | 0 | 0 | — |
| 2016 | Days | 0 | 11 | 0 | 0 | 2518 | 0 | 0 | 0 |
| 2016 | Runs | 0 | 0 | 0 | 0 | 1365 | 0 | 0 | — |
| 2016 | GasSold | 0 | 0 | 2530 | 0 | 0 | 0 | 0 | — |
| 2016 | Flared | 0 | 0 | 2530 | 0 | 0 | 0 | 0 | — |
| 2017 | Oil | 0 | 12 | 0 | 0 | 1152 | 0 | 0 | — |
| 2017 | Wtr | 0 | 12 | 0 | 0 | 2349 | 0 | 0 | — |
| 2017 | Gas | 0 | 0 | 2763 | 0 | 0 | 0 | 0 | — |
| 2017 | Days | 0 | 12 | 0 | 0 | 2751 | 0 | 0 | 0 |
| 2017 | Runs | 0 | 0 | 0 | 0 | 1527 | 0 | 0 | — |
| 2017 | GasSold | 0 | 0 | 2763 | 0 | 0 | 0 | 0 | — |
| 2017 | Flared | 0 | 0 | 2763 | 0 | 0 | 0 | 0 | — |
| 2018 | Oil | 0 | 23 | 0 | 0 | 1218 | 0 | 0 | — |
| 2018 | Wtr | 0 | 23 | 0 | 0 | 2467 | 0 | 0 | — |
| 2018 | Gas | 0 | 0 | 2895 | 0 | 0 | 0 | 0 | — |
| 2018 | Days | 0 | 23 | 0 | 0 | 2869 | 0 | 0 | 0 |
| 2018 | Runs | 0 | 0 | 0 | 0 | 1562 | 0 | 0 | — |
| 2018 | GasSold | 0 | 0 | 2895 | 0 | 0 | 0 | 0 | — |
| 2018 | Flared | 0 | 0 | 2895 | 0 | 0 | 0 | 0 | — |
| 2019 | Oil | 0 | 24 | 0 | 0 | 1347 | 0 | 0 | — |
| 2019 | Wtr | 0 | 24 | 0 | 0 | 2744 | 0 | 0 | — |
| 2019 | Gas | 0 | 0 | 3184 | 0 | 0 | 0 | 0 | — |
| 2019 | Days | 0 | 24 | 0 | 0 | 3145 | 0 | 0 | 0 |
| 2019 | Runs | 0 | 0 | 0 | 0 | 1700 | 0 | 0 | — |
| 2019 | GasSold | 0 | 0 | 3184 | 0 | 0 | 0 | 0 | — |
| 2019 | Flared | 0 | 0 | 3184 | 0 | 0 | 0 | 0 | — |
| 2020 | Oil | 0 | 24 | 0 | 0 | 1507 | 0 | 0 | — |
| 2020 | Wtr | 0 | 24 | 0 | 0 | 2743 | 0 | 0 | — |
| 2020 | Gas | 0 | 0 | 3206 | 0 | 0 | 0 | 0 | — |
| 2020 | Days | 0 | 24 | 0 | 0 | 3173 | 0 | 0 | 0 |
| 2020 | Runs | 0 | 0 | 0 | 0 | 1930 | 0 | 0 | — |
| 2020 | GasSold | 0 | 0 | 3206 | 0 | 0 | 0 | 0 | — |
| 2020 | Flared | 0 | 0 | 3206 | 0 | 0 | 0 | 0 | — |
| 2021 | Oil | 0 | 24 | 0 | 0 | 1733 | 0 | 0 | — |
| 2021 | Wtr | 0 | 24 | 0 | 0 | 2955 | 0 | 0 | — |
| 2021 | Gas | 0 | 0 | 3450 | 0 | 0 | 0 | 0 | — |
| 2021 | Days | 0 | 24 | 0 | 0 | 3414 | 0 | 0 | 0 |
| 2021 | Runs | 0 | 0 | 0 | 0 | 2146 | 0 | 0 | — |
| 2021 | GasSold | 0 | 0 | 3450 | 0 | 0 | 0 | 0 | — |
| 2021 | Flared | 0 | 0 | 3450 | 0 | 0 | 0 | 0 | — |
| 2022 | Oil | 0 | 24 | 0 | 0 | 1751 | 0 | 0 | — |
| 2022 | Wtr | 0 | 24 | 0 | 0 | 3119 | 0 | 0 | — |
| 2022 | Gas | 0 | 0 | 3648 | 0 | 0 | 0 | 0 | — |
| 2022 | Days | 0 | 24 | 0 | 0 | 3614 | 0 | 0 | 0 |
| 2022 | Runs | 0 | 0 | 0 | 0 | 2290 | 0 | 0 | — |
| 2022 | GasSold | 0 | 0 | 3648 | 0 | 0 | 0 | 0 | — |
| 2022 | Flared | 0 | 0 | 3648 | 0 | 0 | 0 | 0 | — |
| 2023 | Oil | 0 | 20 | 0 | 0 | 1788 | 0 | 0 | — |
| 2023 | Wtr | 0 | 20 | 0 | 0 | 3478 | 0 | 0 | — |
| 2023 | Gas | 0 | 0 | 3846 | 0 | 0 | 0 | 0 | — |
| 2023 | Days | 0 | 20 | 0 | 0 | 3819 | 0 | 0 | 0 |
| 2023 | Runs | 0 | 0 | 0 | 0 | 2343 | 0 | 0 | — |
| 2023 | GasSold | 0 | 0 | 3846 | 0 | 0 | 0 | 0 | — |
| 2023 | Flared | 0 | 0 | 3846 | 0 | 0 | 0 | 0 | — |
| 2024 | Oil | 0 | 12 | 0 | 0 | 1822 | 0 | 0 | — |
| 2024 | Wtr | 0 | 12 | 0 | 0 | 3401 | 0 | 0 | — |
| 2024 | Gas | 0 | 0 | 3413 | 0 | 0 | 0 | 0 | — |
| 2024 | Days | 0 | 12 | 0 | 0 | 3401 | 0 | 0 | 0 |
| 2024 | Runs | 0 | 0 | 0 | 0 | 2266 | 0 | 0 | — |
| 2024 | GasSold | 0 | 0 | 3413 | 0 | 0 | 0 | 0 | — |
| 2024 | Flared | 0 | 0 | 3413 | 0 | 0 | 0 | 0 | — |
| 2025 | Oil | 0 | 12 | 0 | 0 | 1714 | 0 | 0 | — |
| 2025 | Wtr | 0 | 12 | 0 | 0 | 3346 | 0 | 0 | — |
| 2025 | Gas | 0 | 0 | 3358 | 0 | 0 | 0 | 0 | — |
| 2025 | Days | 0 | 12 | 0 | 0 | 3346 | 0 | 0 | 0 |
| 2025 | Runs | 0 | 0 | 0 | 0 | 2216 | 0 | 0 | — |
| 2025 | GasSold | 0 | 0 | 3358 | 0 | 0 | 0 | 0 | — |
| 2025 | Flared | 0 | 0 | 3358 | 0 | 0 | 0 | 0 | — |

### Other fields with missing markers

| Year | Sheet | Field | Blank | NULL | NR | NA |
| --- | --- | --- | --- | --- | --- | --- |
| 2015 | SkimmedCrudeRecovery | Lat | 0 | 0 | 0 | 1506 |
| 2015 | SkimmedCrudeRecovery | Long | 0 | 0 | 0 | 1506 |
| 2015 | SkimmedCrudeRecovery | Quarter | 0 | 100 | 0 | 0 |
| 2016 | SkimmedCrudeRecovery | Lat | 0 | 0 | 0 | 2530 |
| 2016 | SkimmedCrudeRecovery | Long | 0 | 0 | 0 | 2530 |
| 2016 | SkimmedCrudeRecovery | Quarter | 6 | 178 | 0 | 0 |
| 2017 | SkimmedCrudeRecovery | Lat | 0 | 0 | 0 | 2763 |
| 2017 | SkimmedCrudeRecovery | Long | 0 | 0 | 0 | 2763 |
| 2017 | SkimmedCrudeRecovery | Quarter | 12 | 191 | 0 | 0 |
| 2018 | SkimmedCrudeRecovery | Lat | 0 | 0 | 0 | 2895 |
| 2018 | SkimmedCrudeRecovery | Long | 0 | 0 | 0 | 2895 |
| 2018 | SkimmedCrudeRecovery | Quarter | 7 | 204 | 0 | 0 |
| 2019 | SkimmedCrudeRecovery | Lat | 0 | 0 | 0 | 3184 |
| 2019 | SkimmedCrudeRecovery | Long | 0 | 0 | 0 | 3184 |
| 2019 | SkimmedCrudeRecovery | Quarter | 29 | 166 | 0 | 0 |
| 2020 | Oil | Quarter | 0 | 49 | 0 | 0 |
| 2020 | Oil | Range | 0 | 27 | 0 | 0 |
| 2020 | Oil | Section | 0 | 27 | 0 | 0 |
| 2020 | Oil | Township | 0 | 27 | 0 | 0 |
| 2020 | SkimmedCrudeRecovery | Lat | 0 | 0 | 0 | 3206 |
| 2020 | SkimmedCrudeRecovery | Long | 0 | 0 | 0 | 3206 |
| 2020 | SkimmedCrudeRecovery | Quarter | 61 | 146 | 0 | 0 |
| 2021 | Oil | Quarter | 0 | 89 | 0 | 0 |
| 2021 | SkimmedCrudeRecovery | Lat | 0 | 0 | 0 | 3450 |
| 2021 | SkimmedCrudeRecovery | Long | 0 | 0 | 0 | 3450 |
| 2021 | SkimmedCrudeRecovery | Quarter | 80 | 131 | 0 | 0 |
| 2022 | Oil | Quarter | 0 | 109 | 0 | 0 |
| 2022 | SkimmedCrudeRecovery | Lat | 0 | 0 | 0 | 3648 |
| 2022 | SkimmedCrudeRecovery | Long | 0 | 0 | 0 | 3648 |
| 2022 | SkimmedCrudeRecovery | Quarter | 117 | 131 | 0 | 0 |
| 2023 | Oil | Quarter | 0 | 18 | 0 | 0 |
| 2023 | SkimmedCrudeRecovery | Lat | 0 | 0 | 0 | 3846 |
| 2023 | SkimmedCrudeRecovery | Long | 0 | 0 | 0 | 3846 |
| 2023 | SkimmedCrudeRecovery | Quarter | 101 | 86 | 0 | 0 |
| 2024 | SkimmedCrudeRecovery | Lat | 0 | 0 | 0 | 3413 |
| 2024 | SkimmedCrudeRecovery | Long | 0 | 0 | 0 | 3413 |
| 2024 | SkimmedCrudeRecovery | Quarter | 11 | 0 | 0 | 0 |
| 2025 | SkimmedCrudeRecovery | Lat | 0 | 0 | 0 | 3358 |
| 2025 | SkimmedCrudeRecovery | Long | 0 | 0 | 0 | 3358 |
| 2025 | SkimmedCrudeRecovery | Quarter | 12 | 0 | 0 | 0 |

## Measurement units and interpretation

The workbook headers omit units. Official ND DMR [Form 5](https://www.dmr.nd.gov/oilgas/rules/forms/form5.PDF) labels clean oil, water, and runs in barrels and producing time in days. Its instructions define a barrel as 42 gallons. DMR's [production-history example](https://www.dmr.nd.gov/oilgas/Subscription_Services.pdf) labels oil and water `BBLS` and gas produced/sold `MCF`; it describes vented/flared gas in MCF. These sources support interpreting `Oil`, `Wtr`, and `Runs` as barrels, `Gas`, `GasSold`, and `Flared` as MCF, and `Days` as days. The examples are related DMR reporting materials rather than a field-level dictionary for these XLSX exports, so confirm any export-specific exceptions before modeling.

## Normalization recommendations

- Preserve each workbook and its provenance sidecar unchanged. Keep the download coverage JSON as a separate run record; unavailable months are not zero-production months.
- Normalize column names and types in a separate processed layer. Store API and FileNo as text identifiers, month as a date, pool as the original string, and measurement units in metadata.
- Represent blank, `NULL`, `NR`, and `NA` with distinct reason codes alongside nullable numeric values. Keep reported numeric zero distinct.
- Keep pool-level rows. Test the candidate key and review any collisions before defining a row-level primary key or constructing a well-level series.
- Exclude `SkimmedCrudeRecovery` from an oil-well forecasting panel. Do not split the `BAKKEN` pool into Bakken versus Three Forks from well-name suffixes alone.
- Carry zero-day positive-volume and other quality flags into processed data for sensitivity analysis; do not drop or correct flagged records automatically.
- Process workbooks one at a time, then write partitioned Parquet by production year/month for scalable downstream analysis.
