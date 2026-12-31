"""Compare train/validation XGBoost forecasts with all four baselines."""

# ruff: noqa: E501 -- embedded Markdown report prose is kept as paragraphs.

from __future__ import annotations

import argparse
import json
import os
from datetime import date
from pathlib import Path

import duckdb
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from bakken_production.audit import file_hash
from bakken_production.baseline_evaluation import _table
from bakken_production.xgboost_forecasting import BASELINES, OUTPUT

REPORT = Path("reports/machine_learning_forecasting.md")
FIGURES = Path("reports/figures/machine_learning")


def _rows(con: duckdb.DuckDBPyConnection, query: str) -> list[dict]:
    cursor = con.execute(query)
    names = [item[0] for item in cursor.description]
    return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def _copy(con: duckdb.DuckDBPyConnection, query: str, path: Path) -> None:
    con.execute(f"COPY ({query}) TO ? (FORMAT PARQUET, COMPRESSION ZSTD)",
                [str(path)])


def _scatter(con: duckdb.DuckDBPyConnection, figures: Path, horizon: int) -> Path:
    sample = _rows(con, f"""
        SELECT model, actual_oil_bbl AS actual,
               forecast_oil_bbl AS forecast
        FROM comparison WHERE target_split = 'validation'
          AND horizon_months = {horizon}
          AND hash(api_number || origin_month::VARCHAR) % 19 = 0
        ORDER BY api_number, origin_month, model LIMIT 15000
    """)
    models = (
        "persistence", "trailing3", "exponential", "hyperbolic",
        "xgboost_direct", "xgboost_hybrid",
    )
    fig = make_subplots(rows=2, cols=3, subplot_titles=models)
    for n, model in enumerate(models):
        subset = [row for row in sample if row["model"] == model]
        row, col = divmod(n, 3)
        fig.add_trace(go.Scattergl(
            x=[p["actual"] for p in subset],
            y=[p["forecast"] for p in subset], mode="markers",
            marker={"size": 4, "opacity": 0.3},
            name=f"{model} (n={len(subset)})",
        ), row=row + 1, col=col + 1)
        fig.update_xaxes(title_text="Actual oil (bbl)", row=row + 1,
                         col=col + 1)
        fig.update_yaxes(title_text="Forecast oil (bbl)", row=row + 1,
                         col=col + 1)
    fig.update_layout(
        title=f"Validation {horizon}-month forecast vs actual; "
              "deterministic origin sample", height=850,
    )
    path = figures / f"validation_forecast_scatter_{horizon}m.html"
    fig.write_html(path, include_plotlyjs="cdn",
                   div_id=f"ml_scatter_{horizon}m")
    return path


def _residual_plot(con: duckdb.DuckDBPyConnection, figures: Path) -> Path:
    sample = _rows(con, """
        SELECT model, forecast_oil_bbl AS forecast,
               forecast_oil_bbl - actual_oil_bbl AS residual
        FROM comparison WHERE target_split = 'validation'
          AND horizon_months = 3
          AND model IN ('xgboost_direct', 'xgboost_hybrid')
          AND hash(api_number || origin_month::VARCHAR) % 17 = 0
        ORDER BY api_number, origin_month, model LIMIT 10000
    """)
    fig = make_subplots(rows=2, cols=2, subplot_titles=(
        "Direct: residual vs forecast", "Direct: residual distribution",
        "Hybrid: residual vs forecast", "Hybrid: residual distribution",
    ))
    for idx, model in enumerate(("xgboost_direct", "xgboost_hybrid")):
        subset = [row for row in sample if row["model"] == model]
        fig.add_trace(go.Scattergl(
            x=[p["forecast"] for p in subset],
            y=[p["residual"] for p in subset], mode="markers",
            marker={"size": 4, "opacity": 0.25},
            name=f"{model} (n={len(subset)})",
        ), row=idx + 1, col=1)
        fig.add_trace(go.Histogram(
            x=[p["residual"] for p in subset], nbinsx=70,
            name=f"{model} residuals",
        ), row=idx + 1, col=2)
        fig.update_xaxes(title_text="Forecast oil (bbl)", row=idx + 1,
                         col=1)
        fig.update_yaxes(title_text="Forecast − actual (bbl)", row=idx + 1,
                         col=1)
        fig.update_xaxes(title_text="Forecast − actual (bbl)",
                         row=idx + 1, col=2)
    fig.update_layout(
        title="Validation 3-month residual diagnostics; deterministic sample",
        height=800,
    )
    path = figures / "validation_residual_diagnostics_3m.html"
    fig.write_html(path, include_plotlyjs="cdn", div_id="ml_residuals_3m")
    return path


