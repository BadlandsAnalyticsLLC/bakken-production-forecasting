"""Freeze the held-out protocol, then score fixed models on 2024–2025."""

from __future__ import annotations

import argparse
import json
import math
import os
import tempfile
from collections import deque
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import xgboost as xgb

from bakken_production.audit import file_hash
from bakken_production.baselines import (
    PARAM_SCHEMA,
    PRED_SCHEMA,
    ParquetSink,
    fit_decline,
    forecast_volume,
    month_index,
    simple_rates,
    simple_volume,
)
from bakken_production.xgboost_forecasting import (
    CATEGORY_LIMITS,
    NUMERIC_FEATURES,
    design_matrix,
    feature_names,
    production_prediction,
    validate_feature_allowlist,
)

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data/raw/monthly_production"
SILVER = ROOT / "data/processed/silver/production"
GOLD = ROOT / "data/processed/gold/bakken_oil"
BASELINES = ROOT / "data/processed/baselines"
ML = ROOT / "data/processed/ml_xgboost"
OUTPUT = ROOT / "data/processed/final_evaluation"
LOCK = ROOT / "reports/final_evaluation_lock.json"
SELECTED = {"3": "xgboost_direct", "6": "xgboost_direct",
            "12": "xgboost_hybrid"}
HORIZONS = (3, 6, 12)
MODEL_NAMES = ("persistence", "trailing3", "exponential", "hyperbolic",
               "xgboost_direct", "xgboost_hybrid")
CI_SEED = 20261230
CI_REPLICATES = 1000
VERSION = "1"
CODE_FILES = (
    "src/bakken_production/baselines.py",
    "src/bakken_production/gold.py",
    "src/bakken_production/production_behavior.py",
    "src/bakken_production/xgboost_forecasting.py",
    "src/bakken_production/xgboost_evaluation.py",
    "src/bakken_production/final_forecasting.py",
    "src/bakken_production/final_evaluation.py",
)


def _atomic_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(suffix=".json", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True, default=str)
            handle.write("\n")
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def _verify_manifest_files(folder: Path, manifest_name: str,
                           mapping: dict[str, str]) -> dict[str, str]:
    manifest_path = folder / manifest_name
    hashes = {manifest_name: file_hash(manifest_path)}
    for file_name, expected in mapping.items():
        path = folder / file_name
        actual = file_hash(path)
        if actual != expected:
            raise ValueError(f"Checksum mismatch: {path}")
        hashes[file_name] = actual
    return hashes


def input_hashes() -> dict:
    """Verify every existing input without interpreting held-out outcomes."""
    raw_sidecars = sorted(RAW.glob("*.json"))
    silver_manifests = sorted(SILVER.glob("year=*/*.json"))
    if len(raw_sidecars) != 128 or len(silver_manifests) != 128:
        raise ValueError("Expected 128 raw and 128 silver workbooks")
    raw_hashes = {}
    for sidecar in raw_sidecars:
        recorded = json.loads(sidecar.read_text())["sha256"]
        workbook = sidecar.with_suffix(".xlsx")
        if file_hash(workbook) != recorded:
            raise ValueError(f"Raw checksum mismatch: {workbook}")
        raw_hashes[workbook.name] = recorded
    silver_hashes = {}
    for sidecar in silver_manifests:
        recorded = json.loads(sidecar.read_text())["parquet_sha256"]
        parquet = sidecar.with_suffix(".parquet")
        if file_hash(parquet) != recorded:
            raise ValueError(f"Silver checksum mismatch: {parquet}")
        silver_hashes[str(parquet.relative_to(SILVER))] = recorded
    gold_manifest = json.loads((GOLD / "manifest.json").read_text())
    gold = _verify_manifest_files(GOLD, "manifest.json", {
        f"{name}.parquet": gold_manifest["outputs"][name]["sha256"]
        for name in ("features", "labels")
    })
    baseline_manifest = json.loads((BASELINES / "manifest.json").read_text())
    baseline = _verify_manifest_files(BASELINES, "manifest.json", {
        f"{name}.parquet": sha
        for name, sha in baseline_manifest["outputs"].items()
    } | {
        f"{name}.parquet": sha
        for name, sha in baseline_manifest.get("evaluation_outputs", {}).items()
    })
    ml_manifest = json.loads((ML / "manifest.json").read_text())
    ml = _verify_manifest_files(ML, "manifest.json", {
        f"{name}.parquet": sha
        for name, sha in ml_manifest["output_hashes"].items()
    } | {
        f"{name}.parquet": sha
        for name, sha in ml_manifest.get("evaluation_outputs", {}).items()
    })
    for horizon, approaches in ml_manifest["selected_models"].items():
        for approach, config in approaches.items():
            model_path = ROOT / config["model_file"]
            actual = file_hash(model_path)
            if actual != config["model_sha256"]:
                raise ValueError(f"Model checksum mismatch: {model_path}")
            ml[f"model_{approach}_{horizon}m"] = actual
            importance = ML / f"importance_{approach}_{horizon}m.parquet"
            ml[f"importance_{approach}_{horizon}m"] = file_hash(importance)
    return {
        "raw": raw_hashes, "silver": silver_hashes,
        "gold": gold, "baselines": baseline, "machine_learning": ml,
        "code": {name: file_hash(ROOT / name) for name in CODE_FILES},
        "pyproject": file_hash(ROOT / "pyproject.toml"),
    }


