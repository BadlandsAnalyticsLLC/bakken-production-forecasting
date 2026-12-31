"""Train direct and exponential-residual XGBoost models without test outcomes."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import xgboost as xgb
from sklearn.metrics import mean_absolute_error

from bakken_production.audit import file_hash
from bakken_production.gold import DELAY_DAYS

GOLD = Path("data/processed/gold/bakken_oil")
BASELINES = Path("data/processed/baselines")
OUTPUT = Path("data/processed/ml_xgboost")
MODELS = Path("models/xgboost")
SEED = 42
VERSION = "1"
HORIZONS = (3, 6, 12)
APPROACHES = ("direct", "hybrid")
CATEGORY_LIMITS = {
    "company": 20, "first_operator": 20, "field_name": 40, "county": 12,
}
BASE_NUMERIC = (
    "observed_age_months", "first_year", "oil_bbl", "gas_mcf",
    "water_bbl", "producing_days", "latitude", "longitude",
    "section", "township", "range", "historical_cumulative_oil_bbl",
    "historical_valid_oil_months", "historical_absent_months",
    "historical_reported_zero_months", "historical_invalid_months",
    "gas_oil_ratio_mcf_bbl", "water_cut", "months_since_positive_oil",
)
LAG_NUMERIC = tuple(
    f"lag{lag}_{name}"
    for lag in (1, 2, 3, 6, 12)
    for name in ("oil_bbl", "gas_mcf", "water_bbl", "producing_days")
)
TRAILING_NUMERIC = tuple(
    f"trailing{window}_{stat}_{name}"
    for window in (3, 6, 12)
    for stat in ("sum", "avg", "valid")
    for name in ("oil_bbl", "gas_mcf", "water_bbl")
    if stat != "valid"
) + tuple(
    f"trailing{window}_valid_{name}_months"
    for window in (3, 6, 12)
    for name in ("oil_bbl", "gas_mcf", "water_bbl")
) + tuple(
    f"trailing{window}_{stat}_oil_bbl"
    for window in (3, 6, 12)
    for stat in ("min", "max", "stddev_samp")
)
NUMERIC_FEATURES = (
    BASE_NUMERIC + LAG_NUMERIC + TRAILING_NUMERIC
    + tuple(f"decline_vs_{lag}m" for lag in (1, 3, 6, 12))
)
FORBIDDEN_FEATURE_TOKENS = (
    "target", "future", "actual", "complete", "split", "source_",
    "api_number", "file_no", "production_month", "as_of_date",
)
SEARCH = (
    {"max_depth": 3, "min_child_weight": 10, "learning_rate": 0.05,
     "n_estimators": 300, "subsample": 0.8, "colsample_bytree": 0.8,
     "reg_lambda": 10.0},
    {"max_depth": 5, "min_child_weight": 10, "learning_rate": 0.05,
     "n_estimators": 350, "subsample": 0.8, "colsample_bytree": 0.8,
     "reg_lambda": 10.0},
    {"max_depth": 4, "min_child_weight": 5, "learning_rate": 0.03,
     "n_estimators": 450, "subsample": 0.9, "colsample_bytree": 0.9,
     "reg_lambda": 5.0},
)


def validate_feature_allowlist() -> None:
    names = NUMERIC_FEATURES + tuple(CATEGORY_LIMITS)
    if len(names) != len(set(names)):
        raise ValueError("Duplicate feature names")
    if any(token in name for name in names for token in FORBIDDEN_FEATURE_TOKENS):
        raise ValueError("Feature allowlist contains future or identifying data")


def check_inputs(gold: Path, baselines: Path) -> dict:
    gold_manifest = json.loads((gold / "manifest.json").read_text())
    for name in ("features", "labels"):
        if file_hash(gold / f"{name}.parquet") != gold_manifest["outputs"][name][
            "sha256"
        ]:
            raise ValueError(f"Gold checksum mismatch: {name}")
    base_manifest = json.loads((baselines / "manifest.json").read_text())
    if file_hash(baselines / "predictions.parquet") != base_manifest["outputs"][
        "predictions"
    ]:
        raise ValueError("Baseline prediction checksum mismatch")
    return {
        "gold_manifest_sha256": file_hash(gold / "manifest.json"),
        "baseline_manifest_sha256": file_hash(baselines / "manifest.json"),
        "gold_features_sha256": gold_manifest["outputs"]["features"]["sha256"],
        "gold_labels_sha256": gold_manifest["outputs"]["labels"]["sha256"],
        "baseline_predictions_sha256": base_manifest["outputs"]["predictions"],
    }


def load_horizon(gold: Path, baselines: Path, horizon: int) -> pd.DataFrame:
    """Read complete origins with train targets available by first val issue."""
    if horizon not in HORIZONS:
        raise ValueError(horizon)
    con = duckdb.connect()
    feature_path = str((gold / "features.parquet").resolve()).replace("'", "''")
    base_path = str((baselines / "predictions.parquet").resolve()).replace(
        "'", "''"
    )
    selected = ", ".join(f"f.{name}" for name in NUMERIC_FEATURES)
    categories = ", ".join(f"f.{name}" for name in CATEGORY_LIMITS)
    frame = con.execute(f"""
        WITH first_validation_issue AS (
            SELECT min(f2.as_of_date) AS issue_date
            FROM read_parquet('{feature_path}') f2
            JOIN read_parquet('{base_path}') b2
              ON f2.api_number = b2.api_number
             AND f2.production_month = b2.origin_month
            WHERE b2.model = 'exponential'
              AND b2.target_split = 'validation'
        )
        SELECT f.api_number, f.production_month AS origin_month,
               f.target_start_month, f.first_year AS vintage,
               f.as_of_date, cutoff.issue_date AS first_validation_issue_date,
               f.observed_age_months AS age_months,
               f.oil_bbl AS origin_oil_bbl,
               b.target_end_month, b.target_split, b.horizon_months,
               b.actual_oil_bbl, b.forecast_oil_bbl AS exponential_forecast,
               {selected}, {categories}
        FROM read_parquet('{feature_path}') f
        JOIN read_parquet('{base_path}') b
          ON f.api_number = b.api_number
         AND f.production_month = b.origin_month
        CROSS JOIN first_validation_issue cutoff
        WHERE b.model = 'exponential'
          AND b.target_complete
          AND b.target_split IN ('train', 'validation')
          AND b.horizon_months = {horizon}
          AND (b.target_split = 'validation' OR
               last_day(b.target_end_month)
                 + INTERVAL '{DELAY_DAYS} days' < cutoff.issue_date)
        ORDER BY b.target_split, f.api_number, f.production_month
    """).df()
    con.close()
    if frame.empty or set(frame["target_split"]) != {"train", "validation"}:
        raise ValueError(f"Missing train/validation data for {horizon} months")
    if frame.duplicated(["api_number", "origin_month"]).any():
        raise ValueError("Repeated eligible forecast origin")
    if not np.isfinite(frame["actual_oil_bbl"]).all():
        raise ValueError("Nonfinite target")
    return frame


def fit_vocabulary(train: pd.DataFrame) -> dict[str, list[str]]:
    """Choose top categories from training only, with stable tie-breaking."""
    vocab = {}
    for column, limit in CATEGORY_LIMITS.items():
        counts = train[column].dropna().astype(str).value_counts().to_dict()
        vocab[column] = [
            name for name, _ in sorted(
                counts.items(), key=lambda item: (-item[1], item[0])
            )[:limit]
        ]
    return vocab


def feature_names(vocab: dict[str, list[str]], hybrid: bool) -> list[str]:
    names = [*NUMERIC_FEATURES, "origin_calendar_month"]
    for column in CATEGORY_LIMITS:
        names.extend(f"{column}_category_{n}" for n in range(len(vocab[column])))
        names.append(f"{column}_other")
    if hybrid:
        names.append("exponential_forecast_bbl")
    return names


def design_matrix(
    frame: pd.DataFrame, vocab: dict[str, list[str]], hybrid: bool
) -> np.ndarray:
    """Encode current/past-only features; unseen categories map to other."""
    count = len(frame)
    names = feature_names(vocab, hybrid)
    matrix = np.zeros((count, len(names)), dtype=np.float32)
    n_numeric = len(NUMERIC_FEATURES)
    matrix[:, :n_numeric] = frame[list(NUMERIC_FEATURES)].astype(
        "float32"
    ).to_numpy()
    matrix[:, n_numeric] = pd.DatetimeIndex(frame["origin_month"]).month
    offset = n_numeric + 1
    rows = np.arange(count)
    for column in CATEGORY_LIMITS:
        lookup = {value: i for i, value in enumerate(vocab[column])}
        codes = frame[column].fillna("__MISSING__").astype(str).map(
            lookup
        ).fillna(len(vocab[column])).to_numpy(dtype=np.int32)
        matrix[rows, offset + codes] = 1.0
        offset += len(vocab[column]) + 1
    if hybrid:
        matrix[:, -1] = frame["exponential_forecast"].to_numpy(
            dtype=np.float32
        )
    if np.isinf(matrix).any():
        raise ValueError("Infinite feature value")
    return matrix


def production_prediction(
    raw_prediction: np.ndarray, approach: str,
    exponential_forecast: np.ndarray,
) -> np.ndarray:
    if approach == "direct":
        values = raw_prediction
    elif approach == "hybrid":
        values = exponential_forecast + raw_prediction
    else:
        raise ValueError(approach)
    result = np.maximum(values, 0.0).astype(np.float64)
    if not np.isfinite(result).all():
        raise ValueError("Nonfinite production prediction")
    return result


def _write_parquet_atomic(table: pa.Table, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(suffix=".parquet", dir=path.parent)
    os.close(fd)
    try:
        pq.write_table(table, temp, compression="zstd")
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def train(
    gold: Path = GOLD, baselines: Path = BASELINES,
    output: Path = OUTPUT, models: Path = MODELS,
) -> dict:
    """Small deterministic search; select on validation, fit on training only."""
    validate_feature_allowlist()
    inputs = check_inputs(gold, baselines)
    output.mkdir(parents=True, exist_ok=True)
    models.mkdir(parents=True, exist_ok=True)
    all_predictions = []
    search_rows = []
    selected = {}
    first_issue = None
    for horizon in HORIZONS:
        frame = load_horizon(gold, baselines, horizon)
        horizon_issue = frame["first_validation_issue_date"].iloc[0]
        if first_issue is None:
            first_issue = horizon_issue
        elif horizon_issue != first_issue:
            raise ValueError("Inconsistent first validation issue date")
        is_train = frame["target_split"].eq("train").to_numpy()
        train_frame, val_frame = frame.loc[is_train], frame.loc[~is_train]
        vocabulary = fit_vocabulary(train_frame)
        y_train = train_frame["actual_oil_bbl"].to_numpy(dtype=np.float32)
        y_val = val_frame["actual_oil_bbl"].to_numpy(dtype=np.float64)
        base_train = train_frame["exponential_forecast"].to_numpy(
            dtype=np.float32
        )
        base_val = val_frame["exponential_forecast"].to_numpy(
            dtype=np.float64
        )
        horizon_details = {}
        for approach in APPROACHES:
            hybrid = approach == "hybrid"
            x_train = design_matrix(train_frame, vocabulary, hybrid)
            x_val = design_matrix(val_frame, vocabulary, hybrid)
            labels_train = y_train - base_train if hybrid else y_train
            labels_val = (y_val - base_val).astype(np.float32) if hybrid else (
                y_val.astype(np.float32)
            )
            best = None
            for search_id, config in enumerate(SEARCH):
                estimator = xgb.XGBRegressor(
                    objective="reg:squarederror", tree_method="hist",
                    eval_metric="mae", early_stopping_rounds=25,
                    random_state=SEED, n_jobs=4, **config,
                )
                start = time.perf_counter()
                estimator.fit(
                    x_train, labels_train,
                    eval_set=[(x_val, labels_val)], verbose=False,
                )
                elapsed = time.perf_counter() - start
                raw_val = estimator.predict(x_val)
                forecast_val = production_prediction(raw_val, approach, base_val)
                validation_mae = float(mean_absolute_error(y_val, forecast_val))
                entry = {
                    "horizon_months": horizon, "approach": approach,
                    "search_id": search_id, "seed": SEED,
                    "train_origins": len(train_frame),
                    "validation_origins": len(val_frame),
                    "validation_mae_bbl": validation_mae,
                    "training_seconds": elapsed,
                    "best_iteration": int(estimator.best_iteration),
                    "trees_used": int(estimator.best_iteration) + 1,
                    **config,
                }
                search_rows.append(entry)
                if best is None or validation_mae < best["validation_mae_bbl"]:
                    best = {**entry, "estimator": estimator}
            assert best is not None
            model_path = models / f"{approach}_{horizon}m.json"
            best["estimator"].save_model(model_path)
            raw_train = best["estimator"].predict(x_train)
            raw_val = best["estimator"].predict(x_val)
            forecasts = np.empty(len(frame), dtype=np.float64)
            forecasts[is_train] = production_prediction(
                raw_train, approach, base_train
            )
            forecasts[~is_train] = production_prediction(
                raw_val, approach, base_val
            )
            predicted = frame[[
                "api_number", "origin_month", "target_start_month",
                "target_end_month", "target_split", "horizon_months",
                "vintage", "age_months", "origin_oil_bbl",
                "actual_oil_bbl", "exponential_forecast",
            ]].copy()
            predicted["model"] = f"xgboost_{approach}"
            predicted["forecast_oil_bbl"] = forecasts
            all_predictions.append(predicted)
            importances = best["estimator"].get_booster().get_score(
                importance_type="gain"
            )
            importance_rows = [
                {"horizon_months": horizon, "approach": approach,
                 "feature": name, "gain": float(importances.get(f"f{i}", 0.0))}
                for i, name in enumerate(feature_names(vocabulary, hybrid))
            ]
            _write_parquet_atomic(
                pa.Table.from_pylist(importance_rows),
                output / f"importance_{approach}_{horizon}m.parquet",
            )
            detail = {
                key: value for key, value in best.items() if key != "estimator"
            }
            detail.update({
                "model_file": str(model_path),
                "model_sha256": file_hash(model_path),
                "feature_names": feature_names(vocabulary, hybrid),
                "category_vocabulary": vocabulary,
            })
            horizon_details[approach] = detail
        selected[str(horizon)] = horizon_details
    combined = pd.concat(all_predictions, ignore_index=True)
    if combined.duplicated([
        "api_number", "origin_month", "horizon_months", "model"
    ]).any() or set(combined["target_split"]) != {"train", "validation"}:
        raise ValueError("Duplicate or test-period ML prediction")
    if not np.isfinite(combined["forecast_oil_bbl"]).all() or (
        combined["forecast_oil_bbl"] < 0
    ).any():
        raise ValueError("Invalid production forecast")
    combined = combined.sort_values(
        ["horizon_months", "target_split", "api_number", "origin_month",
         "model"],
    )
    _write_parquet_atomic(
        pa.Table.from_pandas(combined, preserve_index=False),
        output / "predictions.parquet",
    )
    _write_parquet_atomic(
        pa.Table.from_pylist(search_rows), output / "search_results.parquet"
    )
    result = {
        "version": VERSION, "created_utc": datetime.now(UTC).isoformat(),
        "seed": SEED, "xgboost_version": xgb.__version__,
        "selection_metric": "validation MAE on nonnegative oil forecasts",
        "first_validation_issue_date": str(first_issue.date()),
        "target_reporting_delay_days": DELAY_DAYS,
        "input_hashes": inputs, "selected_models": selected,
        "output_hashes": {
            name: file_hash(output / f"{name}.parquet")
            for name in ("predictions", "search_results")
        },
        "prediction_rows": len(combined),
    }
    fd, temp = tempfile.mkstemp(suffix=".json", dir=output)
    try:
        with os.fdopen(fd, "w") as handle:
            json.dump(result, handle, indent=2, default=str)
            handle.write("\n")
        os.replace(temp, output / "manifest.json")
    finally:
        Path(temp).unlink(missing_ok=True)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", type=Path, default=GOLD)
    parser.add_argument("--baselines", type=Path, default=BASELINES)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--models", type=Path, default=MODELS)
    args = parser.parse_args()
    result = train(args.gold, args.baselines, args.output, args.models)
    print(json.dumps({"prediction_rows": result["prediction_rows"],
                      "selected_models": {
                          horizon: {
                              approach: item["search_id"]
                              for approach, item in entries.items()
                          } for horizon, entries in result[
                              "selected_models"
                          ].items()
                      }}, indent=2))


if __name__ == "__main__":
    main()
