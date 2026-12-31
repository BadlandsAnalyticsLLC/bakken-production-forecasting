# Final technical and editorial review

## Preservation and reproducibility

- The original PDF and source files are preserved in `original/`. Original PDF SHA-256: `bb121358e7176bbe356ad5f15c89da32296fcbae6159808b08178fdbfdbe061f`.
- At the time of the original technical review, this repository had no Git `HEAD` commit. The paper therefore displays the evaluation-lock SHA-256 prefix `fafc35c271c1`; the full historical lock hash is `fafc35c271c1ca2b28ccda4605403fc044e11b1a0523f6bbd8f4f8f166e14776`. The repository has since received an initial commit; the published paper and its lock identifier are unchanged.
- `bakken_production.final_forecasting.verify_lock()` passed after the edits, verifying the locked input and model hashes. The primary evaluation artifacts, trained models, and raw/silver/gold datasets were not written to.

## Technical findings

The complete validation labels used in model selection end in December 2023. Under the project's assumed target-month-end plus 45-day availability rule, the latest would be available on **14 February 2024**. The earliest complete test issue date is **15 December 2023** at every horizon, so the full validation set could not have been available before those early test forecasts. This creates model-selection timing lookahead for those early origins, even though the locked models were never fitted or selected on test outcomes.

A **separate, post-hoc sensitivity** keeps only test issue dates after 14 February 2024, with the first retained issue date on 16 March 2024. It reuses saved predictions for all four baselines and both XGBoost approaches per horizon, preserves the validation-selected direct/direct/hybrid choices, and applies identical origin filters. It does not retrain, tune, or alter the primary results.

| Horizon | Retained / full test origins | Selected MAE (bbl/origin) | Reduction vs exponential | Selected portfolio WAPE |
| --- | ---: | ---: | ---: | ---: |
| 3 months, direct | 76,133 / 87,288 | 2,308.6 | 33.0% | 7.1% |
| 6 months, direct | 63,425 / 74,536 | 4,221.4 | 42.1% | 9.0% |
| 12 months, hybrid | 38,634 / 49,675 | 7,596.2 | 53.5% | 8.2% |

Full audit, methods, counts, and all-method sensitivity metrics: [validation_timing_sensitivity.md](validation_timing_sensitivity.md), [validation_timing_audit.csv](validation_timing_audit.csv), and [validation_timing_sensitivity.csv](validation_timing_sensitivity.csv). This restriction resolves model-selection timing for the retained issue dates under the assumption; it does not resolve historical revisions or actual report release dates.

## Editorial and visual changes

- Corrected Figure 2's caption and surrounding text: it displays exponential decline, direct XGBoost, and hybrid XGBoost at each horizon. It does not display persistence, trailing-three mean, or hyperbolic decline. Selected bars are outlined.
- Corrected Figure 4's caption: the lines show actual and forecast **portfolio cumulative production volumes**, in million barrels by first target month. They do not directly plot an error statistic or non-overlapping monthly production.
- Named the selected direct approach at 3 and 6 months and hybrid approach at 12 months in every multi-horizon figure; Figure 6 is explicitly the selected 3-month direct model.
- Replotted five held-out charts as vector PDFs with larger text and consistent line labels. The source project figures remain unchanged.
- Added a 12-month business callout that separates **7,599 bbl well-origin MAE** from **7.9% portfolio WAPE**, with the exponential comparators and aggregation caveat.
- Updated the cover wordmark, title hierarchy, website (`https://badlandsanalytics.com`), and lock identifier. The website was supplied by the project owner; public search did not independently establish a site page.
- Added the timing sensitivity to Results and the model-selection timing limitation to Limitations. The frozen full-test direct/direct/hybrid selection and values remain primary.

## Verification

- Numerical claims, origin and well sample sizes, portfolio values, and intervals were checked against saved Parquet artifacts. The timing sensitivity script asserts equal model coverage and exact agreement of retained origin keys with complete gold test labels.
- The target and decline equations, fit-history requirements, bounds, calendar-day conversion, and zero fallback description were checked against `gold.py` and `baselines.py`.
- DMR [monthly report index](https://www.dmr.nd.gov/oilgas/mprindex.asp), [Form 5](https://www.dmr.nd.gov/oilgas/rules/forms/form5.PDF), and [Form 5B](https://www.dmr.nd.gov/oilgas/rules/forms/form5B.PDF) support the release-delay discussion, revisions caveat, and barrels/Mcf units. Arps (1945), DOI `10.2118/945228-G`, and Chen and Guestrin (2016), DOI `10.1145/2939672.2939785`, match the bibliographic records used in the paper.
- The revised PDF compiled without layout warnings and every page was visually inspected. Ruff and the project test suite were run after the edits.
