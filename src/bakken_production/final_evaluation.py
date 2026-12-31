"""Locked held-out metrics, paired uncertainty, figures, and final report."""

# ruff: noqa: E501 -- embedded Markdown report prose is kept as paragraphs.

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from bakken_production.audit import file_hash
from bakken_production.baseline_evaluation import _table
from bakken_production.final_forecasting import (
    CI_REPLICATES,
    CI_SEED,
    GOLD,
    LOCK,
    ML,
    MODEL_NAMES,
    OUTPUT,
    SELECTED,
    verify_lock,
)

REPORT = LOCK.parent / "final_forecasting_evaluation.md"
FIGURES = LOCK.parent / "figures/final_evaluation"
COLORS = {
    "xgboost_direct": "#0B7285",
    "xgboost_hybrid": "#087F5B",
    "exponential": "#D9480F",
    "hyperbolic": "#E67700",
    "persistence": "#7048A5",
    "trailing3": "#868E96",
    "actual": "#202B3A",
}


def rows(con: duckdb.DuckDBPyConnection, sql: str) -> list[dict]:
    cursor = con.execute(sql)
    columns = [entry[0] for entry in cursor.description]
    return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]


def write_parquet(con: duckdb.DuckDBPyConnection, sql: str, path: Path) -> None:
    con.execute(f"COPY ({sql}) TO ? (FORMAT PARQUET, COMPRESSION ZSTD)",
                [str(path)])