def protocol() -> dict:
    validate_feature_allowlist()
    ml_manifest = json.loads((ML / "manifest.json").read_text())
    gold_manifest = json.loads((GOLD / "manifest.json").read_text())
    if gold_manifest["reporting_delay_days"] != 45:
        raise ValueError("Unexpected gold reporting delay")
    if ml_manifest["target_reporting_delay_days"] != 45:
        raise ValueError("Unexpected ML reporting delay")
    return {
        "version": VERSION,
        "selected_primary_models": SELECTED,
        "all_models": MODEL_NAMES,
        "horizons_months": HORIZONS,
        "test_target_start": "2024-01-01",
        "test_target_end": "2025-12-01",
        "require_complete_target_window": True,
        "reporting_delay_days_assumed": 45,
        "metrics": {
            "mae_bbl": "mean(abs(forecast-actual))",
            "rmse_bbl": "sqrt(mean((forecast-actual)^2))",
            "wape_pct": "100*sum(abs(forecast-actual))/sum(actual)",
            "signed_bias_pct": "100*sum(forecast-actual)/sum(actual)",
            "relative_reduction_pct": "100*(1-ml_error/comparator_error)",
            "portfolio_unit": "first target month, same origins per model",
        },
        "ci": {
            "method": "paired two-way well and circular calendar-block bootstrap",
            "estimand": "mean paired absolute-error improvement (baseline minus model)",
            "replicates": CI_REPLICATES,
            "seed": CI_SEED,
            "calendar_block_length_rule": "min(horizon, max(2, floor(T/2)))",
            "confidence_level": 0.95,
        },
        "illustrative_case_rule": (
            "For the preselected 3-month model, order wells with at least "
            "six complete test origins and positive total actual oil by "
            "well-level WAPE and stable API hash; select p10 and p90 indices."
        ),
        "ml_feature_names": list(NUMERIC_FEATURES),
        "ml_category_limits": CATEGORY_LIMITS,
        "selected_training_configs": {
            horizon: {
                approach: {
                    key: value for key, value in config.items()
                    if key not in ("category_vocabulary", "feature_names")
                }
                for approach, config in approaches.items()
            }
            for horizon, approaches in ml_manifest["selected_models"].items()
        },
    }


def freeze(lock_path: Path = LOCK) -> dict:
    """Write a reviewable, immutable protocol before scoring test labels."""
    new = {"protocol": protocol(), "input_hashes": input_hashes()}
    if lock_path.exists():
        old = json.loads(lock_path.read_text())
        if {key: old[key] for key in new} != json.loads(
            json.dumps(new, default=str)
        ):
            raise ValueError("Existing lock differs; do not silently refreeze")
        return old
    new["locked_utc"] = datetime.now(UTC).isoformat()
    _atomic_json(lock_path, new)
    return new


def verify_lock(lock_path: Path = LOCK) -> dict:
    if not lock_path.exists():
        raise FileNotFoundError("Freeze the protocol before scoring test outcomes")
    lock = json.loads(lock_path.read_text())
    if lock["protocol"] != json.loads(json.dumps(protocol(), default=str)):
        raise ValueError("Frozen protocol changed")
    if lock["input_hashes"] != input_hashes():
        raise ValueError("Frozen inputs changed")
    return lock


def _sql_path(path: Path) -> str:
    return str(path.resolve()).replace("'", "''")


