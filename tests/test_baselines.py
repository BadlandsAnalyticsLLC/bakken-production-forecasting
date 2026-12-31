from datetime import date

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from bakken_production.baseline_evaluation import evaluate
from bakken_production.baselines import (
    add_months,
    create_predictions,
    exponential_rate,
    fit_decline,
    forecast_volume,
    hyperbolic_rate,
    simple_rates,
    simple_volume,
)


def test_decline_equations_and_numerical_stability():
    t = np.array([0.0, 1.0, 12.0])
    assert np.allclose(exponential_rate(100, 0.1, t), 100 * np.exp(-0.1 * t))
    assert np.allclose(
        hyperbolic_rate(100, 0.1, 1.0, t), 100 / (1 + 0.1 * t)
    )
    assert np.allclose(hyperbolic_rate(100, 0, 0.5, t), 100)
    assert np.all(np.isfinite(hyperbolic_rate(100, 0.5, 2.0, t)))
    history = [
        (add_months(date(2021, 1, 1), n), 3000 * np.exp(-0.08 * n))
        for n in range(8)
    ]
    fit = fit_decline(history, "exponential")
    assert fit["status"] == "fitted"
    assert 0 <= fit["decline_per_month"] <= 0.5
    assert fit_decline(history[:3], "exponential")["status"] == \
        "insufficient_history"
    assert fit_decline(history[:5], "hyperbolic")["status"] == \
        "insufficient_history"


def test_calendar_day_conversion_missing_zero_and_target_alignment():
    jan = date(2023, 1, 1)
    feb = date(2023, 2, 1)
    mar = date(2023, 3, 1)
    latest, moving, complete = simple_rates(
        [(jan, 310), (feb, 280), (mar, 0)], mar
    )
    assert complete and latest == 0
    assert moving == pytest.approx(20 / 3)
    assert simple_volume(10, date(2024, 2, 1), 3) == 900  # leap Feb
    latest, moving, complete = simple_rates([(jan, 310), (mar, 310)], mar)
    assert not complete and latest == moving == 10
    fit = {"q0_bbl_per_day": 10.0, "decline_per_month": 0.0}
    assert forecast_volume("exponential", fit, jan, date(2024, 2, 1), 3) == 900


def _gold_fixture(root, later_oil=100.0, later_actual=900.0):
    root.mkdir(parents=True, exist_ok=True)
    features = []
    for month in range(1, 7):
        origin = date(2022, month, 1)
        features.append({
            "api_number": "330010001", "production_month": origin,
            "first_year": 2022, "observed_age_months": month - 1,
            "oil_bbl": later_oil if month == 4 else 100.0,
            "target_start_month": add_months(origin, 3),
        })
    labels = [{
        "api_number": "330010001", "origin_month": date(2022, 1, 1),
        "target_start_month": date(2022, 4, 1),
        "target_end_month": date(2022, 6, 1),
        "horizon_months": 3, "target_split": "train",
        "target_complete": True,
        "cumulative_future_oil_bbl": later_actual,
    }, {
        "api_number": "330010001", "origin_month": date(2022, 6, 1),
        "target_start_month": date(2022, 9, 1),
        "target_end_month": date(2022, 11, 1),
        "horizon_months": 3, "target_split": "test",
        "target_complete": True,
        "cumulative_future_oil_bbl": 123456.0,
    }]
    pq.write_table(pa.Table.from_pylist(features), root / "features.parquet")
    pq.write_table(pa.Table.from_pylist(labels), root / "labels.parquet")


def test_future_perturbation_does_not_change_origin_forecast_or_read_test(tmp_path):
    gold = tmp_path / "gold"
    _gold_fixture(gold)
    counts = create_predictions(gold, tmp_path / "out1")
    assert counts["origins"] == 1
    first = pq.read_table(tmp_path / "out1" / "predictions.parquet").to_pylist()
    assert len(first) == 4
    assert all(row["target_split"] == "train" for row in first)
    _gold_fixture(gold, later_oil=9999.0, later_actual=9999.0)
    create_predictions(gold, tmp_path / "out2")
    second = pq.read_table(tmp_path / "out2" / "predictions.parquet").to_pylist()
    assert [row["forecast_oil_bbl"] for row in first] == [
        row["forecast_oil_bbl"] for row in second
    ]
    assert first[0]["actual_oil_bbl"] != second[0]["actual_oil_bbl"]


def test_evaluation_rejects_test_predictions(tmp_path):
    path = tmp_path / "predictions.parquet"
    pq.write_table(pa.Table.from_pylist([{
        "api_number": "1", "origin_month": date(2023, 11, 1),
        "target_start_month": date(2024, 2, 1),
        "target_end_month": date(2024, 4, 1),
        "horizon_months": 3, "target_split": "test",
        "model": "persistence", "forecast_oil_bbl": 1.0,
        "target_complete": True, "actual_oil_bbl": 1.0,
    }]), path)
    with pytest.raises(ValueError, match="test-period prediction"):
        evaluate(path, tmp_path / "report.md", tmp_path / "figures")


def test_evaluation_rejects_misaligned_target_window(tmp_path):
    path = tmp_path / "predictions.parquet"
    pq.write_table(pa.Table.from_pylist([{
        "api_number": "1", "origin_month": date(2022, 1, 1),
        "target_start_month": date(2022, 4, 1),
        "target_end_month": date(2022, 7, 1),  # Four months for a 3m label.
        "horizon_months": 3, "target_split": "train",
        "model": "persistence", "forecast_oil_bbl": 1.0,
        "target_complete": True, "actual_oil_bbl": 1.0,
    }]), path)
    with pytest.raises(ValueError, match="Invalid or test-period"):
        evaluate(path, tmp_path / "report.md", tmp_path / "figures")
