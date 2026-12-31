"""Evaluate saved baseline predictions on train and validation only."""

# ruff: noqa: E501 -- embedded Markdown report prose is kept readable as paragraphs.

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import duckdb
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from bakken_production.audit import file_hash
from bakken_production.baselines import OUTPUT

REPORT = Path("reports/baseline_forecasting.md")
FIGURES = Path("reports/figures/baselines")


def _rows(con: duckdb.DuckDBPyConnection, query: str) -> list[dict]:
    cursor = con.execute(query)
    names = [item[0] for item in cursor.description]
    return [dict(zip(names, item, strict=True)) for item in cursor.fetchall()]


def _table(rows: list[dict], columns: list[str]) -> str:
    if not rows:
        return "No rows."
    lines = ["| " + " | ".join(columns) + " |",
             "| " + " | ".join("---" for _ in columns) + " |"]
    for row in rows:
        values = []
        for column in columns:
            value = row[column]
            if isinstance(value, float):
                values.append(f"{value:,.2f}")
            elif isinstance(value, int):
                values.append(f"{value:,}")
            else:
                values.append(str(value))
        lines.append("| " + " | ".join(values) + " |")
    return "\n".join(lines)


def _copy(con: duckdb.DuckDBPyConnection, query: str, path: Path) -> None:
    con.execute(f"COPY ({query}) TO ? (FORMAT PARQUET, COMPRESSION ZSTD)",
                [str(path)])


def _plots(con: duckdb.DuckDBPyConnection, figures: Path) -> list[Path]:
    figures.mkdir(parents=True, exist_ok=True)
    paths = []
    for horizon in (3, 12):
        # Deterministic well-month sample, stratified only by the hash.
        sample = _rows(con, f"""
            SELECT model, actual_oil_bbl AS actual,
                   forecast_oil_bbl AS forecast
            FROM scored WHERE target_split = 'validation'
              AND horizon_months = {horizon}
              AND hash(api_number || origin_month::VARCHAR) % 13 = 0
            LIMIT 12000
        """)
        fig = make_subplots(rows=2, cols=2, subplot_titles=[
            "Persistence", "Trailing 3 months", "Exponential", "Hyperbolic"
        ])
        for idx, model in enumerate(
            ("persistence", "trailing3", "exponential", "hyperbolic")
        ):
            points = [item for item in sample if item["model"] == model]
            row, col = divmod(idx, 2)
            fig.add_trace(go.Scattergl(
                x=[p["actual"] for p in points],
                y=[p["forecast"] for p in points],
                mode="markers", marker={"size": 4, "opacity": 0.3},
                name=f"{model} (n={len(points)})",
            ), row=row + 1, col=col + 1)
            fig.update_xaxes(title_text="Actual oil (bbl)", row=row + 1,
                             col=col + 1)
            fig.update_yaxes(title_text="Forecast oil (bbl)", row=row + 1,
                             col=col + 1)
        fig.update_layout(
            title=f"Validation {horizon}-month forecast vs actual; "
                  "deterministic origin sample",
            height=850,
        )
        path = figures / f"validation_scatter_{horizon}m.html"
        fig.write_html(
            path, include_plotlyjs="cdn",
            div_id=f"validation_scatter_{horizon}m",
        )
        paths.append(path)
    portfolio = _rows(con, """
        SELECT target_start_month, model,
               sum(actual_oil_bbl) AS actual,
               sum(forecast_oil_bbl) AS forecast,
               count(*) AS n
        FROM scored WHERE target_split = 'validation' AND horizon_months = 3
        GROUP BY 1, 2 ORDER BY 1, 2
    """)
    fig = go.Figure()
    actual = [r for r in portfolio if r["model"] == "persistence"]
    fig.add_trace(go.Scatter(x=[r["target_start_month"] for r in actual],
                             y=[r["actual"] for r in actual],
                             name="Actual", mode="lines+markers"))
    for model in ("persistence", "trailing3", "exponential", "hyperbolic"):
        subset = [r for r in portfolio if r["model"] == model]
        fig.add_trace(go.Scatter(
            x=[r["target_start_month"] for r in subset],
            y=[r["forecast"] for r in subset],
            name=model, mode="lines+markers",
        ))
    fig.update_layout(
        title="Validation 3-month portfolio forecast vs actual; "
              "same complete origins each month",
        xaxis_title="First target month", yaxis_title="Cumulative oil (bbl)",
    )
    path = figures / "validation_portfolio_3m.html"
    fig.write_html(path, include_plotlyjs="cdn", div_id="validation_portfolio_3m")
    paths.append(path)
    return paths


