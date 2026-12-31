"""Replot frozen held-out figures as readable vector artwork for the paper."""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import polars as pl
from matplotlib import dates as mdates

ROOT = Path(__file__).resolve().parents[2]
FINAL = ROOT / "data/processed/final_evaluation"
DEST = Path(__file__).resolve().parent / "figures"
SELECTED = {3: "xgboost_direct", 6: "xgboost_direct", 12: "xgboost_hybrid"}
COLORS = {
    "exponential": "#B1744E",
    "xgboost_direct": "#176281",
    "xgboost_hybrid": "#39826E",
    "actual": "#2B3B4A",
}
LABELS = {
    "exponential": "Exponential decline",
    "xgboost_direct": "Direct XGBoost",
    "xgboost_hybrid": "Hybrid XGBoost",
}


def style() -> None:
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 10,
            "axes.titlesize": 11,
            "axes.labelsize": 10,
            "xtick.labelsize": 9,
            "ytick.labelsize": 9,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.edgecolor": "#72838C",
            "grid.color": "#DDE5E9",
            "figure.facecolor": "white",
        }
    )


def save(fig: plt.Figure, stem: str) -> None:
    DEST.mkdir(parents=True, exist_ok=True)
    fig.savefig(
        DEST / f"{stem}.pdf",
        bbox_inches="tight",
        metadata={"Creator": "Badlands Analytics; frozen final_evaluation Parquet"},
    )
    plt.close(fig)


def overall_accuracy(metrics: pl.DataFrame) -> None:
    rows = metrics.filter(pl.col("segment_type") == "overall").to_dicts()
    lookup = {(r["horizon_months"], r["model"]): r for r in rows}
    fig, axes = plt.subplots(1, 2, figsize=(7.45, 3.15), layout="constrained")
    horizons = (3, 6, 12)
    x = np.arange(3)
    for offset, model in (
        (-0.25, "exponential"),
        (0.0, "xgboost_direct"),
        (0.25, "xgboost_hybrid"),
    ):
        for ax, field, scale in (
            (axes[0], "mae_bbl", 1000),
            (axes[1], "wape_pct", 1),
        ):
            bars = ax.bar(
                x + offset,
                [lookup[h, model][field] / scale for h in horizons],
                width=0.23,
                color=COLORS[model],
                label=LABELS[model],
            )
            for h, bar in zip(horizons, bars, strict=True):
                if SELECTED[h] == model:
                    bar.set_edgecolor("#142C3A")
                    bar.set_linewidth(1.8)
    axes[0].set(title="Well-origin MAE", ylabel="Thousand bbl per origin")
    axes[1].set(title="Well-origin WAPE", ylabel="Percent")
    for ax in axes:
        ax.set_xticks(x, ["3 mo", "6 mo", "12 mo"])
        ax.grid(axis="y", linewidth=0.7)
        ax.set_axisbelow(True)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(
        handles[:3],
        labels[:3],
        loc="upper center",
        ncol=3,
        frameon=False,
        bbox_to_anchor=(0.5, 1.16),
        fontsize=9,
    )
    save(fig, "overall_accuracy_review")


def paired_ci(intervals: pl.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(7.1, 2.95), layout="constrained")
    chosen = [
        intervals.filter(
            (pl.col("horizon_months") == h)
            & (pl.col("comparison") == f"{SELECTED[h]}_vs_exponential")
        ).row(0, named=True)
        for h in (3, 6, 12)
    ]
    for y, (h, r) in enumerate(zip((3, 6, 12), chosen, strict=True)):
        mean = r["mean_improvement_bbl"] / 1000
        low = r["ci_low_bbl"] / 1000
        high = r["ci_high_bbl"] / 1000
        ax.errorbar(
            mean,
            y,
            xerr=[[mean - low], [high - mean]],
            fmt="o",
            capsize=4,
            linewidth=1.7,
            color=COLORS[SELECTED[h]],
        )
    ax.set_yticks(range(3), ["3 mo · direct", "6 mo · direct", "12 mo · hybrid"])
    ax.set(xlabel="Mean paired absolute-error improvement (thousand bbl/origin)")
    ax.axvline(0, color="#73838B", linewidth=0.8)
    ax.grid(axis="x", linewidth=0.7)
    ax.set_axisbelow(True)
    ax.invert_yaxis()
    save(fig, "paired_improvement_review")


def portfolio_volumes(portfolio: pl.DataFrame) -> None:
    fig, axes = plt.subplots(3, 1, figsize=(7.25, 5.1), layout="constrained")
    for ax, h in zip(axes, (3, 6, 12), strict=True):
        selected = SELECTED[h]
        actual_rows = portfolio.filter(
            (pl.col("horizon_months") == h) & (pl.col("model") == "exponential")
        ).sort("target_start_month")
        ax.plot(
            actual_rows["target_start_month"].to_list(),
            (actual_rows["actual_oil_bbl"] / 1e6).to_list(),
            color=COLORS["actual"],
            linewidth=2.0,
            label="Actual",
        )
        for model in ("exponential", selected):
            rows = portfolio.filter(
                (pl.col("horizon_months") == h) & (pl.col("model") == model)
            ).sort("target_start_month")
            ax.plot(
                rows["target_start_month"].to_list(),
                (rows["forecast_oil_bbl"] / 1e6).to_list(),
                linewidth=1.8,
                color=COLORS[model],
                label=LABELS[model],
            )
        ax.set_title(f"{h} months · {LABELS[selected]}", loc="left", fontweight="bold")
        ax.set_ylabel("Million bbl")
        ax.grid(axis="y", linewidth=0.7)
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))
        ax.tick_params(axis="x", rotation=0)
        ax.set_axisbelow(True)
    axes[-1].set_xlabel("First target month")
    handles = [*axes[0].lines, axes[2].lines[2]]
    labels = [
        "Actual",
        LABELS["exponential"],
        LABELS["xgboost_direct"],
        LABELS["xgboost_hybrid"],
    ]
    fig.legend(
        handles,
        labels,
        loc="upper center",
        ncol=4,
        frameon=False,
        bbox_to_anchor=(0.5, 1.07),
        fontsize=9,
    )
    save(fig, "portfolio_volumes_review")


