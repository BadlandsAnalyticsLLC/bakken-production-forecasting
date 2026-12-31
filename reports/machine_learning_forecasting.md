# XGBoost forecasting: development evaluation

## Scope and leakage controls

Six separate models were selected: direct cumulative-oil prediction and an exponential-decline residual model for each 3-, 6-, and 12-month horizon. Only complete gold targets whose entire window lies in the train (through 2022) or validation (2023) split were loaded. The 2024–2025 final test outcomes were not used for fitting, selection, diagnostics, or reporting. All four prior baselines and both XGBoost approaches are scored on exactly the same API–origin–horizon keys. The evaluator rejects mismatched keys, actual values, splits, or missing model forecasts.

The direct model uses an explicit allowlist of point-in-time gold numeric features and current/past operator, field, and county values. The hybrid model adds the exponential baseline forecast, which itself uses only origin history, and predicts `actual future oil − exponential forecast`. Final direct and hybrid outputs are clipped at zero barrels. The API, FileNo, source identifiers, target completeness, split, future production, and target end date are never input features. Calendar month of origin is known at issue time. Category vocabularies are chosen from training rows only; unknown validation categories map to an `other` indicator. Missing numeric values stay missing for XGBoost rather than being filled from later data.

To avoid training-label leakage into the earliest validation forecast, training is restricted to targets whose assumed report availability (target month-end plus 45 days) precedes **2022-12-15**, the earliest validation issue date. This removes late-2022 train labels not yet observable at that date. All four baselines are compared on the same restricted training origins and all complete validation origins. No model is updated during validation.

The source gold data use a 45-day reporting-delay approximation and historical workbook snapshots that may contain later revisions. These limitations persist here. The same well may appear in both chronological splits at different forecast origins; this evaluates existing-well forecasting, not unseen-well generalization.

## Search and selected configurations

The fixed, reproducible search tested three shallow histogram-tree configurations per approach and horizon, with seed 42 and four CPU threads. All configurations use squared-error fitting, `mae` early stopping on validation with patience 25, and at most 300–450 trees. Depths are 3, 4, and 5; learning rates are 0.03 or 0.05; minimum child weights are 5 or 10; subsample and feature-sample fractions are 0.8–0.9. The selected configuration minimizes validation MAE **after** nonnegative clipping and, for the hybrid, adding the exponential baseline. Models were fitted only on train rows. Validation chose hyperparameters and stopping iteration; there was no refit on validation. Validation scores are used for both selection and reporting and can be optimistic. The final test period is reserved for later assessment. The full candidate configurations, train times, and validation scores are saved in `search_results.parquet`.

| horizon | approach | search_id | train_origins | validation_origins | trees_used | max_depth | learning_rate | training_seconds | validation_mae_bbl |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 3 | direct | 1 | 120,160 | 33,852 | 173 | 5 | 0.05 | 3.25 | 2,973.25 |
| 3 | hybrid | 1 | 120,160 | 33,852 | 245 | 5 | 0.05 | 3.71 | 3,038.08 |
| 6 | direct | 1 | 111,132 | 23,269 | 208 | 5 | 0.05 | 2.99 | 5,070.82 |
| 6 | hybrid | 1 | 111,132 | 23,269 | 189 | 5 | 0.05 | 2.98 | 5,216.33 |
| 12 | direct | 1 | 94,094 | 3,210 | 182 | 5 | 0.05 | 2.05 | 8,408.99 |
| 12 | hybrid | 1 | 94,094 | 3,210 | 246 | 5 | 0.05 | 2.53 | 8,362.82 |

## Identical-origin accuracy

MAE and RMSE are cumulative barrels. WAPE is `100 × Σ|forecast − actual| / Σ actual`; signed bias is `100 × Σ(forecast − actual) / Σ actual` (positive means overforecast). Every row below uses the same complete origins for a given split and horizon. No zero-actual origin is silently dropped.