def _representative_well(
    con: duckdb.DuckDBPyConnection, figures: Path
) -> tuple[Path, str]:
    # Selection depends on origin count and stable hash, never forecast error.
    api = con.execute("""
        SELECT api_number FROM comparison
        WHERE target_split = 'validation' AND horizon_months = 3
          AND model = 'xgboost_direct'
        GROUP BY api_number HAVING count(*) >= 6
        ORDER BY hash(api_number) LIMIT 1
    """).fetchone()
    if api is None:
        raise ValueError("No validation well with six complete origins")
    rows = _rows(con, """
        SELECT target_start_month, model, actual_oil_bbl, forecast_oil_bbl
        FROM comparison WHERE api_number = ? AND target_split = 'validation'
          AND horizon_months = 3 ORDER BY target_start_month, model
    """.replace("?", "'" + api[0].replace("'", "''") + "'"))
    fig = go.Figure()
    actual = [row for row in rows if row["model"] == "exponential"]
    fig.add_trace(go.Scatter(
        x=[r["target_start_month"] for r in actual],
        y=[r["actual_oil_bbl"] for r in actual],
        name="Actual", mode="lines+markers",
    ))
    for model in ("exponential", "xgboost_direct", "xgboost_hybrid"):
        subset = [row for row in rows if row["model"] == model]
        fig.add_trace(go.Scatter(
            x=[r["target_start_month"] for r in subset],
            y=[r["forecast_oil_bbl"] for r in subset],
            name=model, mode="lines+markers",
        ))
    fig.update_layout(
        title="Representative validation well: complete 3-month forecasts",
        xaxis_title="First target month", yaxis_title="Oil (bbl)",
    )
    path = figures / "representative_well_3m.html"
    fig.write_html(path, include_plotlyjs="cdn", div_id="ml_well_3m")
    return path, api[0]


def _importance_plots(output: Path, figures: Path) -> list[Path]:
    paths = []
    for horizon in (3, 6, 12):
        fig = make_subplots(rows=1, cols=2, subplot_titles=(
            "Direct", "Hybrid residual",
        ))
        for idx, approach in enumerate(("direct", "hybrid")):
            path = output / f"importance_{approach}_{horizon}m.parquet"
            con = duckdb.connect()
            data = _rows(con, """
                SELECT feature, gain FROM read_parquet(?)
                ORDER BY gain DESC LIMIT 15
            """.replace("?", "'" + str(path.resolve()).replace("'", "''") + "'"))
            con.close()
            data.reverse()
            fig.add_trace(go.Bar(
                x=[row["gain"] for row in data],
                y=[row["feature"] for row in data], orientation="h",
                name=approach,
            ), row=1, col=idx + 1)
            fig.update_xaxes(title_text="XGBoost split gain", row=1,
                             col=idx + 1)
        fig.update_layout(
            title=f"Selected {horizon}-month model feature importance",
            height=650,
        )
        figure = figures / f"importance_{horizon}m.html"
        fig.write_html(figure, include_plotlyjs="cdn",
                       div_id=f"ml_importance_{horizon}m")
        paths.append(figure)
    return paths


