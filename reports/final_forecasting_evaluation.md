# Final held-out Bakken forecasting evaluation

## Frozen protocol and scope

The [evaluation lock](final_evaluation_lock.json) was written at **2026-12-31T00:07:36.436545+00:00**, before any 2024–2025 test outcome was scored. It records hashes for all 128 raw workbooks, 128 silver files, gold and baseline artifacts, six trained XGBoost model JSON files, preprocessing definitions, source code, selection rules, metrics, and uncertainty settings. The score and evaluation commands verify this lock before reading test labels. No model was tuned, refitted, or selected using test performance.

The primary models were fixed from validation: **direct XGBoost at 3 and 6 months; hybrid XGBoost at 12 months**. All six trained XGBoost horizon/approach combinations and the four baseline methods are included below on identical complete test origins within each horizon. A forecast origin is a valid Oil-sheet `BAKKEN` record in the gold population. The full target window must be observed, valid, and contained in the 2024–2025 test split; missing months are not imputed and reported zero months count as observed. Exact duplicate source rows were collapsed only in the analysis population, and conflicting keys were quarantined upstream.

## Primary held-out results

MAE and RMSE are cumulative barrels. WAPE is `100 × Σ|forecast − actual| / Σ actual`; signed bias is `100 × Σ(forecast − actual) / Σ actual`, with positive values indicating overforecast. The locked primary results are:

| horizon | model | n | wells | mae_bbl | rmse_bbl | wape_pct | signed_bias_pct |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 3 | xgboost_direct | 87,288 | 4,222 | 2,334.20 | 4,796.00 | 30.10 | 6.70 |
| 6 | xgboost_direct | 74,536 | 4,169 | 4,227.40 | 8,364.40 | 28.80 | 8.50 |
| 12 | xgboost_hybrid | 49,675 | 4,035 | 7,598.50 | 14,623.90 | 28.30 | 7.90 |

## Eligibility coverage and selection bias

| horizon | candidate_origins | complete_origins | complete_pct | candidate_wells | complete_wells | missing_window_origins | invalid_window_origins |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 3 | 87,578 | 87,288 | 99.67 | 4,223 | 4,222 | 82 | 208 |
| 6 | 75,011 | 74,536 | 99.37 | 4,171 | 4,169 | 130 | 345 |
| 12 | 50,297 | 49,675 | 98.76 | 4,056 | 4,035 | 156 | 466 |

Coverage is conditional on the earlier gold population: 4,322 wells and 286,206 valid observed Bakken origins. Its inception-like rules exclude wells first observed before 2016, wells without positive first observed oil and days, and wells with an earlier Oil-sheet pool record. Thus this is an existing-well, first-*observed* cohort, not a verified first-ever production cohort. Complete target windows further select continuously valid reporters and can underrepresent shut-ins, pool transitions, and reporting disruptions. Test horizons have different origin months and cohort mixes. Repeated origins for the same well are not independent.

## All methods on identical origins

The table includes the five other methods for each horizon. The primary rows above and these rows share exactly the same API–origin–horizon keys and actual oil values.

