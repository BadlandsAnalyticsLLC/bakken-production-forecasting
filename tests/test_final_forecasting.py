from datetime import date

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

import bakken_production.final_forecasting as final
from bakken_production.final_evaluation import (
    bootstrap_paired_improvement,
    create_views,
)
from bakken_production.final_forecasting import (
    SELECTED,
    freeze,
    predict_origin,
    score,
    verify_lock,
)


def test_lock_is_created_before_scoring_and_rejects_changed_inputs(
    tmp_path, monkeypatch
):
    path = tmp_path / "lock.json"
    with pytest.raises(FileNotFoundError, match="Freeze"):
        score(path, tmp_path / "output")
    state = {"hash": "first"}
    monkeypatch.setattr(final, "protocol", lambda: {"selection": SELECTED})
    monkeypatch.setattr(final, "input_hashes", lambda: dict(state))
    first = freeze(path)
    assert first["protocol"]["selection"] == SELECTED
    assert verify_lock(path) == first
    assert freeze(path)["locked_utc"] == first["locked_utc"]
    state["hash"] = "changed"
    with pytest.raises(ValueError, match="Frozen inputs"):
        verify_lock(path)
    with pytest.raises(ValueError, match="refreeze"):
        freeze(path)


def test_baseline_origin_forecast_uses_only_current_and_prior_months():
    history = [
        (date(2022, month, 1), 3000.0 - 100 * month)
        for month in range(1, 9)
    ]
    start = date(2022, 11, 1)
    forecasts, fits = predict_origin(history, start, 3)
    assert set(forecasts) == {
        "persistence", "trailing3", "exponential", "hyperbolic"
    }
    assert fits["exponential"]["status"] == "fitted"
    repeated, repeated_fits = predict_origin(history, start, 6, fits)
    assert repeated_fits is fits
    assert all(value[0] >= 0 for value in repeated.values())
    # A changed future month is absent from the supplied history.
    assert predict_origin(history, start, 3)[0] == forecasts
    zero_history = [*history[:-1], (history[-1][0], 0.0)]
    zero_forecasts, zero_fits = predict_origin(zero_history, start, 3)
    assert zero_forecasts["persistence"][0] == 0
    assert zero_fits["exponential"]["status"] == "zero_origin"


def test_paired_bootstrap_keeps_wells_and_calendar_blocks_together():
    wells = np.array(["a", "a", "b", "b", "c", "c"])
    months = np.array([1, 2, 1, 2, 1, 2])
    improvement = np.column_stack((np.full(6, 5.0), np.full(6, -2.0)))
    first = bootstrap_paired_improvement(
        wells, months, improvement, ["better", "worse"],
        horizon=3, replicates=100, seed=11,
    )
    second = bootstrap_paired_improvement(
        wells, months, improvement, ["better", "worse"],
        horizon=3, replicates=100, seed=11,
    )
    assert first == second
    assert first[0]["wells"] == 3
    assert first[0]["calendar_block_months"] == 2
    assert first[0]["ci_low_bbl"] == pytest.approx(5)
    assert first[0]["ci_high_bbl"] == pytest.approx(5)
    assert first[1]["ci_low_bbl"] == pytest.approx(-2)
    with pytest.raises(ValueError, match="shape"):
        bootstrap_paired_improvement(
            wells, months, improvement[:-1], ["better", "worse"], 3
        )


def test_comparison_rejects_missing_model_for_test_origin(tmp_path):
    output = tmp_path / "final"
    output.mkdir()
    common = {
        "api_number": "1", "origin_month": date(2024, 1, 1),
        "target_start_month": date(2024, 4, 1),
        "target_end_month": date(2024, 6, 1),
        "horizon_months": 3, "target_split": "test",
        "origin_oil_bbl": 100.0, "actual_oil_bbl": 200.0,
        "forecast_oil_bbl": 190.0,
    }
    baseline = [
        {**common, "model": model, "first_year": 2024,
         "observed_age_months": 0}
        for model in ("persistence", "trailing3", "exponential", "hyperbolic")
    ]
    ml = [{**common, "model": "xgboost_direct", "vintage": 2024,
           "age_months": 0}]
    pq.write_table(pa.Table.from_pylist(baseline),
                   output / "test_baseline_predictions.parquet")
    pq.write_table(pa.Table.from_pylist(ml),
                   output / "test_ml_predictions.parquet")
    con = duckdb.connect()
    with pytest.raises(ValueError, match="unequal held-out origins"):
        create_views(con, output)
    con.close()


def test_lock_protocol_has_validation_selected_models():
    assert SELECTED == {
        "3": "xgboost_direct", "6": "xgboost_direct",
        "12": "xgboost_hybrid",
    }