def evaluate(
    output: Path = OUTPUT, baselines: Path = BASELINES,
    report: Path = REPORT, figures: Path = FIGURES,
) -> dict:
    output = Path(output)
    manifest = json.loads((output / "manifest.json").read_text())
    if file_hash(output / "predictions.parquet") != manifest["output_hashes"][
        "predictions"
    ]:
        raise ValueError("ML prediction checksum mismatch")
    cutoff = date.fromisoformat(manifest["first_validation_issue_date"])
    delay = int(manifest["target_reporting_delay_days"])
    con = duckdb.connect()
    con.execute("SET memory_limit = '2GB'")
    con.from_parquet(str(output / "predictions.parquet")).create_view("ml")
    con.from_parquet(str(baselines / "predictions.parquet")).create_view("baseline")
    con.execute(f"""
        CREATE VIEW comparison AS
        SELECT api_number, origin_month, target_start_month,
               horizon_months, target_split, first_year AS vintage,
               observed_age_months AS age_months, origin_oil_bbl,
               actual_oil_bbl, forecast_oil_bbl, model
        FROM baseline WHERE target_complete
          AND target_split IN ('train', 'validation')
          AND (target_split = 'validation' OR
               last_day(target_end_month) +
               INTERVAL '{delay} days' < DATE '{cutoff}')
        UNION ALL
        SELECT api_number, origin_month, target_start_month,
               horizon_months, target_split, vintage, age_months,
               origin_oil_bbl, actual_oil_bbl, forecast_oil_bbl, model
        FROM ml
    """)
    invalid = con.execute("""
        SELECT count(*) FROM comparison
        WHERE target_split NOT IN ('train', 'validation')
           OR target_split IS NULL OR actual_oil_bbl IS NULL
           OR forecast_oil_bbl IS NULL OR forecast_oil_bbl < 0
           OR NOT isfinite(forecast_oil_bbl)
    """).fetchone()[0]
    if invalid:
        raise ValueError(f"Invalid or test prediction rows: {invalid}")
    mismatches = con.execute("""
        SELECT count(*) FROM (
            SELECT api_number, origin_month, horizon_months,
                   count(*) AS n, count(DISTINCT model) AS model_count,
                   count(DISTINCT target_split) AS splits,
                   count(DISTINCT target_start_month) AS starts,
                   min(actual_oil_bbl) AS min_actual,
                   max(actual_oil_bbl) AS max_actual
            FROM comparison GROUP BY 1, 2, 3
            HAVING n <> 6 OR model_count <> 6 OR splits <> 1
                OR starts <> 1 OR min_actual <> max_actual
        )
    """).fetchone()[0]
    if mismatches:
        raise ValueError(f"Models lack identical eligible origins: {mismatches}")
    con.execute("""
        CREATE VIEW scored AS
        SELECT *, forecast_oil_bbl - actual_oil_bbl AS error_bbl
        FROM comparison
    """)
    con.execute("""
        CREATE VIEW segments AS
        SELECT *, 'overall' AS segment_type, 'all' AS segment FROM scored
        UNION ALL
        SELECT *, 'age', CASE
            WHEN age_months < 6 THEN '00-05'
            WHEN age_months < 12 THEN '06-11'
            WHEN age_months < 24 THEN '12-23'
            WHEN age_months < 36 THEN '24-35'
            ELSE '36+' END FROM scored
        UNION ALL
        SELECT *, 'origin_oil_bbl', CASE
            WHEN origin_oil_bbl = 0 THEN 'zero'
            WHEN origin_oil_bbl <= 1000 THEN '0-1000'
            WHEN origin_oil_bbl <= 5000 THEN '1000-5000'
            ELSE '5000+' END FROM scored
        UNION ALL
        SELECT *, 'first_observed_year', vintage::VARCHAR FROM scored
    """)
    con.execute("""
        CREATE VIEW metrics AS
        SELECT target_split, horizon_months, model, segment_type, segment,
               count(*) AS n, avg(abs(error_bbl)) AS mae_bbl,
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
               count(*) AS origins, sum(actual_oil_bbl) AS actual_oil_bbl,
               sum(forecast_oil_bbl) AS forecast_oil_bbl,
               sum(error_bbl) AS error_bbl
        FROM scored GROUP BY 1, 2, 3, 4
    """)
    con.execute("""
        CREATE VIEW portfolio_summary AS
        SELECT target_split, horizon_months, model,
               count(*) AS target_start_months, sum(origins) AS origins,
               avg(abs(error_bbl)) AS mean_abs_portfolio_error_bbl,
               100 * sum(abs(error_bbl)) / nullif(sum(actual_oil_bbl), 0)
                   AS portfolio_wape_pct,
               100 * sum(error_bbl) / nullif(sum(actual_oil_bbl), 0)
                   AS portfolio_signed_bias_pct
        FROM portfolio_monthly GROUP BY 1, 2, 3
    """)
    con.execute("""
        CREATE VIEW relative_reduction AS
        SELECT m.target_split, m.horizon_months, m.model, m.n,
               100 * (1 - m.mae_bbl / e.mae_bbl) AS mae_reduction_pct,
               100 * (1 - m.rmse_bbl / e.rmse_bbl) AS rmse_reduction_pct,
               100 * (1 - m.wape_pct / e.wape_pct) AS wape_reduction_pct,
               100 * (1 - p.portfolio_wape_pct / ep.portfolio_wape_pct)
                   AS portfolio_wape_reduction_pct
        FROM metrics m JOIN metrics e
          ON m.target_split = e.target_split
         AND m.horizon_months = e.horizon_months
         AND e.model = 'exponential' AND e.segment_type = 'overall'
        JOIN portfolio_summary p
          ON m.target_split = p.target_split
         AND m.horizon_months = p.horizon_months AND m.model = p.model
        JOIN portfolio_summary ep
          ON m.target_split = ep.target_split
         AND m.horizon_months = ep.horizon_months
         AND ep.model = 'exponential'
        WHERE m.segment_type = 'overall'
          AND m.model IN ('xgboost_direct', 'xgboost_hybrid')
    """)
    con.execute("""
        CREATE VIEW residual_diagnostics AS
        SELECT target_split, horizon_months, model, count(*) AS n,
               avg(error_bbl) AS mean_residual_bbl,
               quantile_cont(error_bbl, 0.10) AS p10_residual_bbl,
               quantile_cont(error_bbl, 0.50) AS median_residual_bbl,
               quantile_cont(error_bbl, 0.90) AS p90_residual_bbl,
               corr(forecast_oil_bbl, error_bbl) AS forecast_residual_corr
        FROM scored WHERE model IN ('xgboost_direct', 'xgboost_hybrid')
        GROUP BY 1, 2, 3
    """)
    order_by = {
        "metrics": "target_split, horizon_months, model, segment_type, segment",
        "portfolio_monthly":
            "target_split, horizon_months, model, target_start_month",
        "portfolio_summary": "target_split, horizon_months, model",
        "relative_reduction": "target_split, horizon_months, model",
        "residual_diagnostics": "target_split, horizon_months, model",
    }
    for name, keys in order_by.items():
        _copy(con, f"SELECT * FROM {name} ORDER BY {keys}",
              output / f"{name}.parquet")
    figures.mkdir(parents=True, exist_ok=True)
    paths = [_scatter(con, figures, horizon) for horizon in (3, 12)]
    paths.append(_residual_plot(con, figures))
    representative_path, representative_api = _representative_well(
        con, figures
    )
    paths.append(representative_path)
    paths.extend(_importance_plots(output, figures))
    main = _rows(con, """
        SELECT target_split AS split, horizon_months AS horizon, model, n,
               round(mae_bbl, 1) AS mae_bbl,
               round(rmse_bbl, 1) AS rmse_bbl,
               round(wape_pct, 1) AS wape_pct,
               round(signed_bias_pct, 1) AS signed_bias_pct
        FROM metrics WHERE segment_type = 'overall'
        ORDER BY split, horizon, model
    """)
    portfolio = _rows(con, """
        SELECT target_split AS split, horizon_months AS horizon, model,
               target_start_months AS months,
               round(portfolio_wape_pct, 1) AS portfolio_wape_pct,
               round(portfolio_signed_bias_pct, 1) AS portfolio_bias_pct
        FROM portfolio_summary ORDER BY split, horizon, model
    """)
    relative = _rows(con, """
        SELECT target_split AS split, horizon_months AS horizon, model, n,
               round(mae_reduction_pct, 1) AS mae_reduction_pct,
               round(rmse_reduction_pct, 1) AS rmse_reduction_pct,
               round(portfolio_wape_reduction_pct, 1)
                   AS portfolio_wape_reduction_pct
        FROM relative_reduction ORDER BY split, horizon, model
    """)
    segments = _rows(con, """
        SELECT horizon_months AS horizon, segment_type, segment,
               max(n) AS n, arg_min(model, mae_bbl) AS lowest_mae_model,
               round(max(mae_bbl) FILTER (WHERE model = 'exponential'), 1)
                   AS exponential_mae_bbl,
               round(max(mae_bbl) FILTER (WHERE model = 'xgboost_direct'), 1)
                   AS direct_mae_bbl,
               round(max(mae_bbl) FILTER (WHERE model = 'xgboost_hybrid'), 1)
                   AS hybrid_mae_bbl
        FROM metrics WHERE target_split = 'validation'
          AND segment_type <> 'overall'
        GROUP BY 1, 2, 3 ORDER BY 1, 2, 3
    """)
    diagnostics = _rows(con, """
        SELECT target_split AS split, horizon_months AS horizon, model, n,
               round(mean_residual_bbl, 1) AS mean_residual_bbl,
               round(p10_residual_bbl, 1) AS p10_residual_bbl,
               round(median_residual_bbl, 1) AS median_residual_bbl,
               round(p90_residual_bbl, 1) AS p90_residual_bbl,
               round(forecast_residual_corr, 3) AS forecast_residual_corr
        FROM residual_diagnostics WHERE target_split = 'validation'
        ORDER BY horizon, model
    """)
    importance_pattern = str(
        (output / "importance_*.parquet").resolve()
    ).replace("'", "''")
    top_importance = _rows(con, f"""
        WITH ranked AS (
            SELECT horizon_months AS horizon, approach, feature,
                   round(gain, 2) AS gain,
                   row_number() OVER (
                       PARTITION BY horizon_months, approach
                       ORDER BY gain DESC, feature
                   ) AS rank
            FROM read_parquet('{importance_pattern}')
        )
        SELECT horizon, approach, feature, gain FROM ranked
        WHERE rank <= 5 ORDER BY horizon, approach, rank
    """)
    selected = []
    for horizon, approaches in manifest["selected_models"].items():
        for approach, details in approaches.items():
            selected.append({
                "horizon": horizon, "approach": approach,
                "search_id": details["search_id"],
                "train_origins": details["train_origins"],
                "validation_origins": details["validation_origins"],
                "trees_used": details["trees_used"],
                "max_depth": details["max_depth"],
                "learning_rate": details["learning_rate"],
                "training_seconds": details["training_seconds"],
                "validation_mae_bbl": details["validation_mae_bbl"],
            })
    selected.sort(key=lambda row: (int(row["horizon"]), row["approach"]))
    report.parent.mkdir(parents=True, exist_ok=True)
    figure_links = [Path(os.path.relpath(path, report.parent)) for path in paths]
    content = f"""# XGBoost forecasting: development evaluation

## Scope and leakage controls

Six separate models were selected: direct cumulative-oil prediction and an exponential-decline residual model for each 3-, 6-, and 12-month horizon. Only complete gold targets whose entire window lies in the train (through 2022) or validation (2023) split were loaded. The 2024–2025 final test outcomes were not used for fitting, selection, diagnostics, or reporting. All four prior baselines and both XGBoost approaches are scored on exactly the same API–origin–horizon keys. The evaluator rejects mismatched keys, actual values, splits, or missing model forecasts.

The direct model uses an explicit allowlist of point-in-time gold numeric features and current/past operator, field, and county values. The hybrid model adds the exponential baseline forecast, which itself uses only origin history, and predicts `actual future oil − exponential forecast`. Final direct and hybrid outputs are clipped at zero barrels. The API, FileNo, source identifiers, target completeness, split, future production, and target end date are never input features. Calendar month of origin is known at issue time. Category vocabularies are chosen from training rows only; unknown validation categories map to an `other` indicator. Missing numeric values stay missing for XGBoost rather than being filled from later data.

To avoid training-label leakage into the earliest validation forecast, training is restricted to targets whose assumed report availability (target month-end plus 45 days) precedes **{cutoff}**, the earliest validation issue date. This removes late-2022 train labels not yet observable at that date. All four baselines are compared on the same restricted training origins and all complete validation origins. No model is updated during validation.

The source gold data use a 45-day reporting-delay approximation and historical workbook snapshots that may contain later revisions. These limitations persist here. The same well may appear in both chronological splits at different forecast origins; this evaluates existing-well forecasting, not unseen-well generalization.

## Search and selected configurations

The fixed, reproducible search tested three shallow histogram-tree configurations per approach and horizon, with seed 42 and four CPU threads. All configurations use squared-error fitting, `mae` early stopping on validation with patience 25, and at most 300–450 trees. Depths are 3, 4, and 5; learning rates are 0.03 or 0.05; minimum child weights are 5 or 10; subsample and feature-sample fractions are 0.8–0.9. The selected configuration minimizes validation MAE **after** nonnegative clipping and, for the hybrid, adding the exponential baseline. Models were fitted only on train rows. Validation chose hyperparameters and stopping iteration; there was no refit on validation. Validation scores are used for both selection and reporting and can be optimistic. The final test period is reserved for later assessment. The full candidate configurations, train times, and validation scores are saved in `search_results.parquet`.

"""
    content += _table(selected, ["horizon", "approach", "search_id",
                                 "train_origins", "validation_origins",
                                 "trees_used", "max_depth", "learning_rate",
                                 "training_seconds", "validation_mae_bbl"])
    content += """

## Identical-origin accuracy

MAE and RMSE are cumulative barrels. WAPE is `100 × Σ|forecast − actual| / Σ actual`; signed bias is `100 × Σ(forecast − actual) / Σ actual` (positive means overforecast). Every row below uses the same complete origins for a given split and horizon. No zero-actual origin is silently dropped.

"""
    content += _table(main, ["split", "horizon", "model", "n", "mae_bbl",
                             "rmse_bbl", "wape_pct", "signed_bias_pct"])
    content += """

## Relative reductions versus exponential decline

Positive percentages mean the XGBoost approach reduced error. MAE and RMSE reductions compare well-origin errors; portfolio WAPE reduction compares absolute aggregated monthly errors. Each comparison uses the same eligible origins.

"""
    content += _table(relative, ["split", "horizon", "model", "n",
                                 "mae_reduction_pct", "rmse_reduction_pct",
                                 "portfolio_wape_reduction_pct"])
    content += """

## Age, origin volume, and vintage

The table gives validation MAE by observed well age, origin monthly oil volume, and first-observed production year. The best model is selected within each slice; the full `metrics.parquet` includes MAE, RMSE, WAPE, signed bias, and sample size for all six models and all horizons. These slices are descriptive and can reflect differences in cohort mix or reporting completeness.

"""
    content += _table(segments, ["horizon", "segment_type", "segment", "n",
                                 "lowest_mae_model", "exponential_mae_bbl",
                                 "direct_mae_bbl", "hybrid_mae_bbl"])
    content += """

## Portfolio-level error

Within each first target month, the evaluator sums forecast and actual barrels across identical eligible origins, then computes portfolio error. Overlapping target windows make these a forecast-origin portfolio series, not a non-overlapping oil production series. The 12-month validation horizon has only one target-start month, so its portfolio WAPE equals absolute aggregate bias and is sensitive to that one window.

"""
    content += _table(portfolio, ["split", "horizon", "model", "months",
                                   "portfolio_wape_pct", "portfolio_bias_pct"])
    content += """

## Feature importance

The table lists the five largest XGBoost split-gain features per selected model. Gain describes how the fitted trees split this training sample. Correlated variables can divide gain, and gain is not a causal effect or a stable ranking under a different sample.

"""
    content += _table(top_importance, [
        "horizon", "approach", "feature", "gain",
    ])
    content += """

## Residual diagnostics and interpretation

Residual means `forecast − actual`, so positive values indicate overforecast. The table is for validation; plots show a deterministic origin sample. A relationship between forecast size and residual suggests scale-dependent error. The report does not treat feature gain as causal importance.

"""
    content += _table(diagnostics, [
        "split", "horizon", "model", "n", "mean_residual_bbl",
        "p10_residual_bbl", "median_residual_bbl", "p90_residual_bbl",
        "forecast_residual_corr",
    ])
    content += "\n\n## Interactive figures\n\n"
    content += "\n".join(
        f"- [{path.name}]({path})" for path in figure_links
    )
    content += f"""

The representative well plot selects API `{representative_api}` by a stable identifier hash among wells with at least six complete 3-month validation origins. Selection does not use forecast error. Scatter and diagnostic plots use deterministic origin samples and show their sample sizes. Feature-importance plots show XGBoost split gain for the selected models; correlated features can share or displace gain.

## Reproduction and artifacts

Run `.venv/bin/python -m bakken_production.xgboost_forecasting` then `.venv/bin/python -m bakken_production.xgboost_evaluation`. Selected model JSON files are under `models/xgboost/`. `data/processed/ml_xgboost/` contains train/validation predictions, all search results, feature gain tables, metrics, portfolio summaries, relative error reductions, residual diagnostics, and a manifest recording input hashes, versions, seeds, selected configurations, training times, category vocabularies, and feature order. Existing raw, silver, gold, and baseline outputs are read-only inputs. No final test score is reported.
"""
    report.write_text(content)
    manifest["evaluation_outputs"] = {
        name: file_hash(output / f"{name}.parquet") for name in order_by
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    con.close()
    return {"comparison_rows": sum(row["n"] for row in main),
            "figures": [str(path) for path in paths]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--baselines", type=Path, default=BASELINES)
    parser.add_argument("--report", type=Path, default=REPORT)
    parser.add_argument("--figures", type=Path, default=FIGURES)
    args = parser.parse_args()
    print(evaluate(args.output, args.baselines, args.report, args.figures))


if __name__ == "__main__":
    main()
