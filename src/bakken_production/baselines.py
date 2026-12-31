"""Reproducible train/validation oil baselines; final test labels stay untouched."""

from __future__ import annotations

import argparse
import calendar
import json
import math
import os
import tempfile
from collections import deque
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from scipy.optimize import least_squares

from bakken_production.audit import file_hash

GOLD = Path("data/processed/gold/bakken_oil")
OUTPUT = Path("data/processed/baselines")
VERSION = "1"
MODELS = ("persistence", "trailing3", "exponential", "hyperbolic")
MIN_HISTORY = {"exponential": 4, "hyperbolic": 6}
Q_BOUNDS = (0.001, 100_000.0)  # bbl/calendar day at first fitted month
D_BOUNDS = (0.0, 0.5)  # nominal decline per calendar month
B_BOUNDS = (0.05, 2.0)  # Arps hyperbolic exponent


def month_index(value: date) -> int:
    return value.year * 12 + value.month


def add_months(value: date, months: int) -> date:
    index = month_index(value) - 1 + months
    return date(index // 12, index % 12 + 1, 1)


def days(value: date) -> int:
    return calendar.monthrange(value.year, value.month)[1]


def exponential_rate(q0: float, decline: float, months: np.ndarray) -> np.ndarray:
    """Exponential daily rate, with nonnegative time and constrained parameters."""
    return q0 * np.exp(-decline * np.asarray(months, dtype=float))


def hyperbolic_rate(
    q0: float, decline: float, exponent: float, months: np.ndarray
) -> np.ndarray:
    """Arps hyperbolic daily rate with q0/(1+b*D*t)^(1/b)."""
    t = np.asarray(months, dtype=float)
    return q0 * np.exp(-np.log1p(exponent * decline * t) / exponent)


def fit_decline(
    history: list[tuple[date, float]], model: str
) -> dict:
    """Fit positive daily rates from at most 12 prior/current calendar months."""
    if model not in MIN_HISTORY:
        raise ValueError(model)
    positive = [(month, oil / days(month)) for month, oil in history if oil > 0]
    if len(positive) < MIN_HISTORY[model]:
        return {"status": "insufficient_history", "n_fit": len(positive)}
    first = positive[0][0]
    t = np.array([month_index(m) - month_index(first) for m, _ in positive])
    y = np.array([rate for _, rate in positive], dtype=float)
    if not np.all(np.isfinite(y)) or np.max(y) > Q_BOUNDS[1]:
        return {"status": "rate_out_of_bounds", "n_fit": len(positive)}
    scale = max(float(np.median(y)), 1.0)
    q_init = float(np.clip(y[0], *Q_BOUNDS))
    d_init = float(np.clip(
        max(0.0, math.log(y[0] / y[-1]) / max(t[-1], 1)),
        D_BOUNDS[0], D_BOUNDS[1],
    ))
    try:
        if model == "exponential":
            result = least_squares(
                lambda p: (exponential_rate(p[0], p[1], t) - y) / scale,
                [q_init, d_init],
                bounds=([Q_BOUNDS[0], D_BOUNDS[0]],
                        [Q_BOUNDS[1], D_BOUNDS[1]]),
                max_nfev=80,
            )
            q0, decline = map(float, result.x)
            exponent = None
        else:
            result = least_squares(
                lambda p: (hyperbolic_rate(p[0], p[1], p[2], t) - y)
                / scale,
                [q_init, d_init, 0.7],
                bounds=([Q_BOUNDS[0], D_BOUNDS[0], B_BOUNDS[0]],
                        [Q_BOUNDS[1], D_BOUNDS[1], B_BOUNDS[1]]),
                max_nfev=100,
            )
            q0, decline, exponent = map(float, result.x)
        if not result.success or not np.all(np.isfinite(result.x)):
            return {"status": "optimizer_failed", "n_fit": len(positive)}
    except (ValueError, FloatingPointError, OverflowError):
        return {"status": "numerical_failure", "n_fit": len(positive)}
    return {
        "status": "fitted", "n_fit": len(positive),
        "first_fit_month": first, "last_fit_month": positive[-1][0],
        "q0_bbl_per_day": q0, "decline_per_month": decline,
        "arps_b": exponent,
    }


def forecast_volume(
    model: str, fit: dict, first_fit_month: date,
    target_start: date, horizon: int,
) -> float:
    """Sum modeled calendar-day volumes over the exact gold target months."""
    result = 0.0
    for step in range(horizon):
        target = add_months(target_start, step)
        t = month_index(target) - month_index(first_fit_month)
        if model == "exponential":
            rate = exponential_rate(
                fit["q0_bbl_per_day"], fit["decline_per_month"], t
            )
        else:
            rate = hyperbolic_rate(
                fit["q0_bbl_per_day"], fit["decline_per_month"],
                fit["arps_b"], t,
            )
        result += float(rate) * days(target)
    return result


def simple_rates(
    history: list[tuple[date, float]], origin: date,
) -> tuple[float, float, bool]:
    """Return persistence and 3-calendar-month average daily rates."""
    latest = history[-1][1] / days(origin)
    by_month = {month_index(m): oil / days(m) for m, oil in history}
    indices = [month_index(origin) - n for n in (0, 1, 2)]
    complete = all(index in by_month for index in indices)
    moving = sum(by_month[index] for index in indices) / 3 if complete else latest
    return latest, moving, complete


def simple_volume(rate: float, target_start: date, horizon: int) -> float:
    return rate * sum(days(add_months(target_start, n)) for n in range(horizon))


PRED_SCHEMA = pa.schema([
    ("api_number", pa.string()), ("origin_month", pa.date32()),
    ("target_start_month", pa.date32()), ("target_end_month", pa.date32()),
    ("horizon_months", pa.int16()), ("target_split", pa.string()),
    ("first_year", pa.int16()), ("observed_age_months", pa.int16()),
    ("origin_oil_bbl", pa.float64()),
    ("model", pa.string()), ("method_used", pa.string()),
    ("fit_status", pa.string()), ("fallback", pa.bool_()),
    ("forecast_oil_bbl", pa.float64()),
    ("target_complete", pa.bool_()), ("actual_oil_bbl", pa.float64()),
])
PARAM_SCHEMA = pa.schema([
    ("api_number", pa.string()), ("origin_month", pa.date32()),
    ("model", pa.string()), ("status", pa.string()),
    ("n_fit", pa.int16()), ("first_fit_month", pa.date32()),
    ("last_fit_month", pa.date32()),
    ("q0_bbl_per_day", pa.float64()),
    ("decline_per_month", pa.float64()), ("arps_b", pa.float64()),
])


class ParquetSink:
    def __init__(self, path: Path, schema: pa.Schema):
        fd, name = tempfile.mkstemp(suffix=".parquet", dir=path.parent)
        os.close(fd)
        self.temp = Path(name)
        self.path = path
        self.schema = schema
        self.writer = pq.ParquetWriter(self.temp, schema, compression="zstd")
        self.rows: list[dict] = []
        self.count = 0

    def add(self, row: dict) -> None:
        self.rows.append(row)
        if len(self.rows) >= 8192:
            self.flush()

    def flush(self) -> None:
        if self.rows:
            self.writer.write_table(pa.Table.from_pylist(self.rows, schema=self.schema))
            self.count += len(self.rows)
            self.rows.clear()

    def close(self) -> None:
        self.flush()
        self.writer.close()
        os.replace(self.temp, self.path)


def create_predictions(gold: Path, output: Path) -> dict:
    """Stream origins and fit only through each origin; never query test labels."""
    output.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("SET memory_limit = '2GB'")
    con.execute("SET threads = 4")
    features = str((gold / "features.parquet").resolve()).replace("'", "''")
    labels = str((gold / "labels.parquet").resolve()).replace("'", "''")
    query = f"""
        SELECT f.api_number, f.production_month, f.first_year,
               f.observed_age_months, f.oil_bbl, f.target_start_month,
               l.target_end_month, l.horizon_months, l.target_split,
               l.target_complete, l.cumulative_future_oil_bbl
        FROM read_parquet('{features}') f
        LEFT JOIN (
            SELECT * FROM read_parquet('{labels}')
            WHERE target_split IN ('train', 'validation')
        ) l ON f.api_number = l.api_number
           AND f.production_month = l.origin_month
        WHERE f.production_month <= DATE '2023-12-01'
        ORDER BY f.api_number, f.production_month, l.horizon_months
    """
    cursor = con.execute(query)
    pred = ParquetSink(output / "predictions.parquet", PRED_SCHEMA)
    params = ParquetSink(output / "fitted_parameters.parquet", PARAM_SCHEMA)
    current_api = None
    current_origin = None
    history: deque[tuple[date, float]] = deque()
    origin_forecasts: dict = {}
    origin_fits: dict = {}
    origin_rates: tuple = ()
    origins = 0
    while batch := cursor.fetchmany(8192):
        for (api, origin, first_year, age, oil, target_start,
             target_end, horizon, split, complete, actual) in batch:
            if api != current_api:
                current_api = api
                current_origin = None
                history.clear()
            if origin != current_origin:
                current_origin = origin
                history.append((origin, oil))
                while month_index(origin) - month_index(history[0][0]) >= 12:
                    history.popleft()
                origin_forecasts = {}
                if horizon is not None:
                    origins += 1
                    origin_rates = simple_rates(list(history), origin)
                    origin_fits = {}
                    for model in ("exponential", "hyperbolic"):
                        fit = (
                            {"status": "zero_origin", "n_fit": 0}
                            if oil == 0 else fit_decline(list(history), model)
                        )
                        origin_fits[model] = fit
                        params.add({
                            "api_number": api, "origin_month": origin,
                            "model": model, "status": fit["status"],
                            "n_fit": fit["n_fit"],
                            "first_fit_month": fit.get("first_fit_month"),
                            "last_fit_month": fit.get("last_fit_month"),
                            "q0_bbl_per_day": fit.get("q0_bbl_per_day"),
                            "decline_per_month": fit.get("decline_per_month"),
                            "arps_b": fit.get("arps_b"),
                        })
            if horizon is None:
                continue
            if horizon not in origin_forecasts:
                persistence, moving, moving_complete = origin_rates
                forecasts = {
                    "persistence": (simple_volume(persistence, target_start, horizon),
                                    "persistence", "not_applicable", False),
                    "trailing3": (simple_volume(moving, target_start, horizon),
                                  "trailing3" if moving_complete else "persistence",
                                  "complete" if moving_complete else
                                  "incomplete_trailing_window", not moving_complete),
                }
                for model, fit in origin_fits.items():
                    if fit["status"] == "fitted":
                        forecast = forecast_volume(
                            model, fit, fit["first_fit_month"],
                            target_start, horizon,
                        )
                        forecasts[model] = (forecast, model, "fitted", False)
                    else:
                        method = "trailing3" if moving_complete else "persistence"
                        forecasts[model] = (
                            simple_volume(moving, target_start, horizon),
                            method, fit["status"], True,
                        )
                origin_forecasts[horizon] = forecasts
            for model, (forecast, method, status, fallback) in (
                origin_forecasts[horizon].items()
            ):
                if not math.isfinite(forecast) or forecast < 0:
                    raise ValueError(f"Invalid forecast: {api} {origin} {model}")
                pred.add({
                    "api_number": api, "origin_month": origin,
                    "target_start_month": target_start,
                    "target_end_month": target_end,
                    "horizon_months": horizon, "target_split": split,
                    "first_year": first_year, "observed_age_months": age,
                    "origin_oil_bbl": oil, "model": model,
                    "method_used": method, "fit_status": status,
                    "fallback": fallback, "forecast_oil_bbl": forecast,
                    "target_complete": complete,
                    "actual_oil_bbl": actual,
                })
    pred.close()
    params.close()
    con.close()
    return {"origins": origins, "prediction_rows": pred.count,
            "parameter_rows": params.count}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", type=Path, default=GOLD)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    gold_manifest = args.gold / "manifest.json"
    source = json.loads(gold_manifest.read_text())
    for name in ("features", "labels"):
        expected = source["outputs"][name]["sha256"]
        if file_hash(args.gold / f"{name}.parquet") != expected:
            raise ValueError(f"Gold {name} checksum mismatch")
    gold_hash = file_hash(gold_manifest)
    prior_path = args.output / "manifest.json"
    if prior_path.exists():
        prior = json.loads(prior_path.read_text())
        if (prior.get("version") == VERSION
                and prior.get("gold_manifest_sha256") == gold_hash
                and all(
                    (args.output / f"{name}.parquet").exists()
                    and file_hash(args.output / f"{name}.parquet")
                    == prior.get("outputs", {}).get(name)
                    for name in ("predictions", "fitted_parameters")
                )):
            print(json.dumps({"skipped_verified": True,
                              **prior["counts"]}, indent=2))
            return
    counts = create_predictions(args.gold, args.output)
    manifest = {
        "version": VERSION,
        "created_utc": datetime.now(UTC).isoformat(),
        "gold_manifest_sha256": gold_hash,
        "counts": counts,
        "outputs": {
            name: file_hash(args.output / f"{name}.parquet")
            for name in ("predictions", "fitted_parameters")
        },
    }
    (args.output / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n"
    )
    print(json.dumps(counts, indent=2))


if __name__ == "__main__":
    main()