| split | horizon | model | n | mae_bbl | rmse_bbl | wape_pct | signed_bias_pct |
| --- | --- | --- | --- | --- | --- | --- | --- |
| train | 3 | exponential | 120,160 | 9,029.10 | 16,969.00 | 59.80 | 9.50 |
| train | 3 | hyperbolic | 120,160 | 9,396.70 | 17,959.50 | 62.30 | 19.10 |
| train | 3 | persistence | 120,160 | 10,096.60 | 18,478.30 | 66.90 | 24.90 |
| train | 3 | trailing3 | 120,160 | 10,285.60 | 18,643.20 | 68.20 | 31.10 |
| train | 3 | xgboost_direct | 120,160 | 4,759.30 | 8,357.60 | 31.50 | -0.00 |
| train | 3 | xgboost_hybrid | 120,160 | 4,766.10 | 8,308.00 | 31.60 | -0.00 |
| train | 6 | exponential | 111,132 | 18,762.60 | 34,668.50 | 66.30 | 15.70 |
| train | 6 | hyperbolic | 111,132 | 19,695.80 | 37,131.10 | 69.60 | 27.10 |
| train | 6 | persistence | 111,132 | 22,015.30 | 38,751.10 | 77.80 | 37.00 |
| train | 6 | trailing3 | 111,132 | 22,276.10 | 39,038.80 | 78.80 | 43.70 |
| train | 6 | xgboost_direct | 111,132 | 7,769.30 | 13,361.30 | 27.50 | -0.00 |
| train | 6 | xgboost_hybrid | 111,132 | 8,183.70 | 14,065.90 | 28.90 | 0.00 |
| train | 12 | exponential | 94,094 | 41,412.80 | 74,845.70 | 80.60 | 27.60 |
| train | 12 | hyperbolic | 94,094 | 43,925.80 | 81,125.80 | 85.50 | 42.40 |
| train | 12 | persistence | 94,094 | 51,305.20 | 86,193.10 | 99.90 | 59.80 |
| train | 12 | trailing3 | 94,094 | 51,772.40 | 86,794.50 | 100.80 | 67.70 |
| train | 12 | xgboost_direct | 94,094 | 12,863.90 | 21,318.80 | 25.00 | -0.00 |
| train | 12 | xgboost_hybrid | 94,094 | 13,048.40 | 21,533.90 | 25.40 | -0.00 |
| validation | 3 | exponential | 33,852 | 5,316.50 | 13,282.00 | 55.10 | 5.70 |
| validation | 3 | hyperbolic | 33,852 | 5,527.00 | 14,193.90 | 57.30 | 14.10 |
| validation | 3 | persistence | 33,852 | 5,968.50 | 14,262.80 | 61.80 | 21.00 |
| validation | 3 | trailing3 | 33,852 | 6,093.70 | 14,568.90 | 63.10 | 26.40 |
| validation | 3 | xgboost_direct | 33,852 | 2,973.30 | 6,613.10 | 30.80 | 4.00 |
| validation | 3 | xgboost_hybrid | 33,852 | 3,038.10 | 6,800.50 | 31.50 | 4.50 |
| validation | 6 | exponential | 23,269 | 10,611.70 | 26,757.10 | 59.10 | 10.60 |
| validation | 6 | hyperbolic | 23,269 | 11,072.60 | 28,880.80 | 61.70 | 20.30 |
| validation | 6 | persistence | 23,269 | 12,646.20 | 29,761.10 | 70.50 | 31.40 |
| validation | 6 | trailing3 | 23,269 | 12,649.50 | 29,928.00 | 70.50 | 37.10 |
| validation | 6 | xgboost_direct | 23,269 | 5,070.80 | 11,059.00 | 28.30 | 3.80 |
| validation | 6 | xgboost_hybrid | 23,269 | 5,216.30 | 11,262.00 | 29.10 | 3.20 |
| validation | 12 | exponential | 3,210 | 21,869.30 | 55,886.60 | 67.70 | 18.10 |
| validation | 12 | hyperbolic | 3,210 | 22,217.10 | 58,411.40 | 68.70 | 28.70 |
| validation | 12 | persistence | 3,210 | 28,136.00 | 66,193.20 | 87.10 | 52.60 |
| validation | 12 | trailing3 | 3,210 | 27,566.40 | 62,174.40 | 85.30 | 56.40 |
| validation | 12 | xgboost_direct | 3,210 | 8,409.00 | 17,022.80 | 26.00 | 3.80 |
| validation | 12 | xgboost_hybrid | 3,210 | 8,362.80 | 17,149.30 | 25.90 | 2.30 |

## Relative reductions versus exponential decline

Positive percentages mean the XGBoost approach reduced error. MAE and RMSE reductions compare well-origin errors; portfolio WAPE reduction compares absolute aggregated monthly errors. Each comparison uses the same eligible origins.