def bootstrap_paired_improvement(
    well: np.ndarray, month: np.ndarray,
    improvements: np.ndarray, comparison_names: list[str],
    horizon: int, replicates: int = CI_REPLICATES,
    seed: int = CI_SEED,
) -> list[dict]:
    """Paired well and circular calendar-block bootstrap of mean improvement."""
    if improvements.ndim != 2 or improvements.shape[0] != len(well):
        raise ValueError("Improvement shape does not match origins")
    if improvements.shape[1] != len(comparison_names) or not np.isfinite(
        improvements
    ).all():
        raise ValueError("Invalid paired improvements")
    wells, well_idx = np.unique(well, return_inverse=True)
    months, month_idx = np.unique(month, return_inverse=True)
    n_wells, n_months = len(wells), len(months)
    if n_wells < 2 or n_months < 2:
        raise ValueError("Need at least two wells and target-start months")
    n_comparisons = improvements.shape[1]
    cell_sum = np.zeros((n_wells, n_months, n_comparisons), dtype=np.float64)
    cell_count = np.zeros((n_wells, n_months), dtype=np.float64)
    np.add.at(cell_sum, (well_idx, month_idx), improvements)
    np.add.at(cell_count, (well_idx, month_idx), 1.0)
    observed = improvements.mean(axis=0)
    block = min(horizon, max(2, n_months // 2))
    rng = np.random.default_rng(seed + horizon)
    draws = np.empty((replicates, n_comparisons), dtype=np.float64)
    blocks_needed = math.ceil(n_months / block)
    offsets = np.arange(block)
    for draw in range(replicates):
        well_weights = np.bincount(
            rng.integers(n_wells, size=n_wells), minlength=n_wells
        )
        starts = rng.integers(n_months, size=blocks_needed)
        sampled_months = ((starts[:, None] + offsets) % n_months).ravel()
        sampled_months = sampled_months[:n_months]
        month_weights = np.bincount(sampled_months, minlength=n_months)
        weighted_sum = np.tensordot(well_weights, cell_sum, axes=(0, 0))
        weighted_count = well_weights @ cell_count
        denominator = month_weights @ weighted_count
        if denominator == 0:
            raise ValueError("Bootstrap draw has no eligible origins")
        draws[draw] = (month_weights @ weighted_sum) / denominator
    lower = np.quantile(draws, 0.025, axis=0)
    upper = np.quantile(draws, 0.975, axis=0)
    return [
        {
            "horizon_months": horizon, "comparison": name,
            "origins": len(well), "wells": n_wells,
            "target_start_months": n_months,
            "calendar_block_months": block,
            "replicates": replicates, "seed": seed + horizon,
            "mean_improvement_bbl": float(observed[index]),
            "ci_low_bbl": float(lower[index]),
            "ci_high_bbl": float(upper[index]),
        }
        for index, name in enumerate(comparison_names)
    ]


def paired_intervals(con: duckdb.DuckDBPyConnection) -> list[dict]:
    result = []
    for horizon in (3, 6, 12):
        primary = SELECTED[str(horizon)]
        comparisons = [
            ("xgboost_direct", "exponential"),
            ("xgboost_hybrid", "exponential"),
            *(
                (primary, baseline)
                for baseline in ("persistence", "trailing3", "hyperbolic")
            ),
        ]
        pivot = rows(con, f"""
            SELECT api_number, origin_month, target_start_month,
                   max(actual_oil_bbl) AS actual_oil_bbl,
                   {', '.join(
                       f"max(forecast_oil_bbl) FILTER (WHERE model = '{name}') "
                       f"AS {name}" for name in MODEL_NAMES
                   )}
            FROM comparison WHERE horizon_months = {horizon}
            GROUP BY 1, 2, 3 ORDER BY api_number, origin_month
        """)
        if not pivot:
            raise ValueError(f"No held-out paired origins for {horizon}")
        well = np.array([item["api_number"] for item in pivot])
        month = np.array([item["target_start_month"] for item in pivot])
        delta = np.column_stack([
            np.array([
                abs(item[base] - item["actual_oil_bbl"])
                - abs(item[model] - item["actual_oil_bbl"])
                for item in pivot
            ], dtype=float)
            for model, base in comparisons
        ])
        names = [f"{model}_vs_{base}" for model, base in comparisons]
        result.extend(bootstrap_paired_improvement(
            well, month, delta, names, horizon,
        ))
    return result


def create_views(con: duckdb.DuckDBPyConnection, output: Path) -> None:
    """Validate the fixed ten-model test comparison before aggregating."""
    con.from_parquet(str(output / "test_baseline_predictions.parquet")).create_view(
        "baseline"
    )
    con.from_parquet(str(output / "test_ml_predictions.parquet")).create_view(
        "ml"
    )
    con.execute("""
        CREATE VIEW comparison AS
        SELECT api_number, origin_month, target_start_month,
               target_end_month, horizon_months, target_split,
               first_year AS vintage, observed_age_months AS age_months,
               origin_oil_bbl, actual_oil_bbl, forecast_oil_bbl, model
        FROM baseline
        UNION ALL
        SELECT api_number, origin_month, target_start_month,
               target_end_month, horizon_months, target_split,
               vintage, age_months, origin_oil_bbl, actual_oil_bbl,
               forecast_oil_bbl, model
        FROM ml
    """)
    invalid = con.execute("""
        SELECT count(*) FROM comparison
        WHERE target_split IS DISTINCT FROM 'test'
           OR actual_oil_bbl IS NULL OR actual_oil_bbl < 0
           OR forecast_oil_bbl IS NULL OR forecast_oil_bbl < 0
           OR NOT isfinite(forecast_oil_bbl)
           OR target_start_month < DATE '2024-01-01'
           OR target_end_month > DATE '2025-12-01'
           OR target_end_month <> (target_start_month +
                 (horizon_months - 1) * INTERVAL '1 month')::DATE
    """).fetchone()[0]
    if invalid:
        raise ValueError(f"Invalid held-out forecast rows: {invalid}")
    unequal = con.execute("""
        SELECT count(*) FROM (
            SELECT api_number, origin_month, horizon_months,
                   count(*) AS n, count(DISTINCT model) AS models,
                   count(DISTINCT target_start_month) AS starts,
                   min(actual_oil_bbl) AS low_actual,
                   max(actual_oil_bbl) AS high_actual
            FROM comparison GROUP BY ALL
            HAVING n <> 6 OR models <> 6 OR starts <> 1
               OR low_actual <> high_actual
        )
    """).fetchone()[0]
    if unequal:
        raise ValueError(f"Models have unequal held-out origins: {unequal}")
    # Ensure the comparison covers every complete gold test label, not a subset.
    gold_labels = str((GOLD / "labels.parquet").resolve()).replace("'", "''")
    missing = con.execute(f"""
        SELECT count(*) FROM (
            SELECT api_number, origin_month, horizon_months
            FROM read_parquet('{gold_labels}')
            WHERE target_split = 'test' AND target_complete
            EXCEPT
            SELECT api_number, origin_month, horizon_months
            FROM comparison
        )
    """).fetchone()[0]
    if missing:
        raise ValueError(f"Complete test labels without forecasts: {missing}")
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
        SELECT horizon_months, model, segment_type, segment, count(*) AS n,
               count(DISTINCT api_number) AS wells,
               avg(abs(error_bbl)) AS mae_bbl,
               sqrt(avg(error_bbl * error_bbl)) AS rmse_bbl,
               100 * sum(abs(error_bbl)) / nullif(sum(actual_oil_bbl), 0)
                   AS wape_pct,
               100 * sum(error_bbl) / nullif(sum(actual_oil_bbl), 0)
                   AS signed_bias_pct,
               avg(error_bbl) AS mean_signed_error_bbl
        FROM segments GROUP BY 1, 2, 3, 4
    """)
    con.execute("""
        CREATE VIEW portfolio_monthly AS
        SELECT horizon_months, model, target_start_month,
               count(*) AS origins,
               sum(actual_oil_bbl) AS actual_oil_bbl,
               sum(forecast_oil_bbl) AS forecast_oil_bbl,
               sum(error_bbl) AS error_bbl
        FROM scored GROUP BY 1, 2, 3
    """)
    con.execute("""
        CREATE VIEW portfolio_summary AS
        SELECT horizon_months, model,
               count(*) AS target_start_months,
               sum(origins) AS origin_forecasts,
               avg(abs(error_bbl)) AS mean_abs_portfolio_error_bbl,
               100 * sum(abs(error_bbl)) / nullif(sum(actual_oil_bbl), 0)
                   AS portfolio_wape_pct,
               100 * sum(error_bbl) / nullif(sum(actual_oil_bbl), 0)
                   AS portfolio_signed_bias_pct
        FROM portfolio_monthly GROUP BY 1, 2
    """)
    con.execute("""
        CREATE VIEW relative_reduction AS
        SELECT m.horizon_months, m.model, m.n,
               100 * (1 - m.mae_bbl / e.mae_bbl) AS mae_reduction_pct,
               100 * (1 - m.rmse_bbl / e.rmse_bbl) AS rmse_reduction_pct,
               100 * (1 - m.wape_pct / e.wape_pct) AS wape_reduction_pct,
               100 * (1 - p.portfolio_wape_pct / ep.portfolio_wape_pct)
                   AS portfolio_wape_reduction_pct
        FROM metrics m JOIN metrics e
          ON m.horizon_months = e.horizon_months
         AND e.model = 'exponential' AND e.segment_type = 'overall'
        JOIN portfolio_summary p
          ON m.horizon_months = p.horizon_months AND m.model = p.model
        JOIN portfolio_summary ep
          ON m.horizon_months = ep.horizon_months
         AND ep.model = 'exponential'
        WHERE m.segment_type = 'overall'
    """)
    con.execute(f"""
        CREATE VIEW coverage AS
        SELECT horizon_months, count(*) AS candidate_origins,
               count(DISTINCT api_number) AS candidate_wells,
               count(*) FILTER (WHERE target_complete) AS complete_origins,
               count(DISTINCT api_number) FILTER (WHERE target_complete)
                   AS complete_wells,
               count(*) FILTER (WHERE missing_target_months > 0)
                   AS missing_window_origins,
               count(*) FILTER (WHERE invalid_target_months > 0)
                   AS invalid_window_origins,
               100.0 * count(*) FILTER (WHERE target_complete)
                   / count(*) AS complete_pct
        FROM read_parquet('{gold_labels}')
        WHERE target_split = 'test' GROUP BY 1
    """)


def representative_cases(con: duckdb.DuckDBPyConnection) -> list[dict]:
    """Choose p10/p90 well WAPE examples using the locked selection rule."""
    chosen = SELECTED["3"]
    candidates = rows(con, f"""
        SELECT api_number, count(*) AS origins,
               sum(actual_oil_bbl) AS actual_bbl,
               sum(abs(error_bbl)) / nullif(sum(actual_oil_bbl), 0)
                   AS well_wape
        FROM scored WHERE horizon_months = 3 AND model = '{chosen}'
        GROUP BY api_number HAVING origins >= 6 AND actual_bbl > 0
        ORDER BY well_wape, hash(api_number)
    """)
    if len(candidates) < 10:
        raise ValueError("Too few candidate wells for case selection")
    result = []
    for case, percentile in (("successful_p10", 0.10),
                             ("unsuccessful_p90", 0.90)):
        chosen = candidates[round((len(candidates) - 1) * percentile)]
        result.append({"case": case, **chosen,
                       "well_wape_pct": 100 * chosen["well_wape"]})
    return result


def _style() -> None:
    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 9,
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.titleweight": "bold", "axes.labelcolor": "#202B3A",
        "text.color": "#202B3A", "axes.edgecolor": "#667085",
        "grid.color": "#DDE2E7", "figure.facecolor": "white",
        "savefig.facecolor": "white", "svg.fonttype": "none",
    })


def _save(fig: plt.Figure, figures: Path, stem: str) -> list[Path]:
    figures.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    svg = figures / f"{stem}.svg"
    png = figures / f"{stem}.png"
    fig.savefig(svg, bbox_inches="tight")
    fig.savefig(png, dpi=300, bbox_inches="tight")
    plt.close(fig)
    return [svg, png]


def make_figures(
    con: duckdb.DuckDBPyConnection, ci: list[dict],
    cases: list[dict], figures: Path,
) -> list[Path]:
    _style()
    artifacts = []
    main = rows(con, """
        SELECT horizon_months, model, mae_bbl, wape_pct, n
        FROM metrics WHERE segment_type = 'overall'
    """)
    by_key = {(item["horizon_months"], item["model"]): item for item in main}
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 3.7))
    x = np.arange(3)
    for offset, model in ((-0.25, "exponential"), (0.0, "xgboost_direct"),
                          (0.25, "xgboost_hybrid")):
        values = [by_key[(h, model)]["mae_bbl"] / 1000 for h in (3, 6, 12)]
        axes[0].bar(x + offset, values, 0.23, color=COLORS[model],
                    label=model.replace("xgboost_", "XGBoost "))
        wape = [by_key[(h, model)]["wape_pct"] for h in (3, 6, 12)]
        axes[1].bar(x + offset, wape, 0.23, color=COLORS[model])
    for ax, title, ylabel in ((axes[0], "Well-origin MAE", "Thousand bbl"),
                              (axes[1], "Well-origin WAPE", "Percent")):
        ax.set_xticks(x, ["3 months", "6 months", "12 months"])
        ax.set_title(title)
        ax.set_ylabel(ylabel)
        ax.grid(axis="y", alpha=0.5)
        ax.set_axisbelow(True)
    axes[0].legend(frameon=False, fontsize=8)
    fig.suptitle("Held-out 2024–2025 forecast error", fontweight="bold")
    artifacts += _save(fig, figures, "test_overall_accuracy")

    fig, axes = plt.subplots(1, 3, figsize=(12, 3.6))
    for ax, horizon in zip(axes, (3, 6, 12), strict=True):
        selected = SELECTED[str(horizon)]
        data = rows(con, f"""
            SELECT target_start_month, model, actual_oil_bbl,
                   forecast_oil_bbl, origins
            FROM portfolio_monthly WHERE horizon_months = {horizon}
              AND model IN ('exponential', '{selected}')
            ORDER BY target_start_month, model
        """)
        actual = [r for r in data if r["model"] == "exponential"]
        ax.plot([r["target_start_month"] for r in actual],
                [r["actual_oil_bbl"] / 1e6 for r in actual],
                color=COLORS["actual"], lw=2, label="Actual")
        for model in ("exponential", selected):
            subset = [r for r in data if r["model"] == model]
            ax.plot([r["target_start_month"] for r in subset],
                    [r["forecast_oil_bbl"] / 1e6 for r in subset],
                    color=COLORS[model], lw=1.7,
                    label=model.replace("xgboost_", "XGBoost "))
        ax.set_title(f"{horizon} months (n={by_key[(horizon, selected)]['n']:,})")
        ax.tick_params(axis="x", labelrotation=45, labelsize=7)
        ax.grid(axis="y", alpha=0.5)
    axes[0].set_ylabel("Portfolio cumulative oil (million bbl)")
    axes[2].legend(frameon=False, fontsize=8)
    fig.suptitle("Portfolio forecast by first target month", fontweight="bold")
    artifacts += _save(fig, figures, "test_portfolio")

    fig, ax = plt.subplots(figsize=(7.2, 3.9))
    primary_ci = [
        row for row in ci
        if row["comparison"] ==
        f"{SELECTED[str(row['horizon_months'])]}_vs_exponential"
    ]
    primary_ci.sort(key=lambda row: row["horizon_months"])
    for index, item in enumerate(primary_ci):
        estimate = item["mean_improvement_bbl"] / 1000
        low = item["ci_low_bbl"] / 1000
        high = item["ci_high_bbl"] / 1000
        ax.errorbar(estimate, index, xerr=[[estimate - low], [high - estimate]],
                    fmt="o", capsize=4, color=COLORS[
                        SELECTED[str(item["horizon_months"])]
                    ], lw=1.7)
    ax.axvline(0, color="#667085", lw=1)
    ax.set_yticks(range(3), [f"{h} months" for h in (3, 6, 12)])
    ax.set_xlabel("Mean paired absolute-error improvement vs exponential\n"
                  "(thousand bbl per origin; 95% bootstrap CI)")
    ax.set_title("Preselected model improvement")
    ax.grid(axis="x", alpha=0.5)
    artifacts += _save(fig, figures, "test_paired_improvement_ci")

    fig, axes = plt.subplots(1, 3, figsize=(11.5, 3.5))
    for ax, horizon in zip(axes, (3, 6, 12), strict=True):
        selected = SELECTED[str(horizon)]
        series = rows(con, f"""
            SELECT segment, model, mae_bbl, n FROM metrics
            WHERE horizon_months = {horizon} AND segment_type = 'age'
              AND model IN ('exponential', '{selected}')
        """)
        labels = ["00-05", "06-11", "12-23", "24-35", "36+"]
        for model in ("exponential", selected):
            lookup = {r["segment"]: r for r in series if r["model"] == model}
            ax.plot(labels, [lookup[label]["mae_bbl"] / 1000 for label in labels],
                    marker="o", lw=1.7, color=COLORS[model],
                    label=model.replace("xgboost_", "XGBoost "))
        ax.set_title(f"{horizon} months")
        ax.set_xlabel("Observed well age (months)")
        ax.tick_params(axis="x", labelrotation=40, labelsize=7)
        ax.grid(axis="y", alpha=0.5)
    axes[0].set_ylabel("MAE (thousand bbl)")
    axes[2].legend(frameon=False, fontsize=8)
    fig.suptitle("Held-out error by observed well age", fontweight="bold")
    artifacts += _save(fig, figures, "test_age_accuracy")

    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8), sharey=False)
    for ax, case in zip(axes, cases, strict=True):
        api = case["api_number"].replace("'", "''")
        data = rows(con, f"""
            SELECT target_start_month, model, actual_oil_bbl,
                   forecast_oil_bbl FROM comparison
            WHERE api_number = '{api}' AND horizon_months = 3
              AND model IN ('exponential', '{SELECTED['3']}')
            ORDER BY target_start_month, model
        """)
        actual = [r for r in data if r["model"] == "exponential"]
        ax.plot([r["target_start_month"] for r in actual],
                [r["actual_oil_bbl"] / 1000 for r in actual],
                color=COLORS["actual"], label="Actual", lw=2)
        for model in ("exponential", SELECTED["3"]):
            subset = [r for r in data if r["model"] == model]
            ax.plot([r["target_start_month"] for r in subset],
                    [r["forecast_oil_bbl"] / 1000 for r in subset],
                    color=COLORS[model], lw=1.7,
                    label=model.replace("xgboost_", "XGBoost "))
        ax.set_title(f"{case['case'].replace('_', ' ').title()} "
                     f"(well WAPE {case['well_wape_pct']:.1f}%)")
        ax.tick_params(axis="x", labelrotation=45, labelsize=7)
        ax.grid(axis="y", alpha=0.5)
    axes[0].set_ylabel("3-month cumulative oil (thousand bbl)")
    axes[1].legend(frameon=False, fontsize=8)
    fig.suptitle("Prespecified p10 / p90 well-level examples", fontweight="bold")
    artifacts += _save(fig, figures, "test_representative_cases")
    return artifacts


def evaluate(
    lock_path: Path = LOCK, output: Path = OUTPUT,
    report: Path = REPORT, figures: Path = FIGURES,
) -> dict:
    """Evaluate only after verifying the pre-outcome lock and scored hashes."""
    lock = verify_lock(lock_path)
    scored_manifest = json.loads((output / "manifest.json").read_text())
    if scored_manifest["lock_sha256"] != file_hash(lock_path):
        raise ValueError("Scores were produced under a different lock")
    for name, expected in scored_manifest["output_hashes"].items():
        if file_hash(output / f"{name}.parquet") != expected:
            raise ValueError(f"Scored output changed: {name}")
    con = duckdb.connect()
    con.execute("SET memory_limit = '2GB'")
    create_views(con, output)
    ordering = {
        "coverage": "horizon_months",
        "metrics": "horizon_months, model, segment_type, segment",
        "portfolio_monthly": "horizon_months, model, target_start_month",
        "portfolio_summary": "horizon_months, model",
        "relative_reduction": "horizon_months, model",
    }
    for name, order in ordering.items():
        write_parquet(con, f"SELECT * FROM {name} ORDER BY {order}",
                      output / f"{name}.parquet")
    ci = paired_intervals(con)
    pq.write_table(pa.Table.from_pylist(ci), output / "paired_intervals.parquet",
                   compression="zstd")
    cases = representative_cases(con)
    pq.write_table(pa.Table.from_pylist(cases), output / "representative_cases.parquet",
                   compression="zstd")
    figure_paths = make_figures(con, ci, cases, figures)
    overall = rows(con, """
        SELECT horizon_months AS horizon, model, n, wells,
               round(mae_bbl, 1) AS mae_bbl,
               round(rmse_bbl, 1) AS rmse_bbl,
               round(wape_pct, 1) AS wape_pct,
               round(signed_bias_pct, 1) AS signed_bias_pct
        FROM metrics WHERE segment_type = 'overall'
        ORDER BY horizon, model
    """)
    primary = [
        {"preselected": "yes", **row}
        for row in overall if row["model"] == SELECTED[str(row["horizon"])]
    ]
    baseline = [
        row for row in overall if row["model"] != SELECTED[str(row["horizon"])]
    ]
    reductions = rows(con, """
        SELECT horizon_months AS horizon, model,
               round(mae_reduction_pct, 1) AS mae_reduction_pct,
               round(rmse_reduction_pct, 1) AS rmse_reduction_pct,
               round(wape_reduction_pct, 1) AS wape_reduction_pct,
               round(portfolio_wape_reduction_pct, 1)
                   AS portfolio_wape_reduction_pct
        FROM relative_reduction
        WHERE model IN ('xgboost_direct', 'xgboost_hybrid')
        ORDER BY horizon, model
    """)
    coverage = rows(con, """
        SELECT horizon_months AS horizon, candidate_origins,
               complete_origins, candidate_wells, complete_wells,
               missing_window_origins, invalid_window_origins,
               round(complete_pct, 2) AS complete_pct
        FROM coverage ORDER BY horizon
    """)
    portfolio = rows(con, """
        SELECT horizon_months AS horizon, model, target_start_months,
               round(portfolio_wape_pct, 1) AS portfolio_wape_pct,
               round(portfolio_signed_bias_pct, 1) AS portfolio_bias_pct
        FROM portfolio_summary ORDER BY horizon, model
    """)
    age = rows(con, """
        SELECT horizon_months AS horizon, segment AS age_months, model, n,
               round(mae_bbl, 1) AS mae_bbl,
               round(wape_pct, 1) AS wape_pct
        FROM metrics WHERE segment_type = 'age'
          AND (model = 'exponential' OR
               (horizon_months IN (3,6) AND model = 'xgboost_direct') OR
               (horizon_months = 12 AND model = 'xgboost_hybrid'))
        ORDER BY horizon, age_months, model
    """)
    vintage = rows(con, """
        SELECT horizon_months AS horizon, segment AS vintage, model, n,
               round(mae_bbl, 1) AS mae_bbl,
               round(wape_pct, 1) AS wape_pct
        FROM metrics WHERE segment_type = 'first_observed_year'
          AND ((horizon_months IN (3,6) AND model = 'xgboost_direct') OR
               (horizon_months = 12 AND model = 'xgboost_hybrid'))
        ORDER BY horizon, vintage
    """)
    volume = rows(con, """
        SELECT horizon_months AS horizon, segment AS origin_oil_bbl,
               model, n, round(mae_bbl, 1) AS mae_bbl,
               round(wape_pct, 1) AS wape_pct
        FROM metrics WHERE segment_type = 'origin_oil_bbl'
          AND ((horizon_months IN (3,6) AND model = 'xgboost_direct') OR
               (horizon_months = 12 AND model = 'xgboost_hybrid'))
        ORDER BY horizon, origin_oil_bbl
    """)
    validation = _validation_metrics()
    report.parent.mkdir(parents=True, exist_ok=True)
    content = build_report(
        lock, coverage, primary, baseline, reductions, portfolio, ci,
        age, vintage, volume, validation, cases, figure_paths, report.parent,
    )
    report.write_text(content)
    scored_manifest["evaluation_hashes"] = {
        name: file_hash(output / f"{name}.parquet")
        for name in (*ordering, "paired_intervals", "representative_cases")
    }
    (output / "manifest.json").write_text(
        json.dumps(scored_manifest, indent=2, sort_keys=True) + "\n"
    )
    con.close()
    return {"test_origins_by_horizon": {
        row["horizon"]: row["complete_origins"] for row in coverage
    }, "figures": [str(path) for path in figure_paths]}


def _validation_metrics() -> list[dict]:
    con = duckdb.connect()
    path = ML / "metrics.parquet"
    result = rows(con, f"""
        SELECT horizon_months AS horizon, model, n,
               round(mae_bbl, 1) AS mae_bbl,
               round(rmse_bbl, 1) AS rmse_bbl,
               round(wape_pct, 1) AS wape_pct,
               round(signed_bias_pct, 1) AS signed_bias_pct
        FROM read_parquet('{str(path.resolve()).replace("'", "''")}')
        WHERE target_split = 'validation' AND segment_type = 'overall'
        ORDER BY horizon, model
    """)
    con.close()
    return result


def build_report(
    lock: dict, coverage: list[dict], primary: list[dict],
    other: list[dict], reductions: list[dict], portfolio: list[dict],
    ci: list[dict], age: list[dict], vintage: list[dict],
    volume: list[dict], validation: list[dict], cases: list[dict],
    figures: list[Path], report_dir: Path,
) -> str:
    """Render the frozen preselection first, then the complete comparison."""
    primary_ci = [
        {"horizon": row["horizon_months"], "comparison": row["comparison"],
         "n": row["origins"], "wells": row["wells"],
         "mean_improvement_bbl": round(row["mean_improvement_bbl"], 1),
         "ci_low_bbl": round(row["ci_low_bbl"], 1),
         "ci_high_bbl": round(row["ci_high_bbl"], 1),
         "target_start_months": row["target_start_months"]}
        for row in ci if row["comparison"] ==
        f"{SELECTED[str(row['horizon_months'])]}_vs_exponential"
    ]
    val_test = []
    validation_lookup = {(r["horizon"], r["model"]): r for r in validation}
    for test in primary:
        val = validation_lookup[(test["horizon"], test["model"])]
        val_test.append({
            "horizon": test["horizon"], "model": test["model"],
            "validation_n": val["n"], "test_n": test["n"],
            "validation_mae_bbl": val["mae_bbl"],
            "test_mae_bbl": test["mae_bbl"],
            "validation_wape_pct": val["wape_pct"],
            "test_wape_pct": test["wape_pct"],
        })
    links = [
        f"- [{path.stem} SVG]({path.relative_to(report_dir)}) "
        f"([300 dpi PNG]({path.with_suffix('.png').relative_to(report_dir)}))"
        for path in figures if path.suffix == ".svg"
    ]
    text = f"""# Final held-out Bakken forecasting evaluation

## Frozen protocol and scope

The [evaluation lock](final_evaluation_lock.json) was written at **{lock['locked_utc']}**, before any 2024–2025 test outcome was scored. It records hashes for all 128 raw workbooks, 128 silver files, gold and baseline artifacts, six trained XGBoost model JSON files, preprocessing definitions, source code, selection rules, metrics, and uncertainty settings. The score and evaluation commands verify this lock before reading test labels. No model was tuned, refitted, or selected using test performance.

The primary models were fixed from validation: **direct XGBoost at 3 and 6 months; hybrid XGBoost at 12 months**. All six trained XGBoost horizon/approach combinations and the four baseline methods are included below on identical complete test origins within each horizon. A forecast origin is a valid Oil-sheet `BAKKEN` record in the gold population. The full target window must be observed, valid, and contained in the 2024–2025 test split; missing months are not imputed and reported zero months count as observed. Exact duplicate source rows were collapsed only in the analysis population, and conflicting keys were quarantined upstream.

## Primary held-out results

MAE and RMSE are cumulative barrels. WAPE is `100 × Σ|forecast − actual| / Σ actual`; signed bias is `100 × Σ(forecast − actual) / Σ actual`, with positive values indicating overforecast. The locked primary results are:

"""
    text += _table(primary, ["horizon", "model", "n", "wells", "mae_bbl",
                             "rmse_bbl", "wape_pct", "signed_bias_pct"])
    text += """

## Eligibility coverage and selection bias

"""
    text += _table(coverage, [
        "horizon", "candidate_origins", "complete_origins",
        "complete_pct", "candidate_wells", "complete_wells",
        "missing_window_origins", "invalid_window_origins",
    ])
    text += """

Coverage is conditional on the earlier gold population: 4,322 wells and 286,206 valid observed Bakken origins. Its inception-like rules exclude wells first observed before 2016, wells without positive first observed oil and days, and wells with an earlier Oil-sheet pool record. Thus this is an existing-well, first-*observed* cohort, not a verified first-ever production cohort. Complete target windows further select continuously valid reporters and can underrepresent shut-ins, pool transitions, and reporting disruptions. Test horizons have different origin months and cohort mixes. Repeated origins for the same well are not independent.

## All methods on identical origins

The table includes the five other methods for each horizon. The primary rows above and these rows share exactly the same API–origin–horizon keys and actual oil values.

"""
    text += _table(other, ["horizon", "model", "n", "wells", "mae_bbl",
                           "rmse_bbl", "wape_pct", "signed_bias_pct"])
    text += """

## Relative error reductions versus exponential decline

Positive values represent reduced error. Each denominator is computed on identical test origins. Portfolio WAPE reduction uses absolute errors after aggregation by first target month.

"""
    text += _table([r for r in reductions if r["model"].startswith("xgboost")], [
        "horizon", "model", "mae_reduction_pct", "rmse_reduction_pct",
        "wape_reduction_pct", "portfolio_wape_reduction_pct",
    ])
    text += """

## Paired uncertainty

The estimand is the **per-origin improvement in absolute error**: comparator absolute error minus XGBoost absolute error. Positive values favor XGBoost. A paired two-way bootstrap resamples wells with replacement, keeping each well's complete repeated-origin history together, and resamples contiguous circular blocks of first target months. Block length is `min(horizon, max(2, floor(T/2)))` for the `T` observed target-start months. The same sampled weights apply to both forecasts in each pair. The lock fixes 1,000 draws and seed 20261230. The intervals quantify sampling variation under that resampling scheme; they do not correct historical data revisions or remove selection bias. The 12-month test has few independent calendar blocks, so its time uncertainty is especially approximate.

"""
    text += _table(primary_ci, [
        "horizon", "comparison", "n", "wells", "target_start_months",
        "mean_improvement_bbl", "ci_low_bbl", "ci_high_bbl",
    ])
    text += """

The [paired interval dataset](../data/processed/final_evaluation/paired_intervals.parquet) also includes direct and hybrid versus exponential for every horizon and each preselected model versus persistence, trailing average, and hyperbolic decline.

## Portfolio forecasting

For each first target month, oil is summed over the same eligible wells before error is calculated. Portfolio WAPE is `100 × Σ|monthly portfolio forecast − monthly portfolio actual| / Σ monthly portfolio actual`. Target windows overlap, so this is a forecast-origin portfolio series, not non-overlapping produced barrels.

"""
    text += _table(portfolio, ["horizon", "model", "target_start_months",
                               "portfolio_wape_pct", "portfolio_bias_pct"])
    text += """

## Performance by observed age, vintage, and origin volume

These are descriptive segments with sample sizes; they do not establish causal operator or cohort effects. The full [metrics dataset](../data/processed/final_evaluation/metrics.parquet) contains MAE, RMSE, WAPE, and signed bias for every method in every segment.

### Observed well age

"""
    text += _table(age, ["horizon", "age_months", "model", "n", "mae_bbl",
                         "wape_pct"])
    text += "\n\n### First-observed production year\n\n"
    text += _table(vintage, ["horizon", "vintage", "model", "n", "mae_bbl",
                             "wape_pct"])
    text += "\n\n### Origin-month oil volume\n\n"
    text += _table(volume, ["horizon", "origin_oil_bbl", "model", "n",
                            "mae_bbl", "wape_pct"])
    text += """

## Validation to test generalization

Validation scores were used for hyperparameter and stopping-iteration selection, so they are optimistic development estimates. The table compares each fixed primary model on validation and untouched test origins. The cohorts, target-start months, and sample sizes differ; a change is not solely a model effect.

"""
    text += _table(val_test, [
        "horizon", "model", "validation_n", "test_n",
        "validation_mae_bbl", "test_mae_bbl",
        "validation_wape_pct", "test_wape_pct",
    ])
    text += """

## Representative successful and unsuccessful forecasts

The locked case rule selects the 10th and 90th percentiles of **well-level 3-month WAPE**, among wells with at least six complete test origins and positive total actual oil. These are illustrative quantiles, not the best and worst observed wells. The choice was declared before test scoring.

"""
    text += _table(cases, ["case", "api_number", "origins", "actual_bbl",
                           "well_wape_pct"])
    text += """

## Figures and data limitations

"""
    text += "\n".join(links)
    text += """

Each figure has vector SVG and 300 dpi PNG versions. The gold layer assumes a fixed **45-day reporting delay** from origin month-end and targets the first full subsequent month. Actual DMR release dates can vary. Historical workbooks may contain revisions made after the assumed forecast issue date; archived vintages are unavailable, so point-in-time values cannot be certified. Future production interruptions and reporting status are not model inputs. Raw, silver, gold, baseline, and trained XGBoost artifacts remain byte-for-byte unchanged.

Reproduce with `python -m bakken_production.final_forecasting freeze`, then `python -m bakken_production.final_forecasting score`, then `python -m bakken_production.final_evaluation`. Saved test forecasts, fitted baseline parameters, coverage, segmented metrics, portfolio series, paired intervals, case selections, figures, and hashes are under `data/processed/final_evaluation/` and `reports/figures/final_evaluation/`.
"""
    return text


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lock", type=Path, default=LOCK)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--report", type=Path, default=REPORT)
    parser.add_argument("--figures", type=Path, default=FIGURES)
    args = parser.parse_args()
    print(evaluate(args.lock, args.output, args.report, args.figures))


if __name__ == "__main__":
    main()
