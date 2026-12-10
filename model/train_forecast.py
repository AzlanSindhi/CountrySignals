"""Train and backtest a transparent county-level monthly crime-record forecast.

The model is intended for descriptive planning and portfolio demonstration. It
does not estimate individual risk or recommend policing activity.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import requests
from sklearn.ensemble import RandomForestRegressor


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
OUTPUT_PATH = ROOT / "public" / "model" / "forecast.json"
DATASET_ID = "icn6-v9z3"
API_URL = f"https://data.montgomerycountymd.gov/resource/{DATASET_ID}.json"
PORTAL_URL = f"https://data.montgomerycountymd.gov/d/{DATASET_ID}"
START_DATE = "2016-07-01"
HORIZON = 12
LAGS = (1, 2, 3, 6, 12)


def fetch_source_data() -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Fetch only source-side monthly grouped totals, never incident rows."""
    headers = {"Accept": "application/json", "User-Agent": "MontgomeryCrimeForecast/1.0"}
    token = __import__("os").environ.get("SOCRATA_APP_TOKEN")
    if token:
        headers["X-App-Token"] = token

    common = {"$where": f"start_date >= '{START_DATE}T00:00:00'", "$limit": "1000"}
    queries = [
        {
            **common,
            "$select": "date_trunc_ym(start_date) AS month, count(*) AS total_records",
            "$group": "month",
            "$order": "month ASC",
        },
        {
            **common,
            "$select": "date_trunc_ym(start_date) AS month, crimename1 AS crime_group, count(*) AS total_records",
            "$group": "month,crime_group",
            "$order": "month ASC",
        },
    ]
    fetched: list[list[dict[str, str]]] = []
    for params in queries:
        response = requests.get(API_URL, params=params, headers=headers, timeout=45)
        response.raise_for_status()
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            raise ValueError("The county API returned no monthly grouped data.")
        fetched.append(rows)
    return fetched[0], fetched[1]


def load_rows(refresh: bool) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    totals_path = DATA_DIR / "monthly_crime_records.json"
    groups_path = DATA_DIR / "monthly_crime_by_group.json"
    if refresh:
        totals, groups = fetch_source_data()
        totals_path.write_text(json.dumps(totals, indent=2), encoding="utf-8")
        groups_path.write_text(json.dumps(groups, indent=2), encoding="utf-8")
        return totals, groups
    if not totals_path.exists() or not groups_path.exists():
        raise FileNotFoundError("Source snapshots are missing. Run with --refresh to retrieve grouped data.")
    return json.loads(totals_path.read_text(encoding="utf-8")), json.loads(groups_path.read_text(encoding="utf-8"))


def month_series(rows: list[dict[str, str]], value_key: str, group: str | None = None) -> pd.Series:
    frame = pd.DataFrame(rows)
    if frame.empty or "month" not in frame or value_key not in frame:
        raise ValueError(f"The source data is missing its month or {value_key} column.")
    frame["month"] = pd.to_datetime(frame["month"], errors="coerce").dt.to_period("M").dt.to_timestamp()
    frame[value_key] = pd.to_numeric(frame[value_key], errors="coerce")
    frame = frame.dropna(subset=["month", value_key])
    frame = frame[frame["month"] < pd.Timestamp.now().to_period("M").to_timestamp()]
    if group is not None:
        frame = frame[frame["crime_group"] == group]
    if frame.empty:
        raise ValueError("No complete monthly records were found for this series.")
    start = pd.Timestamp(START_DATE)
    start = start.to_period("M").to_timestamp()
    index = pd.date_range(start, frame["month"].max(), freq="MS")
    return frame.groupby("month")[value_key].sum().reindex(index, fill_value=0).astype(float)


def feature_row(history: list[float], next_month: pd.Timestamp) -> list[float]:
    position = len(history)
    features = [
        float(position),
        float(np.sin(2 * np.pi * (next_month.month - 1) / 12)),
        float(np.cos(2 * np.pi * (next_month.month - 1) / 12)),
    ]
    features.extend(history[-lag] for lag in LAGS)
    features.extend([
        float(np.mean(history[-3:])),
        float(np.mean(history[-6:])),
        float(np.mean(history[-12:])),
    ])
    return features


