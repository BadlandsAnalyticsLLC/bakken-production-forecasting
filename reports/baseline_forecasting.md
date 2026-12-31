# Baseline forecasting: development results

## Evaluation status

The methodology below was set before reviewing final test outcomes. This run creates forecasts and evaluates **training and validation only**. The code filters gold labels to `train` and `validation`, and the output guard rejects a test prediction row. The 2024–2025 test outcomes are not used or scored. No XGBoost model is implemented.

All four models forecast each candidate origin/horizon. Metrics use the identical complete-target origin set within each split and horizon. Incomplete labels remain in prediction files for coverage accounting but are excluded from error metrics. The gold 45-day availability assumption and historical revision limitation still apply. The same well can appear in train and validation at later origins; this is an existing-well temporal forecast, not an unseen-well evaluation.

## Models and fixed configuration

- **Persistence:** current observed oil barrels divided by the origin calendar month's days, held as a daily rate for each future target month. A reported zero forecasts zero. A valid origin is required.
- **Trailing three-month mean:** arithmetic mean of daily rates from the origin and exact two prior calendar months, requiring all three valid months. If any is absent or invalid, use persistence. Reported zeros participate as zero.
- **Exponential:** `q(t) = q0 exp(-D t)`, with `t` in calendar-month offsets from the first fitted month. Fit the latest 12 calendar months through origin using positive valid oil rates only; at least four positive months are required.
- **Arps hyperbolic:** `q(t) = q0 / (1 + b D t)^(1/b)` on the same window, requiring at least six positive months. The fit uses SciPy bounded nonlinear least squares on daily rates divided by their median (minimum scale one), with at most 80 exponential or 100 hyperbolic function evaluations.

Bounds for both decline models are `q0` from 0.001 to 100,000 bbl/calendar day and nominal monthly decline `D` from 0 to 0.5. Hyperbolic `b` is bounded from 0.05 to 2.0. Fits with positive rates above the `q0` ceiling or nonfinite rates are flagged. A zero-oil origin skips decline fitting. Insufficient history, zero origin, or failed numerical optimization falls back to the complete three-month mean if available, otherwise persistence. No future observation is used to choose a fallback. Zero months are excluded from the positive-rate fit rather than treated as a tiny positive number. This can overforecast sustained shut-ins; fallback and segment tables expose the effect.

Each fitted daily rate at a future month is multiplied by that month's **actual calendar day count**. The monthly barrels are summed over the exact gold target window; the 45-day reporting gap is not filled with a forecast target. This midpoint-rate approximation does not integrate a continuously declining rate within each month.

## Model coverage and fitting

| split | horizon | model | candidates | evaluated | fallbacks | fallback_pct | fit_failures | fit_failure_pct |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| train | 3 | exponential | 129,785 | 129,275 | 18,690 | 14.40 | 1 | 0.00 |
| train | 3 | hyperbolic | 129,785 | 129,275 | 29,430 | 22.70 | 3,943 | 3.04 |
| train | 3 | persistence | 129,785 | 129,275 | 0 | 0.00 | 0 | 0.00 |
| train | 3 | trailing3 | 129,785 | 129,275 | 6,596 | 5.10 | 0 | 0.00 |
| train | 6 | exponential | 120,656 | 119,997 | 18,033 | 14.90 | 1 | 0.00 |
| train | 6 | hyperbolic | 120,656 | 119,997 | 28,368 | 23.50 | 3,746 | 3.10 |
| train | 6 | persistence | 120,656 | 119,997 | 0 | 0.00 | 0 | 0.00 |
| train | 6 | trailing3 | 120,656 | 119,997 | 6,437 | 5.30 | 0 | 0.00 |
| train | 12 | exponential | 103,183 | 102,294 | 16,588 | 16.10 | 1 | 0.00 |
| train | 12 | hyperbolic | 103,183 | 102,294 | 26,016 | 25.20 | 3,315 | 3.21 |
| train | 12 | persistence | 103,183 | 102,294 | 0 | 0.00 | 0 | 0.00 |
| train | 12 | trailing3 | 103,183 | 102,294 | 5,985 | 5.80 | 0 | 0.00 |
| validation | 3 | exponential | 33,902 | 33,852 | 3,392 | 10.00 | 0 | 0.00 |
| validation | 3 | hyperbolic | 33,902 | 33,852 | 5,015 | 14.80 | 757 | 2.23 |
| validation | 3 | persistence | 33,902 | 33,852 | 0 | 0.00 | 0 | 0.00 |
| validation | 3 | trailing3 | 33,902 | 33,852 | 810 | 2.40 | 0 | 0.00 |
| validation | 6 | exponential | 23,329 | 23,269 | 2,308 | 9.90 | 0 | 0.00 |
| validation | 6 | hyperbolic | 23,329 | 23,269 | 3,429 | 14.70 | 527 | 2.26 |
| validation | 6 | persistence | 23,329 | 23,269 | 0 | 0.00 | 0 | 0.00 |
| validation | 6 | trailing3 | 23,329 | 23,269 | 549 | 2.40 | 0 | 0.00 |
| validation | 12 | exponential | 3,230 | 3,210 | 303 | 9.40 | 0 | 0.00 |
| validation | 12 | hyperbolic | 3,230 | 3,210 | 430 | 13.30 | 72 | 2.23 |
| validation | 12 | persistence | 3,230 | 3,210 | 0 | 0.00 | 0 | 0.00 |
| validation | 12 | trailing3 | 3,230 | 3,210 | 85 | 2.60 | 0 | 0.00 |