| horizon | model | n | wells | mae_bbl | rmse_bbl | wape_pct | signed_bias_pct |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 3 | exponential | 87,288 | 4,222 | 3,594.00 | 9,193.10 | 46.40 | 8.70 |
| 3 | hyperbolic | 87,288 | 4,222 | 3,675.90 | 9,805.40 | 47.40 | 17.60 |
| 3 | persistence | 87,288 | 4,222 | 4,069.80 | 9,962.60 | 52.50 | 26.10 |
| 3 | trailing3 | 87,288 | 4,222 | 4,247.70 | 10,334.80 | 54.80 | 33.20 |
| 3 | xgboost_hybrid | 87,288 | 4,222 | 2,365.50 | 4,894.10 | 30.50 | 7.80 |
| 6 | exponential | 74,536 | 4,169 | 7,590.50 | 19,587.10 | 51.70 | 13.20 |
| 6 | hyperbolic | 74,536 | 4,169 | 7,807.80 | 21,112.20 | 53.20 | 24.00 |
| 6 | persistence | 74,536 | 4,169 | 9,113.90 | 21,825.90 | 62.10 | 37.50 |
| 6 | trailing3 | 74,536 | 4,169 | 9,443.20 | 22,568.90 | 64.30 | 44.80 |
| 6 | xgboost_hybrid | 74,536 | 4,169 | 4,141.40 | 8,397.80 | 28.20 | 5.50 |
| 12 | exponential | 49,675 | 4,035 | 17,043.50 | 44,191.80 | 63.50 | 22.00 |
| 12 | hyperbolic | 49,675 | 4,035 | 17,627.00 | 48,001.30 | 65.70 | 35.50 |
| 12 | persistence | 49,675 | 4,035 | 21,508.40 | 50,522.40 | 80.10 | 56.70 |
| 12 | trailing3 | 49,675 | 4,035 | 22,298.90 | 51,972.40 | 83.10 | 65.50 |
| 12 | xgboost_direct | 49,675 | 4,035 | 7,934.80 | 14,553.30 | 29.60 | 10.50 |

## Relative error reductions versus exponential decline

Positive values represent reduced error. Each denominator is computed on identical test origins. Portfolio WAPE reduction uses absolute errors after aggregation by first target month.

| horizon | model | mae_reduction_pct | rmse_reduction_pct | wape_reduction_pct | portfolio_wape_reduction_pct |
| --- | --- | --- | --- | --- | --- |
| 3 | xgboost_direct | 35.10 | 47.80 | 35.10 | 19.60 |
| 3 | xgboost_hybrid | 34.20 | 46.80 | 34.20 | 7.70 |
| 6 | xgboost_direct | 44.30 | 57.30 | 44.30 | 35.80 |
| 6 | xgboost_hybrid | 45.40 | 57.10 | 45.40 | 58.60 |
| 12 | xgboost_direct | 53.40 | 67.10 | 53.40 | 52.20 |
| 12 | xgboost_hybrid | 55.40 | 66.90 | 55.40 | 64.00 |

## Paired uncertainty

The estimand is the **per-origin improvement in absolute error**: comparator absolute error minus XGBoost absolute error. Positive values favor XGBoost. A paired two-way bootstrap resamples wells with replacement, keeping each well's complete repeated-origin history together, and resamples contiguous circular blocks of first target months. Block length is `min(horizon, max(2, floor(T/2)))` for the `T` observed target-start months. The same sampled weights apply to both forecasts in each pair. The lock fixes 1,000 draws and seed 20261230. The intervals quantify sampling variation under that resampling scheme; they do not correct historical data revisions or remove selection bias. The 12-month test has few independent calendar blocks, so its time uncertainty is especially approximate.

| horizon | comparison | n | wells | target_start_months | mean_improvement_bbl | ci_low_bbl | ci_high_bbl |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 3 | xgboost_direct_vs_exponential | 87,288 | 4,222 | 22 | 1,259.80 | 977.10 | 1,585.40 |
| 6 | xgboost_direct_vs_exponential | 74,536 | 4,169 | 19 | 3,363.10 | 2,584.50 | 4,110.10 |
| 12 | xgboost_hybrid_vs_exponential | 49,675 | 4,035 | 13 | 9,445.10 | 7,964.70 | 10,941.00 |

The [paired interval dataset (local-only)](../data/processed/final_evaluation/paired_intervals.parquet) also includes direct and hybrid versus exponential for every horizon and each preselected model versus persistence, trailing average, and hyperbolic decline.

## Portfolio forecasting

For each first target month, oil is summed over the same eligible wells before error is calculated. Portfolio WAPE is `100 × Σ|monthly portfolio forecast − monthly portfolio actual| / Σ monthly portfolio actual`. Target windows overlap, so this is a forecast-origin portfolio series, not non-overlapping produced barrels.

