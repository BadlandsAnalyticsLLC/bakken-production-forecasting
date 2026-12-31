# Validation-label timing audit and fixed-model sensitivity

This is a **separate sensitivity**, not a replacement for the frozen 2024--2025 primary evaluation. It reads saved predictions, does not fit, tune, or select models, and applies the same filter to all six methods within each horizon (four baselines and two XGBoost models).

## Availability audit

The gold layer defines a forecast issue date as origin month-end plus 45 days. This audit assumes the final month's validation production becomes usable at that target month-end plus 45 days. All complete validation labels used for model selection end by December 2023, so their latest assumed availability date is **14 February 2024**. The earliest complete test issue date is **15 December 2023** for every horizon. Thus not all validation labels could have been available before the earliest test forecasts. The test filter uses issue date **strictly after 14 February 2024**; the earliest retained issue date is 16 March 2024.

| Horizon | Complete validation labels | Complete primary test origins | Retained after cutoff | Excluded early origins |
| --- | ---: | ---: | ---: | ---: |
| 3 months | 33,852 | 87,288 | 76,133 (87.2%) | 11,155 |
| 6 months | 23,269 | 74,536 | 63,425 (85.1%) | 11,111 |
| 12 months | 3,210 | 49,675 | 38,634 (77.8%) | 11,041 |

## Sensitivity results: unchanged predictions, later issue dates

All volumes below are cumulative barrels per well-origin. MAE reduction compares the fixed selected model to exponential decline on identical retained origins. Portfolio WAPE aggregates cumulative forecasts by target-start month; overlapping windows remain.

| Horizon | Model | Origins | Wells | MAE (bbl) | WAPE | Portfolio WAPE | MAE reduction vs exp. |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 3 months | xgboost_direct | 76,133 | 4,221 | 2,308.6 | 30.5% | 7.1% | 33.0% |
| 3 months | exponential | 76,133 | 4,221 | 3,446.6 | 45.6% | 8.4% | 0.0% |
| 6 months | xgboost_direct | 63,425 | 4,169 | 4,221.4 | 29.4% | 9.0% | 42.1% |
| 6 months | exponential | 63,425 | 4,169 | 7,285.6 | 50.8% | 12.8% | 0.0% |
| 12 months | xgboost_hybrid | 38,634 | 4,022 | 7,596.2 | 28.9% | 8.2% | 53.5% |
| 12 months | exponential | 38,634 | 4,022 | 16,330.2 | 62.2% | 21.1% | 0.0% |

This subset is descriptive and was defined after the primary evaluation. It removes early test issue dates but cannot reconstruct historical workbook vintages or actual DMR release timestamps. Validation selection remained fixed and was not repeated on this subset.

Full six-method-per-horizon results: [validation_timing_sensitivity.csv](validation_timing_sensitivity.csv). Per-horizon counts and dates: [validation_timing_audit.csv](validation_timing_audit.csv).