| split | horizon | model | n | mae_reduction_pct | rmse_reduction_pct | portfolio_wape_reduction_pct |
| --- | --- | --- | --- | --- | --- | --- |
| train | 3 | xgboost_direct | 120,160 | 47.30 | 50.70 | 69.70 |
| train | 3 | xgboost_hybrid | 120,160 | 47.20 | 51.00 | 70.00 |
| train | 6 | xgboost_direct | 111,132 | 58.60 | 61.50 | 80.70 |
| train | 6 | xgboost_hybrid | 111,132 | 56.40 | 59.40 | 80.00 |
| train | 12 | xgboost_direct | 94,094 | 68.90 | 71.50 | 89.50 |
| train | 12 | xgboost_hybrid | 94,094 | 68.50 | 71.20 | 89.60 |
| validation | 3 | xgboost_direct | 33,852 | 44.10 | 50.20 | 28.90 |
| validation | 3 | xgboost_hybrid | 33,852 | 42.90 | 48.80 | 20.10 |
| validation | 6 | xgboost_direct | 23,269 | 52.20 | 58.70 | 64.50 |
| validation | 6 | xgboost_hybrid | 23,269 | 50.80 | 57.90 | 70.20 |
| validation | 12 | xgboost_direct | 3,210 | 61.50 | 69.50 | 79.20 |
| validation | 12 | xgboost_hybrid | 3,210 | 61.80 | 69.30 | 87.20 |

## Age, origin volume, and vintage

The table gives validation MAE by observed well age, origin monthly oil volume, and first-observed production year. The best model is selected within each slice; the full `metrics.parquet` includes MAE, RMSE, WAPE, signed bias, and sample size for all six models and all horizons. These slices are descriptive and can reflect differences in cohort mix or reporting completeness.