`candidates` includes incomplete target windows; `evaluated` requires all target months. `fallbacks` includes insufficient positive history and zero-oil origins. Detailed reason counts are in `coverage.parquet`; per-origin fit status, sample count, and parameters are in `fitted_parameters.parquet`.

## Well-origin accuracy

MAE and RMSE are in cumulative oil barrels. WAPE is `100 × Σ|forecast − actual| / Σ actual`. Signed bias is `100 × Σ(forecast − actual) / Σ actual`; positive means overforecast. A zero aggregate actual makes either percentage undefined. No metric removes zero-actual wells.

| split | horizon | model | n | mae_bbl | rmse_bbl | wape_pct | signed_bias_pct |
| --- | --- | --- | --- | --- | --- | --- | --- |
| train | 3 | exponential | 129,275 | 8,726.70 | 16,611.40 | 59.40 | 9.40 |
| train | 3 | hyperbolic | 129,275 | 9,082.00 | 17,590.40 | 61.80 | 18.90 |
| train | 3 | persistence | 129,275 | 9,789.20 | 18,115.70 | 66.60 | 25.20 |
| train | 3 | trailing3 | 129,275 | 9,953.00 | 18,265.30 | 67.70 | 31.10 |
| train | 6 | exponential | 119,997 | 18,137.10 | 33,951.90 | 65.70 | 15.40 |
| train | 6 | hyperbolic | 119,997 | 19,035.50 | 36,390.80 | 68.90 | 26.80 |
| train | 6 | persistence | 119,997 | 21,244.20 | 37,919.10 | 76.90 | 36.60 |
| train | 6 | trailing3 | 119,997 | 21,527.30 | 38,254.50 | 78.00 | 43.40 |
| train | 12 | exponential | 102,294 | 39,740.80 | 72,991.50 | 79.50 | 26.80 |
| train | 12 | hyperbolic | 102,294 | 42,116.70 | 79,174.90 | 84.20 | 41.50 |
| train | 12 | persistence | 102,294 | 49,295.40 | 84,052.40 | 98.60 | 59.30 |
| train | 12 | trailing3 | 102,294 | 49,770.40 | 84,712.10 | 99.50 | 67.10 |
| validation | 3 | exponential | 33,852 | 5,316.50 | 13,282.00 | 55.10 | 5.70 |
| validation | 3 | hyperbolic | 33,852 | 5,527.00 | 14,193.90 | 57.30 | 14.10 |
| validation | 3 | persistence | 33,852 | 5,968.50 | 14,262.80 | 61.80 | 21.00 |
| validation | 3 | trailing3 | 33,852 | 6,093.70 | 14,568.90 | 63.10 | 26.40 |
| validation | 6 | exponential | 23,269 | 10,611.70 | 26,757.10 | 59.10 | 10.60 |
| validation | 6 | hyperbolic | 23,269 | 11,072.60 | 28,880.80 | 61.70 | 20.30 |
| validation | 6 | persistence | 23,269 | 12,646.20 | 29,761.10 | 70.50 | 31.40 |
| validation | 6 | trailing3 | 23,269 | 12,649.50 | 29,928.00 | 70.50 | 37.10 |
| validation | 12 | exponential | 3,210 | 21,869.30 | 55,886.60 | 67.70 | 18.10 |
| validation | 12 | hyperbolic | 3,210 | 22,217.10 | 58,411.40 | 68.70 | 28.70 |
| validation | 12 | persistence | 3,210 | 28,136.00 | 66,193.20 | 87.10 | 52.60 |
| validation | 12 | trailing3 | 3,210 | 27,566.40 | 62,174.40 | 85.30 | 56.40 |

