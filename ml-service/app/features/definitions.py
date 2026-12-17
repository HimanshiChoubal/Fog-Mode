from __future__ import annotations

from datetime import date, timedelta
from typing import Dict, List, Optional

TARGET = "target_delay"

NUMERIC_FEATURES: List[str] = [
    "delay_lag1",
    "delay_lag2",
    "delay_lag3",
    "delay_mean3",
    "delay_max7",
    "delay_change1",
    "days_since_last_obs",
    "upstream_delay_lag1",
    "spread_forecast_min_c",
    "spread_prev_min_c",
    "vis_prev_min_m",
    "day_of_week",
    "month",
    "is_weekend",
]

CATEGORICAL_FEATURES: List[str] = ["train_type", "station_code"]

FEATURE_COLUMNS: List[str] = NUMERIC_FEATURES + CATEGORICAL_FEATURES

MAX_LOOKBACK_DAYS = 7

# The model is only used when these hold (the ML service applies the same limits).
SERVE_MIN_HISTORY_DAYS = 14
SERVE_MAX_STALE_DAYS = 3


def _lag(series: Dict[str, int], target: date, days: int) -> Optional[int]:
    return series.get((target - timedelta(days=days)).isoformat())


def anchor_delay(row: dict) -> Optional[float]:
    """The persistence value: the latest observed delay among the last three days, floored at 0."""
    for key in ("delay_lag1", "delay_lag2", "delay_lag3"):
        v = row.get(key)
        if v is not None and v == v:
            return max(0.0, float(v))
    return None


def build_row(
    target_date: date,
    own_before: Dict[str, int],
    upstream_before: Optional[Dict[str, int]],
    train_type: str,
    station_code: str,
    spread_forecast: Optional[float],
    spread_prev: Optional[float],
    vis_prev: Optional[float],
) -> Optional[dict]:
    """One training or prediction row. Uses only information from before target_date.
    Returns None when the train has no observation in the lookback window."""
    recent = []
    for k in range(1, MAX_LOOKBACK_DAYS + 1):
        v = _lag(own_before, target_date, k)
        if v is not None:
            recent.append((k, v))
    if not recent:
        return None

    first_k = recent[0][0]
    lag1 = _lag(own_before, target_date, 1)
    lag2 = _lag(own_before, target_date, 2)
    lag3 = _lag(own_before, target_date, 3)

    last3 = [v for v in (lag1, lag2, lag3) if v is not None]
    last7 = [v for _, v in recent]
    change1 = (lag1 - lag2) if (lag1 is not None and lag2 is not None) else None

    upstream_lag1 = None
    if upstream_before is not None:
        upstream_lag1 = _lag(upstream_before, target_date, 1)

    return {
        "delay_lag1": lag1,
        "delay_lag2": lag2,
        "delay_lag3": lag3,
        "delay_mean3": round(sum(last3) / len(last3), 2) if last3 else None,
        "delay_max7": max(last7),
        "delay_change1": change1,
        "days_since_last_obs": first_k,
        "history_days": len(own_before),
        "upstream_delay_lag1": upstream_lag1,
        "spread_forecast_min_c": None if spread_forecast is None else round(spread_forecast, 1),
        "spread_prev_min_c": None if spread_prev is None else round(spread_prev, 1),
        "vis_prev_min_m": vis_prev,
        "day_of_week": target_date.weekday(),
        "month": target_date.month,
        "is_weekend": int(target_date.weekday() >= 5),
        "train_type": train_type or "OTHER",
        "station_code": station_code,
    }