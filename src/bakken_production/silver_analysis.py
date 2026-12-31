"""Query normalized production Parquet with DuckDB."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import duckdb

from bakken_production.audit import table


def _rows(connection: duckdb.DuckDBPyConnection, sql: str) -> list[tuple]:
    return connection.execute(sql).fetchall()


def _csv(path: Path, headers: list[str], rows: list[tuple]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        writer.writerows(rows)


def analyse(
    dataset_dir: Path,
    report_dir: Path,
    coverage_path: Path | None = None,
) -> dict:
    parquet_files = sorted(dataset_dir.glob("year=*/*.parquet"))
    if not parquet_files:
        raise FileNotFoundError(f"No Parquet files under {dataset_dir}")
    report_dir.mkdir(parents=True, exist_ok=True)
    connection = duckdb.connect()
    try:
        connection.from_parquet(
            str(dataset_dir / "year=*" / "*.parquet"), hive_partitioning=True
        ).create_view("production", replace=True)
        annual = _rows(
            connection,
            """
            SELECT year, count(DISTINCT production_month) AS months,
                   count(*) AS pool_rows, count(DISTINCT api_number) AS wells,
                   sum(oil_bbl) AS oil_bbl, sum(water_bbl) AS water_bbl,
                   sum(gas_mcf) AS gas_mcf,
                   sum(CAST(positive_production_zero_days AS INTEGER))
                       AS zero_day_positive
            FROM production WHERE source_sheet = 'Oil'
            GROUP BY year ORDER BY year
        """,
        )
        monthly = _rows(
            connection,
            """
            SELECT strftime(production_month, '%Y-%m') AS month,
                   count(*) AS pool_rows, count(DISTINCT api_number) AS wells,
                   sum(oil_bbl) AS oil_bbl, sum(water_bbl) AS water_bbl,
                   sum(gas_mcf) AS gas_mcf
            FROM production
            WHERE source_sheet = 'Oil' AND production_month IS NOT NULL
            GROUP BY production_month ORDER BY production_month
        """,
        )
        pools = _rows(
            connection,
            """
            SELECT pool, count(*) AS pool_rows, count(DISTINCT api_number) AS wells,
                   sum(oil_bbl) AS oil_bbl
            FROM production WHERE source_sheet = 'Oil'
            GROUP BY pool ORDER BY pool_rows DESC, pool
        """,
        )
        pool_year = _rows(
            connection,
            """
            SELECT year, pool, count(*) AS pool_rows,
                   count(DISTINCT api_number) AS wells, sum(oil_bbl) AS oil_bbl
            FROM production WHERE source_sheet = 'Oil'
            GROUP BY year, pool ORDER BY year, pool_rows DESC, pool
        """,
        )
        connection.execute("""
            CREATE TEMP VIEW well_history AS
            SELECT api_number, min(production_month) AS first_month,
                   max(production_month) AS last_month,
                   count(DISTINCT production_month) AS observed_months,
                   date_diff('month', min(production_month),
                             max(production_month)) + 1 AS span_months
            FROM production
            WHERE source_sheet = 'Oil' AND api_number IS NOT NULL
              AND production_month IS NOT NULL
            GROUP BY api_number
        """)
        history = _rows(
            connection,
            """
            SELECT count(*) AS wells,
                   min(observed_months) AS min_observed,
                   median(observed_months) AS median_observed,
                   max(observed_months) AS max_observed,
                   sum(span_months - observed_months) AS missing_well_months,
                   sum(CASE WHEN span_months > observed_months THEN 1 ELSE 0 END)
                       AS wells_with_gaps
            FROM well_history
        """,
        )[0]
        history_bins = _rows(
            connection,
            """
            SELECT CASE WHEN observed_months < 12 THEN '1-11'
                        WHEN observed_months < 36 THEN '12-35'
                        WHEN observed_months < 60 THEN '36-59'
                        ELSE '60+' END AS observed_month_bucket,
                   count(*) AS wells
            FROM well_history GROUP BY 1 ORDER BY 1
        """,
        )
        largest_gaps = _rows(
            connection,
            """
            SELECT api_number, first_month, last_month, observed_months,
                   span_months, span_months - observed_months AS missing_months
            FROM well_history
            WHERE span_months > observed_months
            ORDER BY missing_months DESC, api_number LIMIT 15
        """,
        )
        by_sheet = _rows(
            connection,
            """
            SELECT source_sheet, count(*) AS rows,
                   count(DISTINCT source_workbook) AS workbooks
            FROM production GROUP BY source_sheet ORDER BY source_sheet
        """,
        )
    finally:
        connection.close()

    _csv(
        report_dir / "silver_monthly_trends.csv",
        ["month", "pool_rows", "unique_wells", "oil_bbl", "water_bbl", "gas_mcf"],
        monthly,
    )
    _csv(
        report_dir / "silver_pool_by_year.csv",
        ["year", "pool", "pool_rows", "unique_wells", "oil_bbl"],
        pool_year,
    )

    unavailable = []
    if coverage_path and coverage_path.is_file():
        coverage = json.loads(coverage_path.read_text())
        unavailable = [
            item["month"]
            for item in coverage["months"]
            if item["status"] in ("unavailable", "failed")
        ]
    lines = [
        "# DuckDB analysis of silver production",
        "",
        (
            "Run `python -m bakken_production.silver_analysis` to query the "
            "normalized Parquet files. The analysis uses `Oil` rows for "
            "production and well histories; the separate recovery sheet is "
            "counted but excluded from these summaries. Pool-level rows are "
            "retained and summed as reported."
        ),
        "",
        f"Parquet files scanned: **{len(parquet_files)}**.",
        "",
        table(["Sheet", "Rows", "Workbooks"], [list(row) for row in by_sheet]),
        "",
        "## Production trends and unique wells",
        "",
        table(
            [
                "Year",
                "Months",
                "Pool rows",
                "Unique APIs",
                "Oil bbl",
                "Water bbl",
                "Gas MCF",
                "Zero-day positive rows",
            ],
            [list(row) for row in annual],
        ),
        "",
        (
            "The full monthly series is in "
            "[silver_monthly_trends.csv](silver_monthly_trends.csv). These are "
            "sums of reported pool rows, with null measurements excluded and "
            "reported zeros included. Repeated candidate keys remain in the sums "
            "and require review before statewide or well-level reconciliation."
        ),
        "",
        "## Pool distribution",
        "",
        table(
            ["Pool", "Rows", "Unique APIs", "Oil bbl"],
            [list(row) for row in pools[:20]],
        ),
        "",
        (
            "The full year-by-pool table is in "
            "[silver_pool_by_year.csv](silver_pool_by_year.csv). `BAKKEN` is a "
            "reported pool label; it does not separately identify all Three "
            "Forks wells."
        ),
        "",
        "## Well production history lengths and missing months",
        "",
        table(
            [
                "Unique APIs",
                "Minimum observed months",
                "Median observed months",
                "Maximum observed months",
                "Missing well-months within spans",
                "Wells with gaps",
            ],
            [list(history)],
        ),
        "",
        table(
            ["Observed months per well", "Wells"], [list(row) for row in history_bins]
        ),
        "",
        (
            "Wells with the largest gaps between their first and last observed "
            "Oil-sheet month:"
        ),
        "",
        table(
            ["API", "First", "Last", "Observed", "Span", "Missing"],
            [list(row) for row in largest_gaps],
        ),
        "",
        (
            "A missing month here means a well has no Oil-sheet row between its "
            "first and last observed months. It is not assumed to have zero "
            "production. Pool changes and missing source reports can also affect "
            "continuity."
        ),
        "",
        "Unavailable or failed source months in the coverage log: "
        + (", ".join(unavailable) if unavailable else "none recorded")
        + ".",
        "",
        "No forecasting features or models were created.",
        "",
    ]
    report = report_dir / "silver_duckdb_analysis.md"
    report.write_text("\n".join(lines), encoding="utf-8")
    return {
        "annual": annual,
        "history": history,
        "by_sheet": by_sheet,
        "monthly": monthly,
        "pools": pools,
        "report": report,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset-dir",
        type=Path,
        default=Path("data/processed/silver/production"),
    )
    parser.add_argument("--report-dir", type=Path, default=Path("reports"))
    parser.add_argument(
        "--coverage",
        type=Path,
        default=Path("reports/historical_download_coverage.json"),
    )
    args = parser.parse_args()
    result = analyse(args.dataset_dir, args.report_dir, args.coverage)
    print(f"Wrote {result['report']}")


if __name__ == "__main__":
    main()
