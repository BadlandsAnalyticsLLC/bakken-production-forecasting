import hashlib
from datetime import date, datetime

import duckdb
import polars as pl

from bakken_production.production_behavior import (
    build_population,
    calculate_behavior,
    run_analysis,
)
from bakken_production.silver import HEADERS, SCHEMA, normalize_row


def _row(api, month, pool="BAKKEN", oil=100, water=5, days=10, gas=20):
    values = {
        "ReportDate": datetime(month.year, month.month, 1),
        "API_WELLNO": api,
        "FileNo": api % 100000,
        "Company": "Operator",
        "WellName": "Well",
        "Quarter": "SWSW",
        "Section": 1,
        "Township": 150,
        "Range": 100,
        "County": "MCK",
        "FieldName": "Field",
        "Pool": pool,
        "Oil": oil,
        "Wtr": water,
        "Days": days,
        "Runs": oil,
        "Gas": gas,
        "GasSold": gas,
        "Flared": 0,
        "Lat": 47.0,
        "Long": -103.0,
    }
    assert set(values) == set(HEADERS)
    return values


def test_population_duplicate_policy_and_missing_vs_zero(tmp_path):
    rows = []

    def add(api, month, row_number, *, repeated=False, **kwargs):
        raw = _row(api, month, **kwargs)
        rows.append(
            normalize_row(
                raw,
                workbook=f"{month.year}_{month.month:02d}.xlsx",
                sheet="Oil",
                row_number=row_number,
                source_month=date(month.year, month.month, 1),
                repeated=repeated,
            )
        )

    may = date(2015, 5, 1)
    jan = date(2016, 1, 1)
    feb = date(2016, 2, 1)
    apr = date(2016, 4, 1)
    add(33001, may, 2)
    add(33002, jan, 2, repeated=True)
    add(33002, jan, 3, repeated=True)
    add(33002, feb, 2, oil=0, water=0, days=0, gas=0)
    add(33002, apr, 2, oil=80)
    add(33003, jan, 4, pool="MADISON")
    add(33003, feb, 3)
    add(33004, jan, 5, oil=50, days=0)
    add(33005, jan, 6, repeated=True, oil=100)
    add(33005, jan, 7, repeated=True, oil=200)

    dataset = tmp_path / "silver" / "year=2016"
    dataset.mkdir(parents=True)
    path = dataset / "sample.parquet"
    pl.from_dicts(rows, schema=SCHEMA).write_parquet(path)
    before = hashlib.sha256(path.read_bytes()).hexdigest()

    connection = duckdb.connect()
    connection.from_parquet(str(path), hive_partitioning=True).create_view("silver")
    population = build_population(connection)
    assert len(population["duplicates"]["exact"]) == 1
    assert len(population["duplicates"]["conflicts"]) == 1
    assert population["filters"][-1]["wells"] == 1
    assert population["filters"][-1]["rows"] == 3
    data = calculate_behavior(connection)
    status = {
        (item["age"], item["status"]): item["n"] for item in data["status_by_age"]
    }
    assert status[(1, "reported_zero")] == 1
    assert status[(2, "absent")] == 1
    assert status[(3, "reported_positive")] == 1
    assert data["cumulative_summary"]["median"] == 180
    connection.close()

    result = run_analysis(
        tmp_path / "silver", tmp_path / "report.md", tmp_path / "figures"
    )
    assert result["population"]["filters"][-1]["wells"] == 1
    assert len(result["figures"]) == 8
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