| horizon | model | target_start_months | portfolio_wape_pct | portfolio_bias_pct |
| --- | --- | --- | --- | --- |
| 3 | exponential | 22 | 8.70 | 8.70 |
| 3 | hyperbolic | 22 | 17.60 | 17.60 |
| 3 | persistence | 22 | 26.10 | 26.10 |
| 3 | trailing3 | 22 | 33.20 | 33.20 |
| 3 | xgboost_direct | 22 | 7.00 | 6.70 |
| 3 | xgboost_hybrid | 22 | 8.00 | 7.80 |
| 6 | exponential | 19 | 13.20 | 13.20 |
| 6 | hyperbolic | 19 | 24.00 | 24.00 |
| 6 | persistence | 19 | 37.50 | 37.50 |
| 6 | trailing3 | 19 | 44.80 | 44.80 |
| 6 | xgboost_direct | 19 | 8.50 | 8.50 |
| 6 | xgboost_hybrid | 19 | 5.50 | 5.50 |
| 12 | exponential | 13 | 22.00 | 22.00 |
| 12 | hyperbolic | 13 | 35.50 | 35.50 |
| 12 | persistence | 13 | 56.70 | 56.70 |
| 12 | trailing3 | 13 | 65.50 | 65.50 |
| 12 | xgboost_direct | 13 | 10.50 | 10.50 |
| 12 | xgboost_hybrid | 13 | 7.90 | 7.90 |

## Performance by observed age, vintage, and origin volume

These are descriptive segments with sample sizes; they do not establish causal operator or cohort effects. The full [metrics dataset (local-only)](../data/processed/final_evaluation/metrics.parquet) contains MAE, RMSE, WAPE, and signed bias for every method in every segment.

### Observed well age

| horizon | age_months | model | n | mae_bbl | wape_pct |
| --- | --- | --- | --- | --- | --- |
| 3 | 00-05 | exponential | 3,728 | 27,489.90 | 65.00 |
| 3 | 00-05 | xgboost_direct | 3,728 | 11,687.70 | 27.60 |
| 3 | 06-11 | exponential | 4,498 | 13,003.70 | 56.10 |
| 3 | 06-11 | xgboost_direct | 4,498 | 5,081.10 | 21.90 |
| 3 | 12-23 | exponential | 9,758 | 4,971.80 | 39.50 |
| 3 | 12-23 | xgboost_direct | 9,758 | 3,139.00 | 25.00 |
| 3 | 24-35 | exponential | 8,813 | 2,613.80 | 33.60 |
| 3 | 24-35 | xgboost_direct | 8,813 | 2,177.90 | 28.00 |
| 3 | 36+ | exponential | 60,491 | 1,342.20 | 36.40 |
| 3 | 36+ | xgboost_direct | 60,491 | 1,446.50 | 39.20 |
| 6 | 00-05 | exponential | 3,446 | 59,127.90 | 81.30 |
| 6 | 00-05 | xgboost_direct | 3,446 | 18,767.80 | 25.80 |
| 6 | 06-11 | exponential | 3,943 | 26,628.20 | 65.10 |
| 6 | 06-11 | xgboost_direct | 3,943 | 8,939.30 | 21.90 |
| 6 | 12-23 | exponential | 8,539 | 9,806.00 | 42.20 |
| 6 | 12-23 | xgboost_direct | 8,539 | 5,319.70 | 22.90 |
| 6 | 24-35 | exponential | 7,352 | 5,297.60 | 35.30 |
| 6 | 24-35 | xgboost_direct | 7,352 | 4,166.40 | 27.70 |
| 6 | 36+ | exponential | 51,256 | 2,620.80 | 36.00 |
| 6 | 36+ | xgboost_direct | 51,256 | 2,714.10 | 37.20 |
| 12 | 00-05 | exponential | 2,498 | 129,358.20 | 112.20 |
| 12 | 00-05 | xgboost_hybrid | 2,498 | 30,590.90 | 26.50 |
| 12 | 06-11 | exponential | 2,949 | 56,492.50 | 86.30 |
| 12 | 06-11 | xgboost_hybrid | 2,949 | 15,210.40 | 23.20 |
| 12 | 12-23 | exponential | 5,794 | 20,743.00 | 50.00 |
| 12 | 12-23 | xgboost_hybrid | 5,794 | 9,074.20 | 21.90 |
| 12 | 24-35 | exponential | 4,759 | 11,517.30 | 41.60 |
| 12 | 24-35 | xgboost_hybrid | 4,759 | 7,558.90 | 27.30 |
| 12 | 36+ | exponential | 33,675 | 5,401.90 | 37.90 |
| 12 | 36+ | xgboost_hybrid | 33,675 | 4,978.00 | 34.90 |

