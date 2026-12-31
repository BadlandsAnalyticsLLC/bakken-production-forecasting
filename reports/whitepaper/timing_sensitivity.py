"""Audit label availability and rescore saved forecasts after the validation cutoff.

This script reads the frozen gold and final-evaluation files. It never fits or
selects a model, and it writes only into reports/whitepaper/.
"""

from __future__ import annotations

import csv
import hashlib
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
GOLD = ROOT / "data/processed/gold/bakken_oil"
FINAL = ROOT / "data/processed/final_evaluation"
SELECTED = {3: "xgboost_direct", 6: "xgboost_direct", 12: "xgboost_hybrid"}


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def write_csv(path: Path, columns: list[str], rows: list[tuple]) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(columns)
        writer.writerows(rows)


def sql_path(path: Path) -> str:
    """Quote an internal, fixed filesystem path for DuckDB SQL."""
    return "'" + str(path).replace("'", "''") + "'"


def main() -> None:
    inputs = [
        GOLD / "features.parquet",
        GOLD / "labels.parquet",
        FINAL / "test_baseline_predictions.parquet",
        FINAL / "test_ml_predictions.parquet",
        ROOT / "reports/final_evaluation_lock.json",
    ]
    source_hashes_before = {str(path): digest(path) for path in inputs}
    con = duckdb.connect()
    con.execute("SET memory_limit='1GB'")
    con.execute(
        "CREATE VIEW features AS SELECT api_number, "
        "production_month AS origin_month, as_of_date AS issue_date "
        f"FROM read_parquet({sql_path(GOLD / 'features.parquet')})"
    )
    con.execute(
        "CREATE VIEW labels AS SELECT * "
        f"FROM read_parquet({sql_path(GOLD / 'labels.parquet')})"
    )
    con.execute(
        "CREATE VIEW baseline AS SELECT api_number, origin_month, "
        "target_start_month, horizon_months, model, actual_oil_bbl, "
        "forecast_oil_bbl "
        f"FROM read_parquet({sql_path(FINAL / 'test_baseline_predictions.parquet')}) "
        "WHERE target_complete AND target_split='test'"
    )
    con.execute(
        "CREATE VIEW ml AS SELECT api_number, origin_month, "
        "target_start_month, horizon_months, model, actual_oil_bbl, "
        "forecast_oil_bbl "
        f"FROM read_parquet({sql_path(FINAL / 'test_ml_predictions.parquet')}) "
        "WHERE target_split='test'"
    )
    cutoff = con.execute(
        "SELECT CAST(max(last_day(target_end_month) + INTERVAL 45 DAY) AS DATE) "
        "FROM labels WHERE target_split='validation' AND target_complete"
    ).fetchone()[0]
    if str(cutoff) != "2024-02-14":
        raise AssertionError(f"Unexpected label-availability cutoff: {cutoff}")
    timing_columns = [
        "horizon_months",
        "validation_complete_labels",
        "last_validation_target_month",
        "last_validation_label_available_date",
        "earliest_test_issue_date",
        "complete_test_origins",
        "test_origins_after_cutoff",
        "test_origins_on_or_before_cutoff",
        "earliest_retained_issue_date",
    ]
    timing_rows = con.execute(
        """
        WITH validation AS (
          SELECT horizon_months, count(*) AS n,
                 max(target_end_month) AS last_target,
                 CAST(max(last_day(target_end_month) + INTERVAL 45 DAY) AS DATE)
                   AS last_available
          FROM labels WHERE target_split='validation' AND target_complete
          GROUP BY 1
        ), test AS (
          SELECT l.horizon_months, count(*) AS n, min(f.issue_date) AS first_issue,
                 count(*) FILTER (WHERE f.issue_date > ?) AS after_cutoff,
                 count(*) FILTER (WHERE f.issue_date <= ?) AS before_cutoff,
                 min(f.issue_date) FILTER (WHERE f.issue_date > ?) AS first_retained
          FROM labels l JOIN features f USING (api_number, origin_month)
          WHERE l.target_split='test' AND l.target_complete
          GROUP BY 1
        )
        SELECT t.horizon_months, v.n, v.last_target, v.last_available,
               t.first_issue, t.n, t.after_cutoff, t.before_cutoff,
               t.first_retained
        FROM test t JOIN validation v USING (horizon_months)
        ORDER BY 1
        """,
        [cutoff, cutoff, cutoff],
    ).fetchall()
    write_csv(HERE / "validation_timing_audit.csv", timing_columns, timing_rows)

    con.execute(
        "CREATE VIEW scored AS SELECT p.*, f.issue_date, "
        "p.forecast_oil_bbl-p.actual_oil_bbl AS error_bbl "
        "FROM (SELECT * FROM baseline UNION ALL SELECT * FROM ml) p "
        "JOIN features f USING (api_number, origin_month) "
        f"WHERE f.issue_date > DATE '{cutoff.isoformat()}'"
    )
    mismatches = con.execute(
        """
        SELECT horizon_months, min(n), max(n), count(DISTINCT model)
        FROM (SELECT horizon_months, model, count(*) AS n
              FROM scored GROUP BY 1, 2)
        GROUP BY 1 HAVING min(n) <> max(n) OR count(DISTINCT model) <> 6
        """
    ).fetchall()
    if mismatches:
        raise AssertionError(f"Unequal model coverage: {mismatches}")
    distinct_keys = con.execute(
        "SELECT horizon_months, count(*) FROM "
        "(SELECT DISTINCT horizon_months, api_number, origin_month FROM scored) "
        "GROUP BY 1 ORDER BY 1"
    ).fetchall()
    if [(row[0], row[1]) for row in distinct_keys] != [
        (row[0], row[6]) for row in timing_rows
    ]:
        raise AssertionError(
            "Saved forecast origins differ from complete gold test labels"
        )

    metric_columns = [
        "horizon_months",
        "model",
        "origins",
        "wells",
        "target_start_months",
        "mae_bbl",
        "rmse_bbl",
        "wape_pct",
        "signed_bias_pct",
        "portfolio_wape_pct",
        "portfolio_signed_bias_pct",
        "mae_reduction_vs_exponential_pct",
    ]
    metric_rows = con.execute(
        """
        WITH m AS (
          SELECT horizon_months, model, count(*) AS origins,
                 count(DISTINCT api_number) AS wells,
                 avg(abs(error_bbl)) AS mae_bbl,
                 sqrt(avg(error_bbl*error_bbl)) AS rmse_bbl,
                 100*sum(abs(error_bbl))/nullif(sum(actual_oil_bbl),0)
                   AS wape_pct,
                 100*sum(error_bbl)/nullif(sum(actual_oil_bbl),0)
                   AS signed_bias_pct
          FROM scored GROUP BY 1,2
        ), monthly AS (
          SELECT horizon_months, model, target_start_month,
                 sum(actual_oil_bbl) AS actual,
                 sum(forecast_oil_bbl) AS forecast
          FROM scored GROUP BY 1,2,3
        ), p AS (
          SELECT horizon_months, model, count(*) AS months,
                 100*sum(abs(forecast-actual))/nullif(sum(actual),0)
                   AS portfolio_wape_pct,
                 100*sum(forecast-actual)/nullif(sum(actual),0)
                   AS portfolio_signed_bias_pct
          FROM monthly GROUP BY 1,2
        )
        SELECT m.horizon_months, m.model, m.origins, m.wells, p.months,
               m.mae_bbl, m.rmse_bbl, m.wape_pct, m.signed_bias_pct,
               p.portfolio_wape_pct, p.portfolio_signed_bias_pct,
               100*(1-m.mae_bbl/e.mae_bbl) AS mae_reduction_pct
        FROM m JOIN p USING (horizon_months,model)
        JOIN m e ON m.horizon_months=e.horizon_months
                AND e.model='exponential'
        ORDER BY m.horizon_months,m.model
        """
    ).fetchall()
    write_csv(HERE / "validation_timing_sensitivity.csv", metric_columns, metric_rows)

    by_key = {(row[0], row[1]): row for row in metric_rows}
    report = [
        "# Validation-label timing audit and fixed-model sensitivity",
        "",
        "This is a **separate sensitivity**, not a replacement for the frozen "
        "2024--2025 primary evaluation. It reads saved predictions, does not "
        "fit, tune, or select models, and applies the same filter to all six "
        "methods within each horizon (four baselines and two XGBoost models).",
        "",
        "## Availability audit",
        "",
        "The gold layer defines a forecast issue date as origin month-end plus "
        "45 days. This audit assumes the final month's validation production "
        "becomes usable at that target month-end plus 45 days. All complete "
        "validation labels used for model selection end by December 2023, "
        "so their latest assumed availability date is **14 February 2024**. "
        "The earliest complete test issue date is **15 December 2023** for "
        "every horizon. Thus not all validation labels could have been "
        "available before the earliest test forecasts. The test filter uses "
        "issue date **strictly after 14 February 2024**; the earliest retained "
        "issue date is 16 March 2024.",
        "",
        "| Horizon | Complete validation labels | Complete primary test "
        "origins | Retained after cutoff | Excluded early origins |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for row in timing_rows:
        h, validation_n, _, _, _, test_n, retained, excluded, _ = row
        report.append(
            f"| {h} months | {validation_n:,} | {test_n:,} | "
            f"{retained:,} ({retained / test_n:.1%}) | {excluded:,} |"
        )
    report += [
        "",
        "## Sensitivity results: unchanged predictions, later issue dates",
        "",
        "All volumes below are cumulative barrels per well-origin. MAE "
        "reduction compares the fixed selected model to exponential decline "
        "on identical retained origins. Portfolio WAPE aggregates cumulative "
        "forecasts by target-start month; overlapping windows remain.",
        "",
        "| Horizon | Model | Origins | Wells | MAE (bbl) | WAPE | "
        "Portfolio WAPE | MAE reduction vs exp. |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for h in (3, 6, 12):
        for model in (SELECTED[h], "exponential"):
            row = by_key[(h, model)]
            report.append(
                f"| {h} months | {model} | {row[2]:,} | {row[3]:,} | "
                f"{row[5]:,.1f} | {row[7]:.1f}% | {row[9]:.1f}% | "
                f"{row[11]:.1f}% |"
            )
    report += [
        "",
        "This subset is descriptive and was defined after the primary "
        "evaluation. It removes early test issue dates but cannot reconstruct "
        "historical workbook vintages or actual DMR release timestamps. "
        "Validation selection remained fixed and was not repeated on this subset.",
        "",
        "Full six-method-per-horizon results: "
        "[validation_timing_sensitivity.csv](validation_timing_sensitivity.csv). "
        "Per-horizon counts and dates: "
        "[validation_timing_audit.csv](validation_timing_audit.csv).",
        "",
    ]
    (HERE / "validation_timing_sensitivity.md").write_text(
        "\n".join(report), encoding="utf-8"
    )
    source_hashes_after = {str(path): digest(path) for path in inputs}
    if source_hashes_before != source_hashes_after:
        changed = [
            path
            for path in source_hashes_before
            if source_hashes_before[path] != source_hashes_after[path]
        ]
        raise AssertionError(
            f"Input artifacts changed during sensitivity analysis: {changed}"
        )
    print(f"Cutoff: {cutoff}; fixed-model sensitivity written to {HERE}")
    for h in (3, 6, 12):
        selected = by_key[(h, SELECTED[h])]
        print(
            f"{h}m: {selected[2]:,} origins, {selected[3]:,} wells, "
            f"MAE {selected[5]:,.1f} bbl, portfolio WAPE {selected[9]:.1f}%"
        )


if __name__ == "__main__":
    main()
