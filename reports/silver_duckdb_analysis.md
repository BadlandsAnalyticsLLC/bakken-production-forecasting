# DuckDB analysis of silver production

Run `python -m bakken_production.silver_analysis` to query the normalized Parquet files. The analysis uses `Oil` rows for production and well histories; the separate recovery sheet is counted but excluded from these summaries. Pool-level rows are retained and summed as reported.

Parquet files scanned: **128**.

| Sheet | Rows | Workbooks |
| --- | --- | --- |
| Oil | 2344436 | 128 |
| SkimmedCrudeRecovery | 33799 | 128 |

## Production trends and unique wells

| Year | Months | Pool rows | Unique APIs | Oil bbl | Water bbl | Gas MCF | Zero-day positive rows |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2015 | 8 | 115439 | 14696 | 273897751 | 315323857 | 385278733 | 595 |
| 2016 | 12 | 179609 | 15306 | 362919338 | 434812107 | 583554307 | 289 |
| 2017 | 12 | 188461 | 16200 | 364389043 | 472137006 | 647411340 | 298 |
| 2018 | 12 | 200906 | 17365 | 426598297 | 578205865 | 815145378 | 235 |
| 2019 | 12 | 215017 | 18477 | 486065504 | 692890222 | 1018862145 | 181 |
| 2020 | 12 | 225057 | 18958 | 410546915 | 615502626 | 950833081 | 348 |
| 2021 | 12 | 228340 | 19373 | 388141119 | 623181444 | 1049457965 | 182 |
| 2022 | 12 | 233504 | 19942 | 364614180 | 612563525 | 1041168594 | 206 |
| 2023 | 12 | 242822 | 20732 | 404492518 | 708348969 | 1149735196 | 220 |
| 2024 | 12 | 253600 | 21548 | 406742941 | 746011925 | 1211315729 | 585 |
| 2025 | 12 | 261681 | 22194 | 385585449 | 745356224 | 1209176177 | 536 |

The full monthly series is in [silver_monthly_trends.csv](silver_monthly_trends.csv). These are sums of reported pool rows, with null measurements excluded and reported zeros included. Repeated candidate keys remain in the sums and require review before statewide or well-level reconciliation.

## Pool distribution

| Pool | Rows | Unique APIs | Oil bbl |
| --- | --- | --- | --- |
| BAKKEN | 1869564 | 19319 | 3992240074 |
| MADISON | 230496 | 2365 | 54845635 |
| SANISH | 37975 | 418 | 129226797 |
| RED RIVER | 20651 | 221 | 7706290 |
| PIERRE | 18922 | 164 | 0 |
| SOUTH RED RIVER B | 18709 | 155 | 18221437 |
| CONFIDENTIAL | 16099 | 4242 | None |
| SPEARFISH/CHARLES | 15501 | 134 | 3352855 |
| NORTH RED RIVER B | 14950 | 120 | 23840120 |
| SPEARFISH | 13800 | 123 | 2535243 |
| DUPEROW | 12199 | 134 | 3105837 |
| BIRDBEAR | 11847 | 116 | 2068933 |
| BAKKEN/THREE FORKS | 6850 | 57 | 16356995 |
| SPEARFISH/MADISON | 6469 | 57 | 1098683 |
| ORDOVICIAN | 6243 | 56 | 2489108 |
| TYLER | 6068 | 59 | 1156452 |
| MIDALE/NESSON | 5131 | 43 | 787830 |
| HEATH | 5007 | 51 | 1038500 |
| DEVONIAN | 4971 | 66 | 2600440 |
| STONEWALL | 4365 | 56 | 1113051 |

The full year-by-pool table is in [silver_pool_by_year.csv](silver_pool_by_year.csv). `BAKKEN` is a reported pool label; it does not separately identify all Three Forks wells.

## Well production history lengths and missing months

| Unique APIs | Minimum observed months | Median observed months | Maximum observed months | Missing well-months within spans | Wells with gaps |
| --- | --- | --- | --- | --- | --- |
| 23912 | 1 | 128.0 | 128 | 5363 | 713 |

| Observed months per well | Wells |
| --- | --- |
| 1-11 | 936 |
| 12-35 | 2313 |
| 36-59 | 1702 |
| 60+ | 18961 |

The largest observed gap between the first and last Oil-sheet months was 77 months. The local audit retains the well-level examples; identifiers and individual histories are omitted from this publication copy.



A missing month here means a well has no Oil-sheet row between its first and last observed months. It is not assumed to have zero production. Pool changes and missing source reports can also affect continuity.

Unavailable or failed source months in the coverage log: 2015-01, 2015-02, 2015-03, 2015-04.

No forecasting features or models were created.
