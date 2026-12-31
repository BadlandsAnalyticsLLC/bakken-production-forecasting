# Bakken oil production forecasting

[![CI](https://github.com/BadlandsAnalyticsLLC/bakken-production-forecasting/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/BadlandsAnalyticsLLC/bakken-production-forecasting/actions/workflows/ci.yml)
[![MIT license](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](pyproject.toml)

Badlands Analytics studied whether gradient-boosted models improve forecasts of **existing Bakken oil wells** over persistence, a three-month average, and conventional decline curves. The task is cumulative future oil production over 3, 6, or 12 months from an observed well-month origin. Better forecast accuracy can inform planning and portfolio estimates, but this is a retrospective experiment, not a validated live forecasting service.

[Badlands Analytics](https://badlandsanalytics.com) · [Published case study](https://badlandsanalytics.com/bakken-forecasting) · [Technical white paper](https://badlandsanalytics.com/assets/badlands_analytics_bakken_forecasting.pdf)

## Key findings

| Held-out horizon | Selected model | Complete origins | Well-level MAE (bbl) | MAE reduction vs exponential |
| --- | --- | ---: | ---: | ---: |
| 3 months | Direct XGBoost | 87,288 | 2,334 | 35.1% |
| 6 months | Direct XGBoost | 74,536 | 4,227 | 44.3% |
| 12 months | Hybrid XGBoost | 49,675 | 7,599 | 55.4% |

These are the **locked full-test results** on identical complete origins within each horizon. Under the assumed reporting delay, some earliest test issue dates preceded the availability of all validation labels. A **separate, post-hoc timing-restricted sensitivity** retains only issue dates after 14 February 2024, without refitting or reselecting models. On its **38,634 retained 12-month origins**, the same hybrid model achieved **7,596.2 bbl well-level MAE and a 53.5% MAE reduction** against exponential decline; its portfolio WAPE was **8.2%**. This sensitivity does not replace the locked 55.4% result. See the [timing audit](reports/whitepaper/validation_timing_sensitivity.md) and [full-test evaluation](reports/final_forecasting_evaluation.md) for sample sizes, other metrics, paired intervals, segments, and portfolio aggregation.

![Held-out well-level MAE and WAPE for exponential decline, direct XGBoost, and hybrid XGBoost at three horizons. The selected approaches are direct at 3 and 6 months and hybrid at 12 months.](reports/whitepaper/figures/overall_accuracy_review.png)

*Held-out 2024–2025 accuracy by horizon. MAE is barrels per well-origin; WAPE is a percentage of actual cumulative barrels. The three displayed approaches are exponential decline, direct XGBoost, and hybrid XGBoost. Source: [frozen evaluation report](reports/final_forecasting_evaluation.md).*

## Data and research design

The source is the [North Dakota Department of Mineral Resources (DMR) monthly production reports](https://www.dmr.nd.gov/oilgas/mprindex.asp), retrieved as Excel workbooks from the reported `https://www.dmr.nd.gov/oilgas/mpr/YYYY_MM.xlsx` pattern. The local archive has **128 validated monthly workbooks, May 2015–December 2025**. January–April 2015 were unavailable at that pattern in the recorded download attempt; the [historical audit](reports/historical_data_audit.md) records coverage and exceptions. Workbooks, retrieval sidecars, and derived row-level data are **not distributed in this repository**. Obtain them from DMR, subject to its terms, and keep the original bytes and provenance records locally.

The analysis uses Oil-sheet records whose pool is exactly `BAKKEN`; it retains pool-level rows upstream, collapses only exact repeated keys in the analytical population, and quarantines conflicting repeated keys. Eligibility yields **4,322 wells and 286,206 valid observed origins**. “Production age” means age since first *observed* production in this archive, not verified age since first-ever production. Missing months differ from reported numeric zero months; complete, valid target windows are required for evaluation. See the [behavior analysis](reports/production_behavior_analysis.md) and [forecasting methodology](reports/forecasting_methodology.md).

```text
DMR Excel + provenance  ->  raw (immutable)
                         ->  silver (monthly normalized Parquet)
                         ->  gold (point-in-time features + separate labels)
                         ->  four baselines + six XGBoost models
                         ->  locked test evaluation + separate timing sensitivity
```

The gold layer assumes issue dates **45 days after origin month-end**. Training uses 2015–2022, validation 2023, and held-out testing 2024–2025; target windows cannot cross split boundaries. The validation-selected primary models are **direct XGBoost for 3 and 6 months** and **hybrid exponential-residual XGBoost for 12 months**. The lock at [reports/final_evaluation_lock.json](reports/final_evaluation_lock.json) records inputs, code and selection rules before test scoring.

## Repository layout

| Path | Purpose |
| --- | --- |
| `src/bakken_production/` | Download, audits, normalization, features, baseline and ML code |
| `tests/` | Small synthetic and fake-network tests; no historical archive needed |
| `notebooks/` | Initial workbook exploration |
| `reports/` | Methodology, data dictionaries, audits and fixed evaluation reports |
| `reports/figures/final_evaluation/` | Static held-out publication figures |
| `reports/whitepaper/` | LaTeX source, bibliography, revised vector figures and timing sensitivity |
| `data/`, `models/` | Local-only workbooks, Parquet tables, provenance and trained models |

**Local-only generated links:** Some research reports link to interactive Plotly HTML, coverage JSON, or Parquet evaluation artifacts under `reports/figures/` and `data/processed/`. Those linked files are excluded from Git and require locally obtained DMR data and the documented pipeline to regenerate. Static final-evaluation and selected white-paper figures are included.

## Install and test

Run from the repository root with Python 3.11 or newer:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
ruff check .
pytest -q
bakken-download --help
```

The CI workflow runs only lint and fixture-based tests. It downloads no DMR workbooks and trains no models.

## Reproduce the pipeline

The following interfaces are implemented in the named modules. **Full rebuilding requires the separately obtained 128 source workbooks and their validated sidecars.** Commands that build or score artifacts should be run in a separate reproduction checkout, because the local research outputs and primary lock are frozen. The initial audit is specifically for January–March 2025 and needs those three local workbooks.

```bash
# Download range is inclusive. The downloader skips valid existing files and
# records unavailable months and failures in the coverage JSON.
bakken-download --start 2015-01 --end 2025-12 \
  --results-json reports/historical_download_coverage.json
python -m bakken_production.audit
python -m bakken_production.historical_audit
python -m bakken_production.silver
python -m bakken_production.silver_analysis
python -m bakken_production.production_behavior
python -m bakken_production.gold
python -m bakken_production.baselines
python -m bakken_production.baseline_evaluation
python -m bakken_production.xgboost_forecasting
python -m bakken_production.xgboost_evaluation
```

The historical downloader **exits nonzero if any month is unavailable**, including the four recorded early-2015 months; inspect the coverage JSON and continue only with validated available workbooks. Source metadata and hashes stay alongside raw workbooks. Data dictionaries: [silver](reports/silver_data_dictionary.md) and [gold](reports/gold_data_dictionary.md). In the original experiment, `python -m bakken_production.final_forecasting freeze` wrote the protocol lock *before* test scoring, followed by `python -m bakken_production.final_forecasting score` and `python -m bakken_production.final_evaluation`. These historical commands are documented for a fresh reconstruction; **do not regenerate the published lock or rescore in the preserved project checkout**. To create a *separate* lock after rebuilding the upstream data and training artifacts in a fresh, independent checkout, use the implemented `--lock` option:

```bash
python -m bakken_production.final_forecasting freeze \
  --lock data/interim/reproduction_lock.json
python -m bakken_production.final_forecasting score \
  --lock data/interim/reproduction_lock.json \
  --output data/interim/reproduction_test_scores
```

Both output paths are ignored by Git. The first command requires the complete verified raw/silver/gold, baseline and trained-model inputs; it creates a new lock with that checkout's hashes and timestamp. The second command reads that new lock and scores into a separate folder. The published `reports/final_evaluation_lock.json` stays byte-identical. The existing `final_evaluation` report script uses fixed project paths, so its report-generation stage is not redirected by these options; perform a full reconstruction only in an isolated checkout. To verify the existing local archive and frozen inputs without scoring:

```bash
python -c 'from bakken_production.final_forecasting import verify_lock; verify_lock(); print("lock and inputs verified")'
python reports/whitepaper/verify_claims.py
```

The second command needs local final-evaluation Parquet files. The independently published white-paper build instructions are in [reports/whitepaper/README.md](reports/whitepaper/README.md). The [reporting-delay sensitivity script](reports/whitepaper/timing_sensitivity.py) reads saved forecasts and writes only separate sensitivity outputs; it is not part of the locked primary evaluation.

## Limitations and data availability

The backtest uses historical workbook snapshots, which may include revisions made after a forecast issue date; archived point-in-time workbook vintages were unavailable. Actual DMR publication dates may differ from the fixed 45-day assumption. Inception-like population rules and complete-window requirements select wells with sufficiently observed histories, and overlapping origins for the same well are dependent. Pool-specific `BAKKEN` Oil-sheet findings should not be generalized to all Bakken/Three Forks wells or to prospective operations without a live validation study. See the [final report](reports/final_forecasting_evaluation.md) and [white paper](https://badlandsanalytics.com/assets/badlands_analytics_bakken_forecasting.pdf).

The repository does not include raw workbooks, normalized Parquet, bulk predictions, or model binaries. The original source code is [MIT licensed](LICENSE); the technical white paper and research prose are all rights reserved; original research figures are [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); and Badlands Analytics branding is all rights reserved. Third-party DMR data is outside these licenses. DMR public access does **not** by itself establish permission to redistribute its data; see [data and licensing notes](DATA_AND_LICENSES.md). The report links to some generated local artifacts that must be rebuilt from legally obtained data.

## Citation

For the software, use [CITATION.cff](CITATION.cff) or GitHub's “Cite this repository” control after publication. For scientific methods and results, cite **Daniel Lonneman, “Improving Bakken Oil Production Forecasts with Machine Learning: A Comparative Evaluation of Traditional Decline Curve Analysis and Gradient-Boosted Models,” Badlands Analytics**, available at the [published white-paper URL](https://badlandsanalytics.com/assets/badlands_analytics_bakken_forecasting.pdf). No DOI or publication date is asserted here.
