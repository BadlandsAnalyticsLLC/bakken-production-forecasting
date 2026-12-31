"""Point-in-time Bakken oil forecasting features and separate future labels."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from bakken_production.audit import file_hash
from bakken_production.production_behavior import build_population, sql_rows

DEFAULT_SILVER = Path("data/processed/silver/production")
DEFAULT_GOLD = Path("data/processed/gold/bakken_oil")
VERSION = "1"
DELAY_DAYS = 45  # Explicit approximation; source snapshots have no vintage history.
HORIZONS = (3, 6, 12)
LAGS = (1, 2, 3, 6, 12)


def prepare(connection: duckdb.DuckDBPyConnection, silver: Path) -> dict:
    """Build analysis views, calendar spine, and point-in-time feature/label views."""
    files = sorted(silver.glob("year=*/*.parquet"))
    if not files:
        raise FileNotFoundError(f"No silver Parquet files under {silver}")
    paths = ", ".join(
        "'" + str(path.resolve()).replace("'", "''") + "'" for path in files
    )
    connection.execute(f"CREATE VIEW silver AS SELECT * FROM read_parquet([{paths}])")
    population = build_population(connection)
    connection.execute("""
        CREATE TEMP VIEW calendar AS
        SELECT w.api_number, w.first_month, w.first_year, w.first_operator,
               cal.month::DATE AS production_month,
               date_diff('month', w.first_month, cal.month)::INTEGER
                   AS observed_age_months,
               b.file_no, b.company, b.field_name, b.county, b.section,
               b.township, b.range, b.latitude, b.longitude,
               b.source_workbook, b.source_sheet, b.source_row,
               b.oil_bbl, b.gas_mcf, b.water_bbl, b.producing_days,
               CASE
                 WHEN b.api_number IS NULL THEN 'absent'
                 WHEN b.oil_bbl IS NULL OR b.oil_bbl < 0 THEN 'invalid_oil'
                 WHEN b.producing_days IS NULL OR b.producing_days < 0
                   OR b.producing_days > day(last_day(cal.month))
                   THEN 'invalid_days'
                 WHEN b.positive_production_zero_days
                   THEN 'flagged_zero_day_positive'
                 WHEN b.oil_bbl = 0 THEN 'reported_zero'
                 ELSE 'reported_positive'
               END AS status
        FROM cohort_wells w,
             generate_series(w.first_month, DATE '2025-12-01',
                             INTERVAL '1 month') AS cal(month)
        LEFT JOIN no_conflicts b
          ON b.api_number = w.api_number AND b.production_month = cal.month
    """)
    connection.execute("""
        CREATE TEMP VIEW monthly AS
        SELECT *,
               CASE WHEN status IN ('reported_zero', 'reported_positive')
                    THEN oil_bbl END::DOUBLE AS valid_oil_bbl,
               CASE WHEN status IN ('reported_zero', 'reported_positive')
                      AND gas_mcf >= 0 THEN gas_mcf END::DOUBLE AS valid_gas_mcf,
               CASE WHEN status IN ('reported_zero', 'reported_positive')
                      AND water_bbl >= 0 THEN water_bbl END::DOUBLE
                   AS valid_water_bbl,
               CASE WHEN status IN ('reported_zero', 'reported_positive')
                    THEN producing_days END::INTEGER AS valid_producing_days
        FROM calendar
    """)
    lag_parts = []
    for n in LAGS:
        for source, name in (
            ("valid_oil_bbl", "oil_bbl"),
            ("valid_gas_mcf", "gas_mcf"),
            ("valid_water_bbl", "water_bbl"),
            ("valid_producing_days", "producing_days"),
        ):
            lag_parts.append(
                f"lag({source}, {n}) OVER history AS lag{n}_{name}"
            )
        lag_parts.append(f"lag(status, {n}) OVER history AS lag{n}_status")
    for n in HORIZONS:
        frame = f"ROWS BETWEEN {n - 1} PRECEDING AND CURRENT ROW"
        for source, name in (
            ("valid_oil_bbl", "oil_bbl"),
            ("valid_gas_mcf", "gas_mcf"),
            ("valid_water_bbl", "water_bbl"),
        ):
            for func in ("sum", "avg"):
                lag_parts.append(
                    f"{func}({source}) OVER (history {frame}) "
                    f"AS trailing{n}_{func}_{name}"
                )
            lag_parts.append(
                f"count({source}) OVER (history {frame}) "
                f"AS trailing{n}_valid_{name}_months"
            )
        for func in ("min", "max", "stddev_samp"):
            lag_parts.append(
                f"{func}(valid_oil_bbl) OVER (history {frame}) "
                f"AS trailing{n}_{func}_oil_bbl"
            )
    lag_parts.extend([
        "sum(valid_oil_bbl) OVER lifetime AS historical_cumulative_oil_bbl",
        "count(valid_oil_bbl) OVER lifetime AS historical_valid_oil_months",
        "count(*) FILTER (WHERE status = 'absent') OVER lifetime "
        "AS historical_absent_months",
        "count(*) FILTER (WHERE status = 'reported_zero') OVER lifetime "
        "AS historical_reported_zero_months",
        "count(*) FILTER (WHERE status NOT IN "
        "('absent', 'reported_zero', 'reported_positive')) OVER lifetime "
        "AS historical_invalid_months",
        "max(production_month) FILTER (WHERE status = 'reported_positive') "
        "OVER lifetime AS last_positive_month",
    ])
    connection.execute(f"""
        CREATE TEMP VIEW with_history AS
        SELECT *, {', '.join(lag_parts)}
        FROM monthly
        WINDOW history AS (PARTITION BY api_number ORDER BY production_month),
               lifetime AS (PARTITION BY api_number ORDER BY production_month
                            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
    """)
    declines = ", ".join(
        f"CASE WHEN lag{n}_oil_bbl > 0 AND valid_oil_bbl IS NOT NULL "
        f"THEN 1 - valid_oil_bbl / lag{n}_oil_bbl END "
        f"AS decline_vs_{n}m" for n in (1, 3, 6, 12)
    )
    connection.execute(f"""
        CREATE TEMP VIEW features AS
        SELECT * EXCLUDE (oil_bbl, gas_mcf, water_bbl, producing_days,
                          valid_oil_bbl, valid_gas_mcf, valid_water_bbl,
                          valid_producing_days, last_positive_month),
               valid_oil_bbl AS oil_bbl,
               valid_gas_mcf AS gas_mcf,
               valid_water_bbl AS water_bbl,
               valid_producing_days AS producing_days,
               (last_day(production_month) + INTERVAL '{DELAY_DAYS} days')::DATE
                   AS as_of_date,
               (date_trunc('month', last_day(production_month) +
                   INTERVAL '{DELAY_DAYS} days') + INTERVAL '1 month')::DATE
                   AS target_start_month,
               CASE WHEN valid_oil_bbl > 0 AND valid_gas_mcf >= 0
                    THEN valid_gas_mcf / valid_oil_bbl END AS gas_oil_ratio_mcf_bbl,
               CASE WHEN valid_oil_bbl + valid_water_bbl > 0
                         AND valid_water_bbl >= 0
                    THEN valid_water_bbl / (valid_oil_bbl + valid_water_bbl)
                    END AS water_cut,
               date_diff('month', last_positive_month, production_month)
                   AS months_since_positive_oil,
               {declines}
        FROM with_history
        WHERE status IN ('reported_zero', 'reported_positive')
    """)
    # Evaluation labels are built separately; no future-derived column enters features.
    connection.execute("""
        CREATE TEMP VIEW labels AS
        WITH windows AS (
            SELECT f.api_number, f.production_month AS origin_month,
                   f.target_start_month, h.horizon_months,
                   (f.target_start_month +
                    (h.horizon_months - 1) * INTERVAL '1 month')::DATE
                       AS target_end_month
            FROM features f
            CROSS JOIN (VALUES (3), (6), (12)) h(horizon_months)
        ), joined AS (
            SELECT w.*, m.production_month AS observed_month,
                   m.status, m.valid_oil_bbl
            FROM windows w
            CROSS JOIN generate_series(w.target_start_month,
                w.target_end_month, INTERVAL '1 month') t(month)
            LEFT JOIN monthly m ON m.api_number = w.api_number
                               AND m.production_month = t.month
        ), rolled AS (
            SELECT api_number, origin_month, target_start_month,
                   target_end_month, horizon_months,
                   count(*) FILTER (WHERE status IN
                       ('reported_zero', 'reported_positive'))
                       AS observed_target_months,
                   count(*) FILTER (WHERE status IS NULL OR status = 'absent')
                       AS missing_target_months,
                   count(*) FILTER (WHERE status NOT IN
                       ('reported_zero', 'reported_positive', 'absent'))
                       AS invalid_target_months,
                   sum(valid_oil_bbl) AS oil_sum
            FROM joined GROUP BY ALL
        ), assigned AS (
            SELECT *, CASE
                WHEN target_start_month >= DATE '2015-01-01'
                 AND target_end_month <= DATE '2022-12-01' THEN 'train'
                WHEN target_start_month >= DATE '2023-01-01'
                 AND target_end_month <= DATE '2023-12-01' THEN 'validation'
                WHEN target_start_month >= DATE '2024-01-01'
                 AND target_end_month <= DATE '2025-12-01' THEN 'test'
                END AS target_split
            FROM rolled
        )
        SELECT api_number, origin_month, target_start_month,
               target_end_month, horizon_months, target_split,
               observed_target_months, missing_target_months,
               invalid_target_months,
               target_split IS NOT NULL
                 AND observed_target_months = horizon_months
                   AS target_complete,
               CASE WHEN target_split IS NOT NULL
                      AND observed_target_months = horizon_months
                    THEN oil_sum END AS cumulative_future_oil_bbl
        FROM assigned
    """)
    return population


def summary(connection: duckdb.DuckDBPyConnection) -> dict:
    return {
        "features": sql_rows(connection, """
            SELECT count(*) AS origins, count(DISTINCT api_number) AS wells,
                   min(production_month) AS first_origin,
                   max(production_month) AS last_origin
            FROM features
        """)[0],
        "labels": sql_rows(connection, """
            SELECT horizon_months, coalesce(target_split, 'boundary_or_future')
                       AS split, count(*) AS origins,
                   count(*) FILTER (WHERE target_complete) AS complete,
                   count(*) FILTER (WHERE missing_target_months > 0)
                       AS missing_window,
                   count(*) FILTER (WHERE invalid_target_months > 0)
                       AS invalid_window
            FROM labels GROUP BY 1, 2 ORDER BY 1, 2
        """),
        "origin_status": sql_rows(connection, """
            SELECT status, count(*) AS months FROM calendar
            GROUP BY status ORDER BY status
        """),
    }


def build(silver: Path = DEFAULT_SILVER, output: Path = DEFAULT_GOLD) -> dict:
    """Build reproducible Parquet artifacts atomically; leave silver untouched."""
    silver = Path(silver)
    output = Path(output)
    manifests = sorted(silver.glob("year=*/*.json"))
    inputs = []
    for path in manifests:
        source = json.loads(path.read_text())
        parquet = path.with_suffix(".parquet")
        if not parquet.exists() or file_hash(parquet) != source["parquet_sha256"]:
            raise ValueError(f"Silver checksum mismatch: {parquet}")
        inputs.append({
            "manifest": str(path.relative_to(silver)),
            "manifest_sha256": file_hash(path),
            "parquet_sha256": source["parquet_sha256"],
            "source_workbook": source["source_workbook"],
            "source_sha256": source["source_sha256"],
        })
    output.mkdir(parents=True, exist_ok=True)
    previous = output / "manifest.json"
    if previous.exists():
        cached = json.loads(previous.read_text())
        if (cached.get("version") == VERSION
                and cached.get("input_manifests") == inputs
                and all(
                    (output / f"{name}.parquet").exists()
                    and file_hash(output / f"{name}.parquet")
                    == cached.get("outputs", {}).get(name, {}).get("sha256")
                    for name in ("features", "labels")
                )):
            return cached
    connection = duckdb.connect()
    connection.execute("SET threads = 4")
    connection.execute("SET memory_limit = '2GB'")
    population = prepare(connection, silver)
    metrics = summary(connection)
    if metrics["features"]["origins"] * len(HORIZONS) != sum(
        item["origins"] for item in metrics["labels"]
    ):
        raise ValueError("One label per feature origin and horizon required")
    duplicate_origins = connection.execute("""
        SELECT count(*) FROM (
            SELECT api_number, production_month FROM features
            GROUP BY ALL HAVING count(*) > 1
        )
    """).fetchone()[0]
    if duplicate_origins:
        raise ValueError(f"Duplicate gold origin keys: {duplicate_origins}")
    for view in ("features", "labels"):
        fd, staging = tempfile.mkstemp(suffix=".parquet", dir=output)
        os.close(fd)
        try:
            connection.execute(
                f"COPY (SELECT * FROM {view} ORDER BY api_number, "
                + ("production_month" if view == "features" else
                   "origin_month, horizon_months")
                + ") TO ? (FORMAT PARQUET, COMPRESSION ZSTD)", [staging]
            )
            os.replace(staging, output / f"{view}.parquet")
        finally:
            Path(staging).unlink(missing_ok=True)
    result = {
        "version": VERSION,
        "created_utc": datetime.now(UTC).isoformat(),
        "reporting_delay_days": DELAY_DAYS,
        "input_manifests": inputs,
        "population": population,
        "summary": metrics,
        "outputs": {
            name: {"sha256": file_hash(output / f"{name}.parquet")}
            for name in ("features", "labels")
        },
    }
    fd, staging = tempfile.mkstemp(suffix=".json", dir=output)
    try:
        with os.fdopen(fd, "w") as handle:
            json.dump(result, handle, indent=2, default=str)
            handle.write("\n")
        os.replace(staging, output / "manifest.json")
    finally:
        Path(staging).unlink(missing_ok=True)
    connection.close()
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--silver", type=Path, default=DEFAULT_SILVER)
    parser.add_argument("--output", type=Path, default=DEFAULT_GOLD)
    args = parser.parse_args()
    result = build(args.silver, args.output)
    print(json.dumps(result["summary"], indent=2, default=str))


if __name__ == "__main__":
    main()