| horizon | segment_type | segment | n | lowest_mae_model | exponential_mae_bbl | direct_mae_bbl | hybrid_mae_bbl |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 3 | age | 00-05 | 2,341 | xgboost_direct | 32,727.70 | 14,097.70 | 14,498.80 |
| 3 | age | 06-11 | 2,096 | xgboost_direct | 16,815.60 | 6,042.20 | 6,422.10 |
| 3 | age | 12-23 | 3,561 | xgboost_direct | 5,494.10 | 3,653.50 | 3,780.20 |
| 3 | age | 24-35 | 2,636 | xgboost_direct | 2,766.30 | 2,183.90 | 2,189.70 |
| 3 | age | 36+ | 23,218 | xgboost_hybrid | 1,776.90 | 1,559.80 | 1,559.60 |
| 3 | first_observed_year | 2016 | 3,934 | xgboost_hybrid | 1,187.00 | 1,167.70 | 1,117.10 |
| 3 | first_observed_year | 2017 | 4,968 | xgboost_direct | 1,630.90 | 1,455.40 | 1,457.60 |
| 3 | first_observed_year | 2018 | 6,798 | xgboost_hybrid | 1,833.00 | 1,625.30 | 1,607.30 |
| 3 | first_observed_year | 2019 | 6,664 | xgboost_direct | 2,176.60 | 1,796.80 | 1,841.70 |
| 3 | first_observed_year | 2020 | 2,808 | xgboost_direct | 2,437.50 | 1,986.20 | 2,000.50 |
| 3 | first_observed_year | 2021 | 3,630 | xgboost_direct | 4,775.30 | 3,354.50 | 3,484.90 |
| 3 | first_observed_year | 2022 | 4,007 | xgboost_direct | 20,439.50 | 8,684.50 | 9,033.30 |
| 3 | first_observed_year | 2023 | 1,043 | xgboost_direct | 32,748.00 | 12,704.50 | 12,986.80 |
| 3 | origin_oil_bbl | 0-1000 | 7,448 | xgboost_hybrid | 2,347.60 | 1,700.00 | 1,628.70 |
| 3 | origin_oil_bbl | 1000-5000 | 17,803 | xgboost_direct | 2,241.30 | 1,699.70 | 1,753.00 |
| 3 | origin_oil_bbl | 5000+ | 6,425 | xgboost_direct | 15,573.80 | 6,404.50 | 6,624.80 |
| 3 | origin_oil_bbl | zero | 2,176 | xgboost_direct | 10,351.60 | 7,619.00 | 7,785.60 |
| 6 | age | 00-05 | 1,652 | xgboost_direct | 68,462.30 | 23,153.20 | 24,087.90 |
| 6 | age | 06-11 | 1,340 | xgboost_direct | 32,979.00 | 9,267.90 | 10,178.20 |
| 6 | age | 12-23 | 2,460 | xgboost_hybrid | 10,556.00 | 6,640.90 | 6,540.40 |
| 6 | age | 24-35 | 1,874 | xgboost_hybrid | 5,132.10 | 3,915.10 | 3,786.80 |
| 6 | age | 36+ | 15,943 | xgboost_direct | 3,390.00 | 2,738.00 | 2,807.60 |
| 6 | first_observed_year | 2016 | 2,752 | xgboost_direct | 2,234.10 | 2,049.50 | 2,069.20 |
| 6 | first_observed_year | 2017 | 3,471 | xgboost_direct | 3,150.30 | 2,638.60 | 2,711.10 |
| 6 | first_observed_year | 2018 | 4,750 | xgboost_direct | 3,568.40 | 2,867.90 | 2,951.40 |
| 6 | first_observed_year | 2019 | 4,663 | xgboost_direct | 4,126.50 | 3,101.10 | 3,169.70 |
| 6 | first_observed_year | 2020 | 1,960 | xgboost_hybrid | 4,709.40 | 3,655.90 | 3,648.80 |
| 6 | first_observed_year | 2021 | 2,541 | xgboost_hybrid | 10,111.90 | 6,578.50 | 6,436.30 |
| 6 | first_observed_year | 2022 | 2,774 | xgboost_direct | 47,155.10 | 15,384.10 | 16,357.00 |
| 6 | first_observed_year | 2023 | 358 | xgboost_direct | 77,977.20 | 23,894.60 | 24,005.10 |
| 6 | origin_oil_bbl | 0-1000 | 4,925 | xgboost_hybrid | 4,401.80 | 2,885.80 | 2,793.80 |
| 6 | origin_oil_bbl | 1000-5000 | 12,444 | xgboost_direct | 4,222.70 | 3,047.20 | 3,129.10 |
| 6 | origin_oil_bbl | 5000+ | 4,422 | xgboost_direct | 32,194.10 | 10,421.80 | 11,002.40 |
| 6 | origin_oil_bbl | zero | 1,478 | xgboost_direct | 20,524.80 | 13,379.70 | 13,550.50 |
| 12 | age | 00-05 | 244 | xgboost_hybrid | 142,616.90 | 34,003.50 | 33,507.30 |
| 12 | age | 06-11 | 172 | xgboost_direct | 60,554.70 | 16,298.70 | 17,056.60 |
| 12 | age | 12-23 | 321 | xgboost_direct | 22,752.20 | 10,059.90 | 10,093.90 |
| 12 | age | 24-35 | 362 | xgboost_hybrid | 9,982.20 | 6,792.10 | 6,526.00 |
| 12 | age | 36+ | 2,111 | xgboost_hybrid | 6,664.90 | 4,834.00 | 4,799.90 |
| 12 | first_observed_year | 2016 | 392 | xgboost_hybrid | 4,253.60 | 3,980.10 | 3,538.40 |
| 12 | first_observed_year | 2017 | 495 | xgboost_direct | 6,064.20 | 4,593.60 | 4,600.10 |
| 12 | first_observed_year | 2018 | 673 | xgboost_direct | 6,823.20 | 5,117.60 | 5,175.30 |
| 12 | first_observed_year | 2019 | 665 | xgboost_direct | 9,057.40 | 5,588.20 | 5,591.20 |
| 12 | first_observed_year | 2020 | 279 | xgboost_hybrid | 10,129.40 | 6,928.40 | 6,876.20 |
| 12 | first_observed_year | 2021 | 363 | xgboost_hybrid | 26,115.50 | 12,094.30 | 12,060.40 |
| 12 | first_observed_year | 2022 | 343 | xgboost_direct | 124,227.60 | 28,207.70 | 28,230.40 |
| 12 | origin_oil_bbl | 0-1000 | 565 | xgboost_hybrid | 10,933.60 | 5,720.10 | 5,206.50 |
| 12 | origin_oil_bbl | 1000-5000 | 1,850 | xgboost_hybrid | 8,072.70 | 5,561.90 | 5,533.60 |
| 12 | origin_oil_bbl | 5000+ | 649 | xgboost_direct | 65,541.50 | 16,005.10 | 16,420.60 |
| 12 | origin_oil_bbl | zero | 146 | xgboost_hybrid | 44,877.60 | 21,124.30 | 20,608.70 |

## Portfolio-level error

