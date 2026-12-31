import hashlib
from datetime import date, datetime

import duckdb
import polars as pl

from bakken_production.gold import build, prepare
from bakken_production.silver import SCHEMA, normalize_row


def _dataset(root, changed_future=False):
    rows = []
    for year in range(2022, 2026):
        for month in range(1, 13):
            when = date(year, month, 1)
            if when == date(2022, 7, 1):
                continue  # Truly absent, unlike the reported zero in June.
            oil = 999 if changed_future and when == date(2022, 5, 1) else 100
            if when == date(2022, 6, 1):
                oil = 0
            raw = {
                "ReportDate": datetime(year, month, 1),
                "API_WELLNO": 330010001,
                "FileNo": 12345,
                "Company": "Operator",
                "WellName": "Well",
                "Quarter": "SWSW",
                "Section": 1,
                "Township": 150,
                "Range": 100,
                "County": "MCK",
                "FieldName": "Field",
                "Pool": "BAKKEN",
                "Oil": oil,
                "Wtr": 0 if oil == 0 else 5,
                "Days": 0 if oil == 0 else 20,
                "Runs": oil,
                "Gas": 0 if oil == 0 else 20,
                "GasSold": 0 if oil == 0 else 20,
                "Flared": 0,
                "Lat": 47.0,
                "Long": -103.0,
            }
            rows.append(normalize_row(
                raw, workbook=f"{year}_{month:02d}.xlsx", sheet="Oil",
                row_number=2, source_month=when, repeated=False,
            ))
    path = root / "year=2022" / "sample.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pl.from_dicts(rows, schema=SCHEMA).write_parquet(path)
    return path


def _views(root):
    connection = duckdb.connect()
    prepare(connection, root)
    return connection


def test_calendar_lags_target_alignment_and_reporting_delay(tmp_path):
    root = tmp_path / "silver"
    _dataset(root)
    con = _views(root)
    jan = con.execute("""
        SELECT as_of_date, target_start_month, oil_bbl,
               historical_cumulative_oil_bbl, lag1_oil_bbl,
               observed_age_months FROM features
        WHERE production_month = DATE '2022-01-01'
    """).fetchone()
    assert jan == (date(2022, 3, 17), date(2022, 4, 1), 100, 100, None, 0)
    june = con.execute("""
        SELECT status, oil_bbl, historical_reported_zero_months
        FROM features WHERE production_month = DATE '2022-06-01'
    """).fetchone()
    assert june == ("reported_zero", 0, 1)
    august = con.execute("""
        SELECT lag1_status, lag1_oil_bbl, lag2_status, lag2_oil_bbl,
               historical_absent_months FROM features
        WHERE production_month = DATE '2022-08-01'
    """).fetchone()
    assert august == ("absent", None, "reported_zero", 0, 1)
    jan_label = con.execute("""
        SELECT target_start_month, target_end_month, target_split,
               target_complete, cumulative_future_oil_bbl FROM labels
        WHERE origin_month = DATE '2022-01-01' AND horizon_months = 3
    """).fetchone()
    assert jan_label == (date(2022, 4, 1), date(2022, 6, 1),
                         "train", True, 200)
    feb_label = con.execute("""
        SELECT missing_target_months, target_complete,
               cumulative_future_oil_bbl FROM labels
        WHERE origin_month = DATE '2022-02-01' AND horizon_months = 3
    """).fetchone()
    assert feb_label == (1, False, None)
    con.close()


def test_future_changes_do_not_change_prior_features_and_splits(tmp_path):
    root = tmp_path / "silver"
    path = _dataset(root)
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    con = _views(root)
    feature_sql = """
        SELECT * FROM features WHERE production_month = DATE '2022-01-01'
    """
    baseline = con.execute(feature_sql).fetchone()
    initial_label = con.execute("""
        SELECT cumulative_future_oil_bbl FROM labels
        WHERE origin_month = DATE '2022-01-01' AND horizon_months = 3
    """).fetchone()[0]
    split_rows = con.execute("""
        SELECT origin_month, horizon_months, target_split, target_complete
        FROM labels WHERE (origin_month = DATE '2022-10-01'
                           AND horizon_months IN (3, 12))
           OR (origin_month = DATE '2023-09-01' AND horizon_months = 3)
           OR (origin_month = DATE '2023-11-01' AND horizon_months = 3)
        ORDER BY origin_month, horizon_months
    """).fetchall()
    assert split_rows == [
        (date(2022, 10, 1), 3, "validation", True),
        (date(2022, 10, 1), 12, "validation", True),
        (date(2023, 9, 1), 3, None, False),
        (date(2023, 11, 1), 3, "test", True),
    ]
    con.close()
    _dataset(root, changed_future=True)
    changed_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    con = _views(root)
    assert con.execute(feature_sql).fetchone() == baseline
    assert con.execute("""
        SELECT cumulative_future_oil_bbl FROM labels
        WHERE origin_month = DATE '2022-01-01' AND horizon_months = 3
    """).fetchone()[0] == initial_label + 899
    con.close()
    build(root, tmp_path / "gold")
    assert (tmp_path / "gold" / "features.parquet").exists()
    assert (tmp_path / "gold" / "labels.parquet").exists()
    manifest = (tmp_path / "gold" / "manifest.json").read_bytes()
    assert build(root, tmp_path / "gold")["summary"]["features"]["wells"] == 1
    assert (tmp_path / "gold" / "manifest.json").read_bytes() == manifest
    assert changed_hash != before
    assert hashlib.sha256(path.read_bytes()).hexdigest() == changed_hash
