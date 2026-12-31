# Badlands Analytics Bakken forecasting white paper

`badlands_analytics_bakken_forecasting.pdf` is the compiled technical white paper. The source is `main.tex`; `references.bib` records bibliographic metadata, and the PDF's reference list is rendered explicitly in `main.tex` so the build needs no separate BibTeX program. Keep those entries synchronized when editing citations.

The original reviewed version is preserved locally under the Git-ignored `original/` directory (PDF, LaTeX source, bibliography and README). Its PDF SHA-256 is `bb121358e7176bbe356ad5f15c89da32296fcbae6159808b08178fdbfdbe061f`. At the time the paper was reviewed, this repository had no Git commit, so the paper used the frozen evaluation-lock SHA-256 `fafc35c271c1ca2b28ccda4605403fc044e11b1a0523f6bbd8f4f8f166e14776` as its reproducibility identifier. The repository has since received an initial commit; the historical lock identifier remains the paper's correct identifier. The website URL, `https://badlandsanalytics.com`, was supplied by the project owner.

## Rebuild

From the project root, with the project virtual environment and a LaTeX engine installed:

```bash
MPLCONFIGDIR=/tmp/bakken-matplotlib .venv/bin/python reports/whitepaper/make_figures.py
MPLCONFIGDIR=/tmp/bakken-matplotlib .venv/bin/python reports/whitepaper/make_review_figures.py
.venv/bin/python reports/whitepaper/timing_sensitivity.py
.venv/bin/python reports/whitepaper/verify_claims.py
cd reports/whitepaper
tectonic main.tex --outdir . --keep-logs
cp main.pdf badlands_analytics_bakken_forecasting.pdf
```

Tectonic 0.17 was used for the supplied PDF. The first build downloads its LaTeX bundle; later builds use its cache. `make_figures.py` recreates the vector production-age curve from `reports/production_behavior_age_curve.csv`. `make_review_figures.py` replots the five evaluation charts as vector PDFs from frozen Parquet artifacts. The original five PNGs remain byte-identical to `reports/figures/final_evaluation/`, as checked by `verify_claims.py`. `timing_sensitivity.py` audits the 45-day label-availability cutoff and scores the saved forecasts on later issue dates only. No source data, models, or primary evaluation files are edited by this workflow.

## Evidence and interpretation

The headline values are checked against `data/processed/final_evaluation/{metrics,relative_reduction,paired_intervals,portfolio_summary}.parquet`. The paper also draws from the project reports named in the request and the locked protocol at `reports/final_evaluation_lock.json`. The DMR reporting index, Forms 5 and 5B, Arps (1945), and Chen and Guestrin (2016) were checked against their primary pages. The paper reports retrospective performance for an exact Oil-sheet `BAKKEN` pool population with complete target windows. The available historical workbooks may contain post-issue revisions.

See `technical_editorial_review.md` for the change log and `validation_timing_sensitivity.md` for the separate timing audit. The complete sensitivity metrics for all six methods at each horizon are in `validation_timing_sensitivity.csv`.