def evaluate(
    predictions: Path = OUTPUT / "predictions.parquet",
    report: Path = REPORT,
    figures: Path = FIGURES,
) -> dict:
    """Write reproducible metrics, plots, and report without touching test rows."""
    output = predictions.parent
    con = duckdb.connect()
    con.execute("SET memory_limit = '2GB'")
    con.from_parquet(str(predictions)).create_view("predictions")
    bad = con.execute("""
        SELECT count(*) FROM predictions
        WHERE target_split IS NULL
           OR target_split NOT IN ('train', 'validation')
           OR forecast_oil_bbl IS NULL OR forecast_oil_bbl < 0
           OR NOT isfinite(forecast_oil_bbl)
           OR target_complete IS NULL
           OR (target_complete AND actual_oil_bbl IS NULL)
           OR (NOT target_complete AND actual_oil_bbl IS NOT NULL)
           OR origin_month IS NULL OR target_start_month IS NULL
           OR target_end_month IS NULL OR horizon_months IS NULL
           OR horizon_months NOT IN (3, 6, 12)
           OR target_start_month <= origin_month
           OR target_end_month <> (target_start_month
               + (horizon_months - 1) * INTERVAL '1 month')::DATE
           OR (target_split = 'train'
               AND target_end_month > DATE '2022-12-01')
           OR (target_split = 'validation'
               AND (target_start_month < DATE '2023-01-01'
                    OR target_end_month > DATE '2023-12-01'))
    """).fetchone()[0]
    if bad:
        raise ValueError(f"Invalid or test-period prediction rows: {bad}")
    mismatched = con.execute("""
        SELECT count(*) FROM (
            SELECT api_number, origin_month, horizon_months,
                   count(*) AS n, count(DISTINCT model) AS models
            FROM predictions GROUP BY ALL HAVING n <> 4 OR models <> 4
        )
    """).fetchone()[0]
    if mismatched:
        raise ValueError(f"Forecast origins have unequal model coverage: {mismatched}")
    con.execute("""
        CREATE VIEW scored AS
        SELECT *, forecast_oil_bbl - actual_oil_bbl AS error_bbl
        FROM predictions
        WHERE target_complete AND target_split IN ('train', 'validation')
    """)
    con.execute("""
        CREATE VIEW coverage AS
        SELECT target_split, horizon_months, model,
               count(*) AS candidate_origins,
               count(*) FILTER (WHERE target_complete) AS evaluated_origins,
               count(*) FILTER (WHERE fallback) AS fallback_origins,
               count(*) FILTER (WHERE fit_status = 'fitted') AS fitted_origins,
               count(*) FILTER (WHERE fit_status = 'optimizer_failed')
                   AS optimizer_failures,
               count(*) FILTER (WHERE fit_status = 'numerical_failure')
                   AS numerical_failures,
               count(*) FILTER (WHERE fit_status = 'rate_out_of_bounds')
                   AS out_of_bounds_failures,
               count(*) FILTER (WHERE fit_status = 'insufficient_history')
                   AS insufficient_history_origins,
               count(*) FILTER (WHERE fit_status = 'zero_origin')
                   AS zero_origin_fallbacks
        FROM predictions GROUP BY 1, 2, 3
    """)
    con.execute("""
        CREATE VIEW segments AS
        SELECT *, 'overall' AS segment_type, 'all' AS segment FROM scored
        UNION ALL
        SELECT *, 'age', CASE
            WHEN observed_age_months < 6 THEN '00-05'
            WHEN observed_age_months < 12 THEN '06-11'
            WHEN observed_age_months < 24 THEN '12-23'
            WHEN observed_age_months < 36 THEN '24-35'
            ELSE '36+' END FROM scored
        UNION ALL
        SELECT *, 'origin_oil_bbl', CASE
            WHEN origin_oil_bbl = 0 THEN 'zero'
            WHEN origin_oil_bbl <= 1000 THEN '0-1000'
            WHEN origin_oil_bbl <= 5000 THEN '1000-5000'
            ELSE '5000+' END FROM scored
        UNION ALL
        SELECT *, 'first_observed_year', first_year::VARCHAR FROM scored
    """)
    con.execute("""
        CREATE VIEW metrics AS
        SELECT target_split, horizon_months, model, segment_type, segment,
               count(*) AS n,
               avg(abs(error_bbl)) AS mae_bbl,
               sqrt(avg(error_bbl * error_bbl)) AS rmse_bbl,
               100 * sum(abs(error_bbl)) / nullif(sum(actual_oil_bbl), 0)
                   AS wape_pct,
               100 * sum(error_bbl) / nullif(sum(actual_oil_bbl), 0)
                   AS signed_bias_pct,
               avg(error_bbl) AS mean_signed_error_bbl
        FROM segments GROUP BY 1, 2, 3, 4, 5
    """)
    con.execute("""
        CREATE VIEW portfolio_monthly AS
        SELECT target_split, horizon_months, model, target_start_month,
               count(*) AS origins,
               sum(actual_oil_bbl) AS actual_oil_bbl,
               sum(forecast_oil_bbl) AS forecast_oil_bbl,
               sum(forecast_oil_bbl - actual_oil_bbl) AS error_bbl
        FROM scored GROUP BY 1, 2, 3, 4
    """)
    con.execute("""
        CREATE VIEW portfolio_summary AS
        SELECT target_split, horizon_months, model,
               count(*) AS target_start_months,
               sum(origins) AS origin_forecasts,
               avg(abs(error_bbl)) AS mean_abs_portfolio_error_bbl,
               100 * sum(abs(error_bbl)) / nullif(sum(actual_oil_bbl), 0)
                   AS portfolio_wape_pct,
               100 * sum(error_bbl) / nullif(sum(actual_oil_bbl), 0)
                   AS portfolio_signed_bias_pct
        FROM portfolio_monthly GROUP BY 1, 2, 3
    """)
    order_by = {
        "coverage": "target_split, horizon_months, model",
        "metrics": "target_split, horizon_months, model, segment_type, segment",
        "portfolio_monthly":
            "target_split, horizon_months, model, target_start_month",
        "portfolio_summary": "target_split, horizon_months, model",
    }
    for name, keys in order_by.items():
        _copy(con, f"SELECT * FROM {name} ORDER BY {keys}",
              output / f"{name}.parquet")
    manifest_path = output / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text())
        manifest["evaluation_outputs"] = {
            name: file_hash(output / f"{name}.parquet")
            for name in order_by
        }
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    main_metrics = _rows(con, """
        SELECT target_split AS split, horizon_months AS horizon,
               model, n,
               round(mae_bbl, 1) AS mae_bbl,
               round(rmse_bbl, 1) AS rmse_bbl,
               round(wape_pct, 1) AS wape_pct,
               round(signed_bias_pct, 1) AS signed_bias_pct
        FROM metrics WHERE segment_type = 'overall'
        ORDER BY split, horizon, model
    """)
    segment_metrics = _rows(con, """
        SELECT horizon_months AS horizon, segment_type, segment,
               max(n) AS n, arg_min(model, mae_bbl) AS lowest_mae_model,
               round(min(mae_bbl), 1) AS lowest_mae_bbl,
               round(max(mae_bbl) FILTER (WHERE model = 'persistence'), 1)
                   AS persistence_mae_bbl,
               round(max(mae_bbl) FILTER (WHERE model = 'exponential'), 1)
                   AS exponential_mae_bbl
        FROM metrics
        WHERE target_split = 'validation' AND segment_type <> 'overall'
        GROUP BY 1, 2, 3 ORDER BY 1, 2, 3
    """)
    cover = _rows(con, """
        SELECT target_split AS split, horizon_months AS horizon, model,
               candidate_origins AS candidates,
               evaluated_origins AS evaluated,
               fallback_origins AS fallbacks,
               round(100.0 * fallback_origins / candidate_origins, 1)
                   AS fallback_pct,
               optimizer_failures + numerical_failures + out_of_bounds_failures
                   AS fit_failures,
               round(100.0 * (optimizer_failures + numerical_failures
                   + out_of_bounds_failures)
                   / candidate_origins, 2) AS fit_failure_pct
        FROM coverage ORDER BY split, horizon, model
    """)
    port = _rows(con, """
        SELECT target_split AS split, horizon_months AS horizon, model,
               target_start_months AS months,
               round(portfolio_wape_pct, 1) AS portfolio_wape_pct,
               round(portfolio_signed_bias_pct, 1) AS portfolio_bias_pct
        FROM portfolio_summary ORDER BY split, horizon, model
    """)
    paths = _plots(con, figures)
    report.parent.mkdir(parents=True, exist_ok=True)
    relative_paths = [Path(os.path.relpath(path, report.parent)) for path in paths]
    content = """# Baseline forecasting: development results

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

"""
    content += _table(cover, ["split", "horizon", "model", "candidates",
                              "evaluated", "fallbacks", "fallback_pct",
                              "fit_failures", "fit_failure_pct"])
    content += """

`candidates` includes incomplete target windows; `evaluated` requires all target months. `fallbacks` includes insufficient positive history and zero-oil origins. Detailed reason counts are in `coverage.parquet`; per-origin fit status, sample count, and parameters are in `fitted_parameters.parquet`.

## Well-origin accuracy

MAE and RMSE are in cumulative oil barrels. WAPE is `100 × Σ|forecast − actual| / Σ actual`. Signed bias is `100 × Σ(forecast − actual) / Σ actual`; positive means overforecast. A zero aggregate actual makes either percentage undefined. No metric removes zero-actual wells.

"""
    content += _table(main_metrics, ["split", "horizon", "model", "n",
                                      "mae_bbl", "rmse_bbl", "wape_pct",
                                      "signed_bias_pct"])
    content += """

The complete `metrics.parquet` includes the same metrics by **observed age** (0–5, 6–11, 12–23, 24–35, 36+ months), **origin monthly oil volume** (zero, 0–1,000, 1,000–5,000, >5,000 bbl), and **first-observed production year**. These are descriptive slices, not causal comparisons; each slice includes its sample size. The table below summarizes validation MAE for each slice and horizon; the lowest-MAE model is identified within that slice only.

"""
    content += _table(segment_metrics, [
        "horizon", "segment_type", "segment", "n", "lowest_mae_model",
        "lowest_mae_bbl", "persistence_mae_bbl", "exponential_mae_bbl",
    ])
    winners = [
        min(
            (row for row in main_metrics
             if row["split"] == "validation" and row["horizon"] == horizon),
            key=lambda row: row["mae_bbl"],
        )
        for horizon in (3, 6, 12)
    ]
    older = next(
        row for row in segment_metrics
        if row["horizon"] == 3 and row["segment_type"] == "age"
        and row["segment"] == "36+"
    )
    content += "\n\nOn overall validation MAE, " + ", ".join(
        f"{row['model']} is lowest at {row['horizon']} months "
        f"({row['mae_bbl']:,.1f} bbl)" for row in winners
    )
    content += (
        f". In the 3-month age-36+ slice ({older['n']:,} origins), "
        f"{older['lowest_mae_model']} has the lowest MAE. "
        "Differences across age and vintage reflect cohort mix and volume; "
        "these slices do not establish model superiority for every well."
    )
    content += """

## Portfolio accuracy

For each first target month, forecasts and actual volumes are summed over the same eligible origins. Portfolio WAPE sums the absolute monthly portfolio errors before dividing by total actual oil; it is not the sum of individual absolute errors. Target windows overlap, so the monthly portfolio series must not be interpreted as non-overlapping produced barrels.

"""
    content += _table(port, ["split", "horizon", "model", "months",
                              "portfolio_wape_pct", "portfolio_bias_pct"])
    content += "\n\n## Forecast-versus-actual figures\n\n"
    content += "\n".join(f"- [{path.name}]({path})" for path in relative_paths)
    content += """

Scatter figures use a deterministic origin sample and show its per-model sample size. The portfolio figure uses every complete validation origin for the 3-month horizon. The validation 12-month set has a narrow origin window, so its result should not be generalized to all operating conditions in 2023.

## Artifacts and limitations

Run `.venv/bin/python -m bakken_production.baselines`, followed by `.venv/bin/python -m bakken_production.baseline_evaluation`. Output Parquet and a hash manifest are under `data/processed/baselines/`: `predictions`, `fitted_parameters`, `coverage`, `metrics`, `portfolio_monthly`, and `portfolio_summary`. Predictions retain actuals only for train/validation candidates, plus the method used and fallback status. Raw, silver, and gold files are read-only inputs.

Completeness-based evaluation selects continuously reported wells and can underrepresent interruptions or pool changes. First observed production is not verified first-ever production. Historical workbook revisions mean this is a temporal indexing backtest, not a fully vintage-correct prospective simulation. Decline fits use reported calendar-day average oil rates; they do not model producing-day exposure, operational changes, or individual shut-in/restart physics.
"""
    report.write_text(content)
    con.close()
    return {"metrics": len(main_metrics), "figures": [str(p) for p in paths]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--predictions", type=Path,
                        default=OUTPUT / "predictions.parquet")
    parser.add_argument("--report", type=Path, default=REPORT)
    parser.add_argument("--figures", type=Path, default=FIGURES)
    args = parser.parse_args()
    print(evaluate(args.predictions, args.report, args.figures))


if __name__ == "__main__":
    main()