Within each first target month, the evaluator sums forecast and actual barrels across identical eligible origins, then computes portfolio error. Overlapping target windows make these a forecast-origin portfolio series, not a non-overlapping oil production series. The 12-month validation horizon has only one target-start month, so its portfolio WAPE equals absolute aggregate bias and is sensitive to that one window.

| split | horizon | model | months | portfolio_wape_pct | portfolio_bias_pct |
| --- | --- | --- | --- | --- | --- |
| train | 3 | exponential | 76 | 12.90 | 9.50 |
| train | 3 | hyperbolic | 76 | 20.50 | 19.10 |
| train | 3 | persistence | 76 | 26.60 | 24.90 |
| train | 3 | trailing3 | 76 | 31.80 | 31.10 |
| train | 3 | xgboost_direct | 76 | 3.90 | -0.00 |
| train | 3 | xgboost_hybrid | 76 | 3.90 | -0.00 |
| train | 6 | exponential | 73 | 18.50 | 15.70 |
| train | 6 | hyperbolic | 73 | 28.30 | 27.10 |
| train | 6 | persistence | 73 | 38.10 | 37.00 |
| train | 6 | trailing3 | 73 | 43.90 | 43.70 |
| train | 6 | xgboost_direct | 73 | 3.60 | -0.00 |
| train | 6 | xgboost_hybrid | 73 | 3.70 | 0.00 |
| train | 12 | exponential | 67 | 30.00 | 27.60 |
| train | 12 | hyperbolic | 67 | 43.10 | 42.40 |
| train | 12 | persistence | 67 | 60.00 | 59.80 |
| train | 12 | trailing3 | 67 | 67.70 | 67.70 |
| train | 12 | xgboost_direct | 67 | 3.10 | -0.00 |
| train | 12 | xgboost_hybrid | 67 | 3.10 | -0.00 |
| validation | 3 | exponential | 10 | 5.70 | 5.70 |
| validation | 3 | hyperbolic | 10 | 14.10 | 14.10 |
| validation | 3 | persistence | 10 | 21.00 | 21.00 |
| validation | 3 | trailing3 | 10 | 26.40 | 26.40 |
| validation | 3 | xgboost_direct | 10 | 4.00 | 4.00 |
| validation | 3 | xgboost_hybrid | 10 | 4.50 | 4.50 |
| validation | 6 | exponential | 7 | 10.60 | 10.60 |
| validation | 6 | hyperbolic | 7 | 20.30 | 20.30 |
| validation | 6 | persistence | 7 | 31.40 | 31.40 |
| validation | 6 | trailing3 | 7 | 37.10 | 37.10 |
| validation | 6 | xgboost_direct | 7 | 3.80 | 3.80 |
| validation | 6 | xgboost_hybrid | 7 | 3.20 | 3.20 |
| validation | 12 | exponential | 1 | 18.10 | 18.10 |
| validation | 12 | hyperbolic | 1 | 28.70 | 28.70 |
| validation | 12 | persistence | 1 | 52.60 | 52.60 |
| validation | 12 | trailing3 | 1 | 56.40 | 56.40 |
| validation | 12 | xgboost_direct | 1 | 3.80 | 3.80 |
| validation | 12 | xgboost_hybrid | 1 | 2.30 | 2.30 |

## Feature importance

The table lists the five largest XGBoost split-gain features per selected model. Gain describes how the fitted trees split this training sample. Correlated variables can divide gain, and gain is not a causal effect or a stable ranking under a different sample.

