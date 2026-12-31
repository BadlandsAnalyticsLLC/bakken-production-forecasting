"""Check the white paper's headline values against frozen evaluation Parquet."""

from __future__ import annotations

import csv
import hashlib
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "data" / "processed" / "final_evaluation"
HERE = Path(__file__).resolve().parent
PRIMARY = {
    3: ("xgboost_direct", 87288, 4222, 2334.2, 35.1),
    6: ("xgboost_direct", 74536, 4169, 4227.4, 44.3),
    12: ("xgboost_hybrid", 49675, 4035, 7598.5, 55.4),
}
LOCK_SHA256 = "fafc35c271c1ca2b28ccda4605403fc044e11b1a0523f6bbd8f4f8f166e14776"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    assert sha256(ROOT / "reports/final_evaluation_lock.json") == LOCK_SHA256
    metrics = pl.read_parquet(ARTIFACTS / "metrics.parquet")
    reductions = pl.read_parquet(ARTIFACTS / "relative_reduction.parquet")
    intervals = pl.read_parquet(ARTIFACTS / "paired_intervals.parquet")
    portfolios = pl.read_parquet(ARTIFACTS / "portfolio_summary.parquet")
    for horizon, (model, origins, wells, mae, reduction) in PRIMARY.items():
        metric = metrics.filter(
            (pl.col("horizon_months") == horizon)
            & (pl.col("model") == model)
            & (pl.col("segment_type") == "overall")
        ).row(0, named=True)
        relative = reductions.filter(
            (pl.col("horizon_months") == horizon) & (pl.col("model") == model)
        ).row(0, named=True)
        paired = intervals.filter(
            (pl.col("horizon_months") == horizon)
            & (pl.col("comparison") == f"{model}_vs_exponential")
        ).row(0, named=True)
        portfolio = portfolios.filter(
            (pl.col("horizon_months") == horizon) & (pl.col("model") == model)
        ).row(0, named=True)
        assert metric["n"] == origins and metric["wells"] == wells
        assert abs(metric["mae_bbl"] - mae) < 0.051
        assert abs(relative["mae_reduction_pct"] - reduction) < 0.051
        assert paired["ci_low_bbl"] > 0 and paired["ci_high_bbl"] > paired["ci_low_bbl"]
        assert (
            abs(metric["signed_bias_pct"] - {3: 6.7, 6: 8.5, 12: 7.9}[horizon]) < 0.051
        )
        assert (
            abs(portfolio["portfolio_wape_pct"] - {3: 7.0, 6: 8.5, 12: 7.9}[horizon])
            < 0.051
        )
        print(
            f"{horizon}m {model}: n={origins:,}, wells={wells:,}, "
            f"MAE={metric['mae_bbl']:.2f} bbl, "
            f"reduction={relative['mae_reduction_pct']:.2f}%, "
            f"paired CI=[{paired['ci_low_bbl']:.1f}, {paired['ci_high_bbl']:.1f}] bbl, "
            f"portfolio WAPE={portfolio['portfolio_wape_pct']:.2f}%"
        )
    original = ROOT / "reports" / "figures" / "final_evaluation"
    for copied in HERE.joinpath("figures").glob("test_*.png"):
        assert sha256(copied) == sha256(original / copied.name), copied.name
    print("Publication figure copies match project artifacts byte for byte.")
    with (HERE / "validation_timing_audit.csv").open(
        newline="", encoding="utf-8"
    ) as stream:
        audit = {int(row["horizon_months"]): row for row in csv.DictReader(stream)}
    for horizon, expected in {3: 76133, 6: 63425, 12: 38634}.items():
        row = audit[horizon]
        assert row["last_validation_label_available_date"] == "2024-02-14"
        assert row["earliest_test_issue_date"] == "2023-12-15"
        assert row["earliest_retained_issue_date"] == "2024-03-16"
        assert int(row["test_origins_after_cutoff"]) == expected
    print("Timing cutoff and retained sensitivity samples match the audit CSV.")


if __name__ == "__main__":
    main()