The complete `metrics.parquet` includes the same metrics by **observed age** (0–5, 6–11, 12–23, 24–35, 36+ months), **origin monthly oil volume** (zero, 0–1,000, 1,000–5,000, >5,000 bbl), and **first-observed production year**. These are descriptive slices, not causal comparisons; each slice includes its sample size. The table below summarizes validation MAE for each slice and horizon; the lowest-MAE model is identified within that slice only.

| horizon | segment_type | segment | n | lowest_mae_model | lowest_mae_bbl | persistence_mae_bbl | exponential_mae_bbl |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 3 | age | 00-05 | 2,341 | exponential | 32,727.70 | 36,680.40 | 32,727.70 |
| 3 | age | 06-11 | 2,096 | exponential | 16,815.60 | 16,841.10 | 16,815.60 |
| 3 | age | 12-23 | 3,561 | hyperbolic | 4,879.10 | 6,668.10 | 5,494.10 |
| 3 | age | 24-35 | 2,636 | hyperbolic | 2,583.20 | 3,317.50 | 2,766.30 |
| 3 | age | 36+ | 23,218 | hyperbolic | 1,742.70 | 2,084.10 | 1,776.90 |
| 3 | first_observed_year | 2016 | 3,934 | hyperbolic | 1,172.20 | 1,429.30 | 1,187.00 |
| 3 | first_observed_year | 2017 | 4,968 | hyperbolic | 1,605.40 | 1,880.40 | 1,630.90 |
| 3 | first_observed_year | 2018 | 6,798 | hyperbolic | 1,809.60 | 2,108.70 | 1,833.00 |
| 3 | first_observed_year | 2019 | 6,664 | hyperbolic | 2,117.40 | 2,579.60 | 2,176.60 |
| 3 | first_observed_year | 2020 | 2,808 | hyperbolic | 2,319.80 | 2,866.40 | 2,437.50 |
| 3 | first_observed_year | 2021 | 3,630 | hyperbolic | 4,298.30 | 5,807.00 | 4,775.30 |
| 3 | first_observed_year | 2022 | 4,007 | exponential | 20,439.50 | 22,197.50 | 20,439.50 |
| 3 | first_observed_year | 2023 | 1,043 | exponential | 32,748.00 | 35,936.10 | 32,748.00 |
| 3 | origin_oil_bbl | 0-1000 | 7,448 | hyperbolic | 2,309.40 | 2,742.70 | 2,347.60 |
| 3 | origin_oil_bbl | 1000-5000 | 17,803 | hyperbolic | 2,129.70 | 2,449.50 | 2,241.30 |
| 3 | origin_oil_bbl | 5000+ | 6,425 | exponential | 15,573.80 | 17,666.00 | 15,573.80 |
| 3 | origin_oil_bbl | zero | 2,176 | trailing3 | 10,351.60 | 11,261.70 | 10,351.60 |
| 6 | age | 00-05 | 1,652 | exponential | 68,462.30 | 79,585.80 | 68,462.30 |
| 6 | age | 06-11 | 1,340 | exponential | 32,979.00 | 35,522.60 | 32,979.00 |
| 6 | age | 12-23 | 2,460 | hyperbolic | 9,414.10 | 14,413.80 | 10,556.00 |
| 6 | age | 24-35 | 1,874 | hyperbolic | 4,838.80 | 6,697.70 | 5,132.10 |
| 6 | age | 36+ | 15,943 | hyperbolic | 3,298.10 | 4,213.70 | 3,390.00 |
| 6 | first_observed_year | 2016 | 2,752 | hyperbolic | 2,188.10 | 2,822.10 | 2,234.10 |
| 6 | first_observed_year | 2017 | 3,471 | hyperbolic | 3,081.80 | 3,794.20 | 3,150.30 |
| 6 | first_observed_year | 2018 | 4,750 | hyperbolic | 3,499.70 | 4,385.80 | 3,568.40 |
| 6 | first_observed_year | 2019 | 4,663 | hyperbolic | 3,986.50 | 5,216.30 | 4,126.50 |
| 6 | first_observed_year | 2020 | 1,960 | hyperbolic | 4,462.00 | 6,002.70 | 4,709.40 |
| 6 | first_observed_year | 2021 | 2,541 | hyperbolic | 9,053.30 | 13,660.20 | 10,111.90 |
| 6 | first_observed_year | 2022 | 2,774 | exponential | 47,155.10 | 55,151.70 | 47,155.10 |
| 6 | first_observed_year | 2023 | 358 | exponential | 77,977.20 | 80,183.00 | 77,977.20 |
| 6 | origin_oil_bbl | 0-1000 | 4,925 | trailing3 | 4,309.30 | 5,179.80 | 4,401.80 |
| 6 | origin_oil_bbl | 1000-5000 | 12,444 | hyperbolic | 3,968.90 | 4,825.80 | 4,222.70 |
| 6 | origin_oil_bbl | 5000+ | 4,422 | exponential | 32,194.10 | 39,476.90 | 32,194.10 |
| 6 | origin_oil_bbl | zero | 1,478 | hyperbolic | 20,524.80 | 23,095.00 | 20,524.80 |
| 12 | age | 00-05 | 244 | exponential | 142,616.90 | 177,266.90 | 142,616.90 |
| 12 | age | 06-11 | 172 | hyperbolic | 60,320.50 | 74,101.30 | 60,554.70 |
| 12 | age | 12-23 | 321 | hyperbolic | 19,604.00 | 34,977.40 | 22,752.20 |
| 12 | age | 24-35 | 362 | hyperbolic | 9,891.00 | 14,046.70 | 9,982.20 |
| 12 | age | 36+ | 2,111 | hyperbolic | 6,413.90 | 8,529.20 | 6,664.90 |
| 12 | first_observed_year | 2016 | 392 | hyperbolic | 4,224.70 | 5,561.30 | 4,253.60 |
| 12 | first_observed_year | 2017 | 495 | hyperbolic | 5,837.10 | 7,969.20 | 6,064.20 |
| 12 | first_observed_year | 2018 | 673 | hyperbolic | 6,772.20 | 9,203.80 | 6,823.20 |
| 12 | first_observed_year | 2019 | 665 | hyperbolic | 8,520.00 | 11,157.50 | 9,057.40 |
| 12 | first_observed_year | 2020 | 279 | hyperbolic | 9,748.00 | 13,320.10 | 10,129.40 |
| 12 | first_observed_year | 2021 | 363 | hyperbolic | 23,602.50 | 40,786.00 | 26,115.50 |
| 12 | first_observed_year | 2022 | 343 | exponential | 124,227.60 | 151,766.90 | 124,227.60 |
| 12 | origin_oil_bbl | 0-1000 | 565 | trailing3 | 10,386.00 | 11,866.90 | 10,933.60 |
| 12 | origin_oil_bbl | 1000-5000 | 1,850 | hyperbolic | 7,417.40 | 9,592.00 | 8,072.70 |
| 12 | origin_oil_bbl | 5000+ | 649 | exponential | 65,541.50 | 89,942.00 | 65,541.50 |
| 12 | origin_oil_bbl | zero | 146 | trailing3 | 44,877.60 | 51,328.70 | 44,877.60 |