| horizon | approach | feature | gain |
| --- | --- | --- | --- |
| 3 | direct | lag6_oil_bbl | 1,341,735,043,072.00 |
| 3 | direct | lag3_oil_bbl | 465,359,470,592.00 |
| 3 | direct | trailing3_max_oil_bbl | 144,075,292,672.00 |
| 3 | direct | oil_bbl | 132,674,846,720.00 |
| 3 | direct | lag2_oil_bbl | 110,763,712,512.00 |
| 3 | hybrid | exponential_forecast_bbl | 170,745,364,480.00 |
| 3 | hybrid | trailing6_avg_oil_bbl | 140,115,836,928.00 |
| 3 | hybrid | historical_cumulative_oil_bbl | 127,715,155,968.00 |
| 3 | hybrid | trailing3_avg_oil_bbl | 63,482,880,000.00 |
| 3 | hybrid | lag1_producing_days | 38,320,259,072.00 |
| 6 | direct | lag6_oil_bbl | 3,131,238,252,544.00 |
| 6 | direct | lag3_oil_bbl | 1,246,337,302,528.00 |
| 6 | direct | lag2_oil_bbl | 556,174,671,872.00 |
| 6 | direct | observed_age_months | 477,011,607,552.00 |
| 6 | direct | trailing3_max_oil_bbl | 442,441,433,088.00 |
| 6 | hybrid | exponential_forecast_bbl | 852,637,057,024.00 |
| 6 | hybrid | historical_cumulative_oil_bbl | 521,159,213,056.00 |
| 6 | hybrid | trailing3_avg_oil_bbl | 452,516,249,600.00 |
| 6 | hybrid | trailing6_avg_oil_bbl | 443,779,678,208.00 |
| 6 | hybrid | lag1_producing_days | 219,486,568,448.00 |
| 12 | direct | lag6_oil_bbl | 6,740,342,996,992.00 |
| 12 | direct | lag3_oil_bbl | 2,876,124,954,624.00 |
| 12 | direct | trailing3_max_oil_bbl | 1,127,765,770,240.00 |
| 12 | direct | lag2_oil_bbl | 1,041,358,716,928.00 |
| 12 | direct | lag3_producing_days | 749,479,329,792.00 |
| 12 | hybrid | exponential_forecast_bbl | 3,640,985,387,008.00 |
| 12 | hybrid | trailing3_avg_oil_bbl | 2,511,105,425,408.00 |
| 12 | hybrid | historical_cumulative_oil_bbl | 885,586,591,744.00 |
| 12 | hybrid | trailing6_valid_oil_bbl_months | 861,922,459,648.00 |
| 12 | hybrid | lag6_oil_bbl | 704,145,981,440.00 |

## Residual diagnostics and interpretation

Residual means `forecast − actual`, so positive values indicate overforecast. The table is for validation; plots show a deterministic origin sample. A relationship between forecast size and residual suggests scale-dependent error. The report does not treat feature gain as causal importance.

| split | horizon | model | n | mean_residual_bbl | p10_residual_bbl | median_residual_bbl | p90_residual_bbl | forecast_residual_corr |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| validation | 3 | xgboost_direct | 33,852 | 387.70 | -2,865.30 | 240.80 | 4,225.20 | 0.01 |
| validation | 3 | xgboost_hybrid | 33,852 | 435.80 | -2,948.80 | 206.50 | 4,334.00 | 0.06 |
| validation | 6 | xgboost_direct | 23,269 | 676.90 | -4,976.30 | 551.70 | 7,297.80 | -0.02 |
| validation | 6 | xgboost_hybrid | 23,269 | 568.40 | -5,355.10 | 464.70 | 7,304.20 | 0.02 |
| validation | 12 | xgboost_direct | 3,210 | 1,220.20 | -8,129.90 | 1,552.80 | 12,108.20 | -0.07 |
| validation | 12 | xgboost_hybrid | 3,210 | 747.40 | -9,094.20 | 1,087.50 | 11,697.30 | -0.04 |

## Interactive figures

- [validation_forecast_scatter_3m.html (local-only)](figures/machine_learning/validation_forecast_scatter_3m.html)
- [validation_forecast_scatter_12m.html (local-only)](figures/machine_learning/validation_forecast_scatter_12m.html)
- [validation_residual_diagnostics_3m.html (local-only)](figures/machine_learning/validation_residual_diagnostics_3m.html)
- [representative_well_3m.html (local-only)](figures/machine_learning/representative_well_3m.html)
- [importance_3m.html (local-only)](figures/machine_learning/importance_3m.html)
- [importance_6m.html (local-only)](figures/machine_learning/importance_6m.html)
- [importance_12m.html (local-only)](figures/machine_learning/importance_12m.html)

The representative well plot selects a well by a stable identifier hash among wells with at least six complete 3-month validation origins. Selection does not use forecast error. Scatter and diagnostic plots use deterministic origin samples and show their sample sizes. Feature-importance plots show XGBoost split gain for the selected models; correlated features can share or displace gain.

## Reproduction and artifacts

Run `.venv/bin/python -m bakken_production.xgboost_forecasting` then `.venv/bin/python -m bakken_production.xgboost_evaluation`. Selected model JSON files are under `models/xgboost/`. `data/processed/ml_xgboost/` contains train/validation predictions, all search results, feature gain tables, metrics, portfolio summaries, relative error reductions, residual diagnostics, and a manifest recording input hashes, versions, seeds, selected configurations, training times, category vocabularies, and feature order. Existing raw, silver, gold, and baseline outputs are read-only inputs. No final test score is reported.
