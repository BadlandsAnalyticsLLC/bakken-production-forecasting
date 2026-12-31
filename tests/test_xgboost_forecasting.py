import calendar
import json
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

import bakken_production.xgboost_forecasting as forecasting
from bakken_production.audit import file_hash
from bakken_production.baselines import add_months
from bakken_production.xgboost_evaluation import evaluate
from bakken_production.xgboost_forecasting import (
    BASE_NUMERIC,
    CATEGORY_LIMITS,
    NUMERIC_FEATURES,
    design_matrix,
    fit_vocabulary,
    load_horizon,
    production_prediction,
    validate_feature_allowlist,
)


def _feature(api, origin, category="Operator"):
    row = {name: 1.0 for name in NUMERIC_FEATURES}
    row.update({name: category for name in CATEGORY_LIMITS})
    row.update({
        "api_number": api, "production_month": origin,
        "origin_month": origin,
        "target_start_month": add_months(origin, 3),
        "as_of_date": date(
            origin.year, origin.month,
            calendar.monthrange(origin.year, origin.month)[1],
        ) + timedelta(days=45),
    })
    return row


def test_allowlist_excludes_future_and_preprocessing_is_train_only(monkeypatch):
    validate_feature_allowlist()
    assert "actual_oil_bbl" not in NUMERIC_FEATURES
    assert "exponential_forecast" not in NUMERIC_FEATURES
    assert "oil_bbl" in BASE_NUMERIC
    train = pd.DataFrame([
        _feature("1", date(2022, 1, 1), "Known"),
        _feature("1", date(2022, 2, 1), "Known"),
    ])
    validation = pd.DataFrame([
        _feature("2", date(2023, 1, 1), "FutureCategory")
    ])
    train["exponential_forecast"] = [50.0, 60.0]
    validation["exponential_forecast"] = [70.0]
    vocabulary = fit_vocabulary(train)
    assert "FutureCategory" not in vocabulary["company"]
    original = design_matrix(train, vocabulary, False)
    train["actual_oil_bbl"] = [999999.0, 123456.0]
    train["future_well_history_length"] = [100, 200]
    assert np.array_equal(original, design_matrix(train, vocabulary, False))
    encoded_validation = design_matrix(validation, vocabulary, False)
    assert encoded_validation.shape[1] == original.shape[1]
    assert encoded_validation[0, -1] == 1  # Unknown county -> other.
    hybrid = design_matrix(validation, vocabulary, True)
    assert hybrid[0, -1] == 70
    monkeypatch.setattr(
        forecasting, "NUMERIC_FEATURES", NUMERIC_FEATURES + ("future_oil",)
    )
    with pytest.raises(ValueError, match="future"):
        validate_feature_allowlist()


def test_nonnegative_predictions_and_nonfinite_guard():
    baseline = np.array([100.0, 5.0])
    assert production_prediction(
        np.array([-10.0, 3.0]), "direct", baseline
    ).tolist() == [0.0, 3.0]
    assert production_prediction(
        np.array([-200.0, 10.0]), "hybrid", baseline
    ).tolist() == [0.0, 15.0]
    with pytest.raises(ValueError, match="Nonfinite"):
        production_prediction(np.array([np.nan]), "direct", baseline[:1])


def test_loader_excludes_test_and_incomplete_labels(tmp_path):
    gold = tmp_path / "gold"
    base = tmp_path / "base"
    gold.mkdir()
    base.mkdir()
    origins = [date(2022, 1, 1), date(2022, 7, 1),
               date(2022, 10, 1), date(2023, 2, 1),
               date(2024, 1, 1)]
    features = [_feature(str(n), origin) for n, origin in enumerate(origins)]
    pq.write_table(pa.Table.from_pylist(features), gold / "features.parquet")
    rows = []
    for n, origin in enumerate(origins):
        split = "train" if n < 2 else "validation" if n < 4 else "test"
        end_month = add_months(features[n]["target_start_month"], 2)
        rows.append({
            "api_number": str(n), "origin_month": origin,
            "target_end_month": end_month,
            "horizon_months": 3, "target_split": split,
            "target_complete": n != 3,
            "actual_oil_bbl": 999999.0 if n == 4 else 100.0,
            "forecast_oil_bbl": 90.0, "model": "exponential",
        })
    pq.write_table(pa.Table.from_pylist(rows), base / "predictions.parquet")
    loaded = load_horizon(gold, base, 3)
    assert loaded["api_number"].tolist() == ["0", "2"]
    assert set(loaded["target_split"]) == {"train", "validation"}
    assert 999999.0 not in loaded["actual_oil_bbl"].tolist()


def test_evaluator_rejects_mismatched_origin_coverage(tmp_path):
    ml_dir = tmp_path / "ml"
    base_dir = tmp_path / "base"
    ml_dir.mkdir()
    base_dir.mkdir()
    origin = date(2022, 1, 1)
    common = {
        "api_number": "1", "origin_month": origin,
        "target_start_month": date(2022, 4, 1),
        "horizon_months": 3, "target_split": "train",
        "origin_oil_bbl": 100.0, "actual_oil_bbl": 300.0,
        "forecast_oil_bbl": 290.0,
    }
    baseline = [
        {**common, "model": model, "target_complete": True,
         "target_end_month": date(2022, 6, 1),
         "first_year": 2022, "observed_age_months": 0}
        for model in ("persistence", "trailing3", "exponential", "hyperbolic")
    ]
    ml = [{**common, "model": "xgboost_direct", "vintage": 2022,
           "age_months": 0}]  # Hybrid is missing.
    pq.write_table(pa.Table.from_pylist(baseline),
                   base_dir / "predictions.parquet")
    path = ml_dir / "predictions.parquet"
    pq.write_table(pa.Table.from_pylist(ml), path)
    (ml_dir / "manifest.json").write_text(json.dumps({
        "output_hashes": {"predictions": file_hash(path)},
        "first_validation_issue_date": "2023-12-15",
        "target_reporting_delay_days": 45,
    }))
    with pytest.raises(ValueError, match="identical eligible origins"):
        evaluate(ml_dir, base_dir, tmp_path / "report.md",
                 tmp_path / "figures")