On overall validation MAE, exponential is lowest at 3 months (5,316.5 bbl), exponential is lowest at 6 months (10,611.7 bbl), exponential is lowest at 12 months (21,869.3 bbl). In the 3-month age-36+ slice (23,218 origins), hyperbolic has the lowest MAE. Differences across age and vintage reflect cohort mix and volume; these slices do not establish model superiority for every well.

## Portfolio accuracy

For each first target month, forecasts and actual volumes are summed over the same eligible origins. Portfolio WAPE sums the absolute monthly portfolio errors before dividing by total actual oil; it is not the sum of individual absolute errors. Target windows overlap, so the monthly portfolio series must not be interpreted as non-overlapping produced barrels.

| split | horizon | model | months | portfolio_wape_pct | portfolio_bias_pct |
| --- | --- | --- | --- | --- | --- |
| train | 3 | exponential | 79 | 12.60 | 9.40 |
| train | 3 | hyperbolic | 79 | 20.30 | 18.90 |
| train | 3 | persistence | 79 | 26.80 | 25.20 |
| train | 3 | trailing3 | 79 | 31.70 | 31.10 |
| train | 6 | exponential | 76 | 18.10 | 15.40 |
| train | 6 | hyperbolic | 76 | 27.90 | 26.80 |
| train | 6 | persistence | 76 | 37.60 | 36.60 |
| train | 6 | trailing3 | 76 | 43.60 | 43.40 |
| train | 12 | exponential | 70 | 29.00 | 26.80 |
| train | 12 | hyperbolic | 70 | 42.30 | 41.50 |
| train | 12 | persistence | 70 | 59.50 | 59.30 |
| train | 12 | trailing3 | 70 | 67.10 | 67.10 |
| validation | 3 | exponential | 10 | 5.70 | 5.70 |
| validation | 3 | hyperbolic | 10 | 14.10 | 14.10 |
| validation | 3 | persistence | 10 | 21.00 | 21.00 |
| validation | 3 | trailing3 | 10 | 26.40 | 26.40 |
| validation | 6 | exponential | 7 | 10.60 | 10.60 |
| validation | 6 | hyperbolic | 7 | 20.30 | 20.30 |
| validation | 6 | persistence | 7 | 31.40 | 31.40 |
| validation | 6 | trailing3 | 7 | 37.10 | 37.10 |
| validation | 12 | exponential | 1 | 18.10 | 18.10 |
| validation | 12 | hyperbolic | 1 | 28.70 | 28.70 |
| validation | 12 | persistence | 1 | 52.60 | 52.60 |
| validation | 12 | trailing3 | 1 | 56.40 | 56.40 |