def predict_origin(
    history: list[tuple[date, float]], target_start: date,
    horizon: int, fits: dict[str, dict] | None = None,
) -> tuple[dict[str, tuple[float, str, str, bool]], dict[str, dict]]:
    """Apply the unchanged baseline equations to a single forecast origin."""
    origin, oil = history[-1]
    persistence, moving, moving_complete = simple_rates(history, origin)
    forecasts = {
        "persistence": (
            simple_volume(persistence, target_start, horizon),
            "persistence", "not_applicable", False,
        ),
        "trailing3": (
            simple_volume(moving, target_start, horizon),
            "trailing3" if moving_complete else "persistence",
            "complete" if moving_complete else "incomplete_trailing_window",
            not moving_complete,
        ),
    }
    if fits is None:
        fits = {}
        for name in ("exponential", "hyperbolic"):
            fits[name] = (
                {"status": "zero_origin", "n_fit": 0}
                if oil == 0 else fit_decline(history, name)
            )
    for name in ("exponential", "hyperbolic"):
        fit = fits[name]
        if fit["status"] == "fitted":
            forecasts[name] = (
                forecast_volume(
                    name, fit, fit["first_fit_month"],
                    target_start, horizon,
                ), name, "fitted", False,
            )
        else:
            forecasts[name] = (
                simple_volume(moving, target_start, horizon),
                "trailing3" if moving_complete else "persistence",
                fit["status"], True,
            )
    return forecasts, fits


def score_baselines(output: Path = OUTPUT) -> dict:
    """Stream complete test origins, retaining all valid prior well history."""
    output.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("SET memory_limit = '2GB'")
    con.execute("SET threads = 4")
    query = f"""
        SELECT f.api_number, f.production_month, f.first_year,
               f.observed_age_months, f.oil_bbl, f.target_start_month,
               l.target_end_month, l.horizon_months, l.target_split,
               l.target_complete, l.cumulative_future_oil_bbl
        FROM read_parquet('{_sql_path(GOLD / 'features.parquet')}') f
        LEFT JOIN (
            SELECT * FROM read_parquet('{_sql_path(GOLD / 'labels.parquet')}')
            WHERE target_split = 'test' AND target_complete
        ) l ON f.api_number = l.api_number
           AND f.production_month = l.origin_month
        ORDER BY f.api_number, f.production_month, l.horizon_months
    """
    cursor = con.execute(query)
    pred = ParquetSink(output / "test_baseline_predictions.parquet", PRED_SCHEMA)
    params = ParquetSink(output / "test_baseline_fits.parquet", PARAM_SCHEMA)
    current_api = None
    current_origin = None
    history: deque[tuple[date, float]] = deque()
    cached: dict[int, dict] = {}
    origin_fits: dict[str, dict] | None = None
    origin_count = 0
    for batch in iter(lambda: cursor.fetchmany(8192), []):
        for (api, origin, first_year, age, oil, target_start,
             target_end, horizon, split, complete, actual) in batch:
            if api != current_api:
                current_api = api
                current_origin = None
                history.clear()
            if origin != current_origin:
                current_origin = origin
                history.append((origin, float(oil)))
                while month_index(origin) - month_index(history[0][0]) >= 12:
                    history.popleft()
                cached = {}
                origin_fits = None
                if horizon is not None:
                    origin_count += 1
            if horizon is None:
                continue
            if not complete or split != "test" or actual is None:
                raise ValueError("Unexpected incomplete or non-test label")
            if target_start < date(2024, 1, 1) or target_end > date(2025, 12, 1):
                raise ValueError("Target crosses held-out window")
            if horizon not in cached:
                first_horizon = origin_fits is None
                forecasts, origin_fits = predict_origin(
                    list(history), target_start, horizon, origin_fits
                )
                cached[horizon] = forecasts
                if first_horizon:
                    for name, fit in origin_fits.items():
                        params.add({
                            "api_number": api, "origin_month": origin,
                            "model": name, "status": fit["status"],
                            "n_fit": fit["n_fit"],
                            "first_fit_month": fit.get("first_fit_month"),
                            "last_fit_month": fit.get("last_fit_month"),
                            "q0_bbl_per_day": fit.get("q0_bbl_per_day"),
                            "decline_per_month": fit.get("decline_per_month"),
                            "arps_b": fit.get("arps_b"),
                        })
            for name, (forecast, method, status, fallback) in cached[
                horizon
            ].items():
                if not math.isfinite(forecast) or forecast < 0:
                    raise ValueError("Invalid held-out baseline forecast")
                pred.add({
                    "api_number": api, "origin_month": origin,
                    "target_start_month": target_start,
                    "target_end_month": target_end,
                    "horizon_months": horizon, "target_split": split,
                    "first_year": first_year, "observed_age_months": age,
                    "origin_oil_bbl": oil, "model": name,
                    "method_used": method, "fit_status": status,
                    "fallback": fallback, "forecast_oil_bbl": forecast,
                    "target_complete": complete, "actual_oil_bbl": actual,
                })
    pred.close()
    params.close()
    con.close()
    return {"origins": origin_count, "baseline_prediction_rows": pred.count,
            "fit_rows": params.count}