### First-observed production year

| horizon | vintage | model | n | mae_bbl | wape_pct |
| --- | --- | --- | --- | --- | --- |
| 3 | 2016 | xgboost_direct | 8,610 | 1,083.40 | 42.70 |
| 3 | 2017 | xgboost_direct | 10,859 | 1,392.00 | 43.30 |
| 3 | 2018 | xgboost_direct | 14,872 | 1,417.80 | 39.20 |
| 3 | 2019 | xgboost_direct | 14,610 | 1,402.70 | 38.10 |
| 3 | 2020 | xgboost_direct | 6,170 | 1,662.80 | 34.30 |
| 3 | 2021 | xgboost_direct | 7,961 | 2,244.00 | 35.40 |
| 3 | 2022 | xgboost_direct | 9,022 | 2,461.90 | 25.30 |
| 3 | 2023 | xgboost_direct | 10,089 | 4,340.60 | 24.80 |
| 3 | 2024 | xgboost_direct | 4,662 | 8,170.10 | 25.70 |
| 3 | 2025 | xgboost_direct | 433 | 12,730.30 | 29.50 |
| 6 | 2016 | xgboost_direct | 7,408 | 2,030.30 | 40.10 |
| 6 | 2017 | xgboost_direct | 9,334 | 2,588.80 | 40.40 |
| 6 | 2018 | xgboost_direct | 12,792 | 2,553.40 | 35.30 |
| 6 | 2019 | xgboost_direct | 12,591 | 2,636.30 | 35.90 |
| 6 | 2020 | xgboost_direct | 5,324 | 3,324.70 | 34.50 |
| 6 | 2021 | xgboost_direct | 6,857 | 4,496.20 | 35.80 |
| 6 | 2022 | xgboost_direct | 7,775 | 4,360.70 | 22.80 |
| 6 | 2023 | xgboost_direct | 8,686 | 7,998.00 | 23.60 |
| 6 | 2024 | xgboost_direct | 3,610 | 15,078.80 | 24.70 |
| 6 | 2025 | xgboost_direct | 159 | 23,217.80 | 32.40 |
| 12 | 2016 | xgboost_hybrid | 5,025 | 3,615.20 | 36.00 |
| 12 | 2017 | xgboost_hybrid | 6,322 | 4,962.00 | 38.90 |
| 12 | 2018 | xgboost_hybrid | 8,695 | 4,876.30 | 33.80 |
| 12 | 2019 | xgboost_hybrid | 8,574 | 5,062.20 | 34.60 |
| 12 | 2020 | xgboost_hybrid | 3,634 | 6,530.10 | 34.10 |
| 12 | 2021 | xgboost_hybrid | 4,674 | 7,376.00 | 29.70 |
| 12 | 2022 | xgboost_hybrid | 5,307 | 8,175.00 | 21.60 |
| 12 | 2023 | xgboost_hybrid | 5,895 | 15,927.50 | 24.10 |
| 12 | 2024 | xgboost_hybrid | 1,549 | 30,104.00 | 26.50 |

### Origin-month oil volume