def age_accuracy(metrics: pl.DataFrame) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(7.4, 2.95), layout="constrained")
    ages = ["00-05", "06-11", "12-23", "24-35", "36+"]
    for ax, h in zip(axes, (3, 6, 12), strict=True):
        selected = SELECTED[h]
        for model in ("exponential", selected):
            rows = metrics.filter(
                (pl.col("horizon_months") == h)
                & (pl.col("model") == model)
                & (pl.col("segment_type") == "age")
            )
            by_age = {r["segment"]: r["mae_bbl"] / 1000 for r in rows.to_dicts()}
            ax.plot(
                range(len(ages)),
                [by_age[age] for age in ages],
                marker="o",
                linewidth=1.8,
                color=COLORS[model],
                label=LABELS[model],
            )
        ax.set_title(f"{h} mo · {selected.replace('xgboost_', '').title()}")
        ax.set_xticks(range(len(ages)), ["0–5", "6–11", "12–23", "24–35", "36+"])
        ax.tick_params(axis="x", rotation=55, labelsize=8)
        ax.grid(axis="y", linewidth=0.7)
        ax.set_axisbelow(True)
    axes[0].set_ylabel("MAE (thousand bbl)")
    handles = [axes[0].lines[0], axes[0].lines[1], axes[2].lines[1]]
    fig.legend(
        handles,
        [LABELS["exponential"], LABELS["xgboost_direct"], LABELS["xgboost_hybrid"]],
        loc="upper center",
        ncol=3,
        frameon=False,
        bbox_to_anchor=(0.5, 1.18),
        fontsize=9,
    )
    save(fig, "age_accuracy_review")


def representative_cases(cases: pl.DataFrame) -> None:
    identifiers = cases.sort("case").select("api_number").to_series().to_list()
    ml = pl.read_parquet(FINAL / "test_ml_predictions.parquet").filter(
        (pl.col("horizon_months") == 3)
        & (pl.col("model") == "xgboost_direct")
        & pl.col("api_number").is_in(identifiers)
    )
    baseline = pl.read_parquet(FINAL / "test_baseline_predictions.parquet").filter(
        (pl.col("horizon_months") == 3)
        & (pl.col("model") == "exponential")
        & pl.col("api_number").is_in(identifiers)
    )
    fig, axes = plt.subplots(1, 2, figsize=(7.35, 3.25), layout="constrained")
    for ax, kind in zip(axes, ("successful_p10", "unsuccessful_p90"), strict=True):
        case = cases.filter(pl.col("case") == kind).row(0, named=True)
        api = case["api_number"]
        m = ml.filter(pl.col("api_number") == api).sort("target_start_month")
        b = baseline.filter(pl.col("api_number") == api).sort("target_start_month")
        if m.height != case["origins"] or b.height != case["origins"]:
            raise AssertionError("Representative case origin count changed")
        dates = m["target_start_month"].to_list()
        ax.plot(
            dates,
            (m["actual_oil_bbl"] / 1000).to_list(),
            color=COLORS["actual"],
            linewidth=2,
            label="Actual",
        )
        ax.plot(
            dates,
            (b["forecast_oil_bbl"] / 1000).to_list(),
            color=COLORS["exponential"],
            linewidth=1.8,
            label=LABELS["exponential"],
        )
        ax.plot(
            dates,
            (m["forecast_oil_bbl"] / 1000).to_list(),
            color=COLORS["xgboost_direct"],
            linewidth=1.8,
            label=LABELS["xgboost_direct"],
        )
        title = "Lower-error P10" if kind == "successful_p10" else "Higher-error P90"
        ax.set_title(f"{title} · WAPE {case['well_wape_pct']:.1f}%", loc="left")
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=6))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))
        ax.grid(axis="y", linewidth=0.7)
        ax.set_axisbelow(True)
    axes[0].set_ylabel("3-month cumulative oil (thousand bbl)")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="upper center",
        ncol=3,
        frameon=False,
        bbox_to_anchor=(0.5, 1.16),
        fontsize=9,
    )
    save(fig, "representative_cases_review")


def main() -> None:
    style()
    metrics = pl.read_parquet(FINAL / "metrics.parquet")
    overall_accuracy(metrics)
    paired_ci(pl.read_parquet(FINAL / "paired_intervals.parquet"))
    portfolio_volumes(pl.read_parquet(FINAL / "portfolio_monthly.parquet"))
    age_accuracy(metrics)
    representative_cases(pl.read_parquet(FINAL / "representative_cases.parquet"))
    print("Five publication figures generated from frozen evaluation artifacts.")


if __name__ == "__main__":
    main()