def _test_horizon_frame(horizon: int, output: Path) -> pd.DataFrame:
    con = duckdb.connect()
    selected = ", ".join(f"f.{name}" for name in NUMERIC_FEATURES)
    categories = ", ".join(f"f.{name}" for name in CATEGORY_LIMITS)
    frame = con.execute(f"""
        SELECT f.api_number, f.production_month AS origin_month,
               f.target_start_month, f.first_year AS vintage,
               f.observed_age_months AS age_months,
               f.oil_bbl AS origin_oil_bbl,
               b.target_end_month, b.target_split, b.horizon_months,
               b.actual_oil_bbl, b.forecast_oil_bbl AS exponential_forecast,
               {selected}, {categories}
        FROM read_parquet('{_sql_path(GOLD / 'features.parquet')}') f
        JOIN read_parquet('{_sql_path(output / 'test_baseline_predictions.parquet')}') b
          ON f.api_number = b.api_number
         AND f.production_month = b.origin_month
        WHERE b.model = 'exponential' AND b.target_complete
          AND b.target_split = 'test' AND b.horizon_months = {horizon}
        ORDER BY f.api_number, f.production_month
    """).df()
    con.close()
    if frame.empty or frame.duplicated(["api_number", "origin_month"]).any():
        raise ValueError(f"Missing or repeated held-out origins: {horizon}")
    return frame


def score_xgboost(output: Path = OUTPUT) -> int:
    manifest = json.loads((ML / "manifest.json").read_text())
    rows = []
    for horizon in HORIZONS:
        frame = _test_horizon_frame(horizon, output)
        baseline = frame["exponential_forecast"].to_numpy(dtype=np.float64)
        for approach in ("direct", "hybrid"):
            config = manifest["selected_models"][str(horizon)][approach]
            vocabulary = config["category_vocabulary"]
            expected = config["feature_names"]
            if feature_names(vocabulary, approach == "hybrid") != expected:
                raise ValueError("Frozen feature order changed")
            matrix = design_matrix(frame, vocabulary, approach == "hybrid")
            estimator = xgb.XGBRegressor()
            estimator.load_model(ROOT / config["model_file"])
            raw = estimator.predict(matrix)
            forecast = production_prediction(raw, approach, baseline)
            predicted = frame[[
                "api_number", "origin_month", "target_start_month",
                "target_end_month", "target_split", "horizon_months",
                "vintage", "age_months", "origin_oil_bbl",
                "actual_oil_bbl", "exponential_forecast",
            ]].copy()
            predicted["model"] = f"xgboost_{approach}"
            predicted["forecast_oil_bbl"] = forecast
            rows.append(predicted)
    combined = pd.concat(rows, ignore_index=True).sort_values(
        ["horizon_months", "api_number", "origin_month", "model"]
    )
    if set(combined["target_split"]) != {"test"} or combined.duplicated(
        ["api_number", "origin_month", "horizon_months", "model"]
    ).any():
        raise ValueError("Invalid held-out ML prediction keys")
    path = output / "test_ml_predictions.parquet"
    fd, temp = tempfile.mkstemp(suffix=".parquet", dir=output)
    os.close(fd)
    try:
        pq.write_table(pa.Table.from_pandas(combined, preserve_index=False),
                       temp, compression="zstd")
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)
    return len(combined)


def score(lock_path: Path = LOCK, output: Path = OUTPUT) -> dict:
    lock = verify_lock(lock_path)
    output.mkdir(parents=True, exist_ok=True)
    counts = score_baselines(output)
    counts["ml_prediction_rows"] = score_xgboost(output)
    result = {
        "lock_sha256": file_hash(lock_path),
        "locked_utc": lock["locked_utc"],
        "scored_utc": datetime.now(UTC).isoformat(),
        "counts": counts,
        "output_hashes": {
            name: file_hash(output / f"{name}.parquet")
            for name in ("test_baseline_predictions", "test_baseline_fits",
                         "test_ml_predictions")
        },
    }
    _atomic_json(output / "manifest.json", result)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("freeze", "score"))
    parser.add_argument("--lock", type=Path, default=LOCK)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    result = (freeze(args.lock) if args.command == "freeze"
              else score(args.lock, args.output))
    print(json.dumps({
        "command": args.command,
        "locked_utc": result.get("locked_utc"),
        "counts": result.get("counts"),
    }, indent=2))


if __name__ == "__main__":
    main()