| horizon | origin_oil_bbl | model | n | mae_bbl | wape_pct |
| --- | --- | --- | --- | --- | --- |
| 3 | 0-1000 | xgboost_direct | 26,258 | 1,287.30 | 50.40 |
| 3 | 1000-5000 | xgboost_direct | 43,352 | 1,600.20 | 27.40 |
| 3 | 5000+ | xgboost_direct | 13,624 | 5,676.20 | 22.90 |
| 3 | zero | xgboost_direct | 4,054 | 5,733.60 | 122.20 |
| 6 | 0-1000 | xgboost_direct | 21,894 | 2,340.70 | 46.00 |
| 6 | 1000-5000 | xgboost_direct | 37,169 | 3,017.40 | 27.00 |
| 6 | 5000+ | xgboost_direct | 12,147 | 9,702.40 | 22.10 |
| 6 | zero | xgboost_direct | 3,326 | 10,174.30 | 102.00 |
| 12 | 0-1000 | xgboost_hybrid | 13,991 | 4,061.10 | 40.20 |
| 12 | 1000-5000 | xgboost_hybrid | 25,035 | 5,433.90 | 26.00 |
| 12 | 5000+ | xgboost_hybrid | 8,683 | 16,710.30 | 23.20 |
| 12 | zero | xgboost_hybrid | 1,966 | 20,092.00 | 89.50 |

## Validation to test generalization

Validation scores were used for hyperparameter and stopping-iteration selection, so they are optimistic development estimates. The table compares each fixed primary model on validation and untouched test origins. The cohorts, target-start months, and sample sizes differ; a change is not solely a model effect.

| horizon | model | validation_n | test_n | validation_mae_bbl | test_mae_bbl | validation_wape_pct | test_wape_pct |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 3 | xgboost_direct | 33,852 | 87,288 | 2,973.30 | 2,334.20 | 30.80 | 30.10 |
| 6 | xgboost_direct | 23,269 | 74,536 | 5,070.80 | 4,227.40 | 28.30 | 28.80 |
| 12 | xgboost_hybrid | 3,210 | 49,675 | 8,362.80 | 7,598.50 | 25.90 | 28.30 |

## Representative successful and unsuccessful forecasts

The locked case rule selects the 10th and 90th percentiles of **well-level 3-month WAPE**, among wells with at least six complete test origins and positive total actual oil. These are illustrative quantiles, not the best and worst observed wells. The choice was declared before test scoring.

The two illustrative wells each have 22 complete test origins. Well identifiers and well-specific totals are withheld from this publication copy; the original audited report remains local. The anonymized figure below displays derived three-month cumulative forecasts, not source workbook rows.

## Figures and data limitations

- [test_overall_accuracy SVG](figures/final_evaluation/test_overall_accuracy.svg) ([300 dpi PNG](figures/final_evaluation/test_overall_accuracy.png))
- [test_portfolio SVG](figures/final_evaluation/test_portfolio.svg) ([300 dpi PNG](figures/final_evaluation/test_portfolio.png))
- [test_paired_improvement_ci SVG](figures/final_evaluation/test_paired_improvement_ci.svg) ([300 dpi PNG](figures/final_evaluation/test_paired_improvement_ci.png))
- [test_age_accuracy SVG](figures/final_evaluation/test_age_accuracy.svg) ([300 dpi PNG](figures/final_evaluation/test_age_accuracy.png))
- [test_representative_cases SVG](figures/final_evaluation/test_representative_cases.svg) ([300 dpi PNG](figures/final_evaluation/test_representative_cases.png))

Each figure has vector SVG and 300 dpi PNG versions. The gold layer assumes a fixed **45-day reporting delay** from origin month-end and targets the first full subsequent month. Actual DMR release dates can vary. Historical workbooks may contain revisions made after the assumed forecast issue date; archived vintages are unavailable, so point-in-time values cannot be certified. Future production interruptions and reporting status are not model inputs. Raw, silver, gold, baseline, and trained XGBoost artifacts remain byte-for-byte unchanged.

Reproduce with `python -m bakken_production.final_forecasting freeze`, then `python -m bakken_production.final_forecasting score`, then `python -m bakken_production.final_evaluation`. Saved test forecasts, fitted baseline parameters, coverage, segmented metrics, portfolio series, paired intervals, case selections, figures, and hashes are under `data/processed/final_evaluation/` and `reports/figures/final_evaluation/`.