def make_training_matrix(series: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    values = series.to_numpy(dtype=float)
    x: list[list[float]] = []
    y: list[float] = []
    for position in range(12, len(values)):
        month = series.index[position]
        x.append(feature_row(values[:position].tolist(), month))
        y.append(values[position])
    return np.asarray(x, dtype=float), np.asarray(y, dtype=float)


def new_model() -> RandomForestRegressor:
    return RandomForestRegressor(
        n_estimators=100,
        max_depth=5,
        min_samples_leaf=3,
        max_features=0.8,
        n_jobs=1,
        random_state=42,
    )


def recursive_forest_forecast(history: list[float], start_month: pd.Timestamp, steps: int) -> list[float]:
    model = new_model()
    series = pd.Series(history, index=pd.date_range(end=start_month - pd.offsets.MonthBegin(1), periods=len(history), freq="MS"))
    x, y = make_training_matrix(series)
    model.fit(x, y)
    predictions: list[float] = []
    rolling_history = history[:]
    for step in range(steps):
        month = start_month + pd.DateOffset(months=step)
        estimate = float(model.predict([feature_row(rolling_history, month)])[0])
        estimate = max(0.0, estimate)
        predictions.append(estimate)
        rolling_history.append(estimate)
    return predictions


def seasonal_naive_forecast(history: list[float], steps: int) -> list[float]:
    if len(history) < 12:
        raise ValueError("At least 12 completed months are required for a seasonal forecast.")
    return [max(0.0, float(history[-12 + (step % 12)])) for step in range(steps)]


def wape(actual: list[float], predicted: list[float]) -> float:
    denominator = sum(abs(value) for value in actual)
    return sum(abs(a - p) for a, p in zip(actual, predicted, strict=True)) / denominator if denominator else 0.0


def metrics(actual: list[float], predicted: list[float]) -> dict[str, float]:
    errors = np.asarray(actual, dtype=float) - np.asarray(predicted, dtype=float)
    return {
        "wape": round(wape(actual, predicted), 4),
        "mae": round(float(np.mean(np.abs(errors))), 1),
        "rmse": round(float(np.sqrt(np.mean(np.square(errors)))), 1),
        "bias": round(float(np.mean(-errors)), 1),
    }


def rolling_backtest(series: pd.Series) -> dict[str, Any]:
    values = series.to_numpy(dtype=float)
    first_origin = max(36, len(values) - 36)
    origins = list(range(first_origin, len(values) - HORIZON + 1, 6))
    if len(origins) < 3:
        raise ValueError("Not enough history for at least three rolling-origin validation folds.")
    predictions: dict[str, list[float]] = {"seasonal_naive": [], "random_forest": []}
    actuals: list[float] = []
    for origin in origins:
        train = values[:origin].tolist()
        actual = values[origin:origin + HORIZON].tolist()
        start_month = series.index[origin]
        predictions["seasonal_naive"].extend(seasonal_naive_forecast(train, HORIZON))
        predictions["random_forest"].extend(recursive_forest_forecast(train, start_month, HORIZON))
        actuals.extend(actual)
    return {
        "folds": len(origins),
        "months_per_fold": HORIZON,
        "models": {name: metrics(actuals, values) for name, values in predictions.items()},
        "actuals": actuals,
        "predictions": predictions,
        "residuals": {name: (np.asarray(actuals) - np.asarray(values)).tolist() for name, values in predictions.items()},
    }


def compact_history(series: pd.Series, count: int = 36) -> list[dict[str, Any]]:
    return [
        {"month": index.strftime("%Y-%m-01"), "actual": round(float(value), 1)}
        for index, value in series.iloc[-count:].items()
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="Fetch fresh grouped totals from the county Socrata API first.")
    args = parser.parse_args()
    totals_rows, group_rows = load_rows(args.refresh)
    total_series = month_series(totals_rows, "total_records")
    group_names = sorted({str(row.get("crime_group")) for row in group_rows if row.get("crime_group")})
    group_series = {name: month_series(group_rows, "total_records", name) for name in group_names}

    grouped_total = sum(group_series.values())
    if not grouped_total.equals(total_series):
        raise ValueError("Broad crime-group totals do not reconcile to the countywide monthly totals.")

    backtests = {name: rolling_backtest(series) for name, series in group_series.items()}
    pooled_scores: dict[str, dict[str, float]] = {}
    for model_name in ("seasonal_naive", "random_forest"):
        county_actual = np.sum([result["actuals"] for result in backtests.values()], axis=0)
        county_predicted = np.sum([result["predictions"][model_name] for result in backtests.values()], axis=0)
        pooled_scores[model_name] = metrics(county_actual.tolist(), county_predicted.tolist())

    selected_model = min(pooled_scores, key=lambda name: pooled_scores[name]["wape"])
    selected_key = "random_forest" if selected_model == "random_forest" else "seasonal_naive"
    forecast_months = pd.date_range(total_series.index[-1] + pd.offsets.MonthBegin(1), periods=HORIZON, freq="MS")
    forecast_by_group: dict[str, list[dict[str, Any]]] = {}
    for name, series in group_series.items():
        if selected_key == "random_forest":
            estimates = recursive_forest_forecast(series.to_list(), forecast_months[0], HORIZON)
        else:
            estimates = seasonal_naive_forecast(series.to_list(), HORIZON)
        residuals = np.asarray(backtests[name]["residuals"][selected_key], dtype=float)
        low_error, high_error = np.quantile(residuals, [0.1, 0.9])
        forecast_by_group[name] = [
            {
                "month": month.strftime("%Y-%m-01"),
                "forecast": round(value),
                "lower": max(0, round(value + low_error)),
                "upper": max(0, round(value + high_error)),
            }
            for month, value in zip(forecast_months, estimates, strict=True)
        ]

    totals = []
    for index, month in enumerate(forecast_months):
        rows = [series[index] for series in forecast_by_group.values()]
        totals.append({
            "month": month.strftime("%Y-%m-01"),
            "forecast": sum(item["forecast"] for item in rows),
            "lower": sum(item["lower"] for item in rows),
            "upper": sum(item["upper"] for item in rows),
        })

    history = compact_history(total_series)
    forecast = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "source": {"name": "Montgomery County Crime", "datasetId": DATASET_ID, "url": PORTAL_URL},
        "trainingStart": total_series.index[0].strftime("%Y-%m-01"),
        "trainingEnd": total_series.index[-1].strftime("%Y-%m-01"),
        "trainingMonths": len(total_series),
        "validation": {
            "folds": next(iter(backtests.values()))["folds"],
            "monthsPerFold": HORIZON,
            "selectedModel": selected_key,
            "selectedLabel": "Random forest" if selected_key == "random_forest" else "Seasonal naïve baseline",
            "metrics": pooled_scores,
            "groupMetrics": {name: result["models"] for name, result in backtests.items()},
        },
        "history": history,
        "forecast": totals,
        "forecastByGroup": forecast_by_group,
        "interpretation": "Forecast of published offence-record counts. Not unique incidents, a crime rate, or a prediction of individual risk. Historical backtest error ranges are illustrative, not formal prediction intervals.",
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(forecast, indent=2), encoding="utf-8")
    print(f"Training window: {forecast['trainingStart'][:7]} through {forecast['trainingEnd'][:7]} ({len(total_series)} complete months)")
    print(f"Validation: {forecast['validation']['folds']} rolling folds × {HORIZON} months")
    print(json.dumps(pooled_scores, indent=2))
    print(f"Selected: {forecast['validation']['selectedLabel']}")
    print(f"Forecast: {forecast['forecast'][0]['month'][:7]} through {forecast['forecast'][-1]['month'][:7]}")
    print(f"Saved {OUTPUT_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