## Forecast-versus-actual figures

- [validation_scatter_3m.html (local-only)](figures/baselines/validation_scatter_3m.html)
- [validation_scatter_12m.html (local-only)](figures/baselines/validation_scatter_12m.html)
- [validation_portfolio_3m.html (local-only)](figures/baselines/validation_portfolio_3m.html)

Scatter figures use a deterministic origin sample and show its per-model sample size. The portfolio figure uses every complete validation origin for the 3-month horizon. The validation 12-month set has a narrow origin window, so its result should not be generalized to all operating conditions in 2023.

## Artifacts and limitations

Run `.venv/bin/python -m bakken_production.baselines`, followed by `.venv/bin/python -m bakken_production.baseline_evaluation`. Output Parquet and a hash manifest are under `data/processed/baselines/`: `predictions`, `fitted_parameters`, `coverage`, `metrics`, `portfolio_monthly`, and `portfolio_summary`. Predictions retain actuals only for train/validation candidates, plus the method used and fallback status. Raw, silver, and gold files are read-only inputs.

Completeness-based evaluation selects continuously reported wells and can underrepresent interruptions or pool changes. First observed production is not verified first-ever production. Historical workbook revisions mean this is a temporal indexing backtest, not a fully vintage-correct prospective simulation. Decline fits use reported calendar-day average oil rates; they do not model producing-day exposure, operational changes, or individual shut-in/restart physics.
