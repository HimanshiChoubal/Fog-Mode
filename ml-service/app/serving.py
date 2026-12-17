from datetime import date
from typing import List, Optional

from app.fallback.persistence import DailyDelay, collapse_to_daily
from app.features.definitions import build_row
from app.history import fetch_history, fetch_train_info
from app.weather_store import weather_features


def load_series(train: str, station: str, target: date) -> List[DailyDelay]:
    return collapse_to_daily(fetch_history(train, station, target))


def build_model_row(train: str, station: str, target: date, series: List[DailyDelay]) -> Optional[dict]:
    own_before = {d.run_date: d.delay_minutes for d in series}
    train_type, route = fetch_train_info(train)

    upstream_before = None
    if station in route:
        i = route.index(station)
        if i > 0:
            up = collapse_to_daily(fetch_history(train, route[i - 1], target))
            upstream_before = {d.run_date: d.delay_minutes for d in up}

    spread_forecast, spread_prev, vis_prev = weather_features(station, target)
    return build_row(
        target, own_before, upstream_before, train_type or "OTHER", station,
        spread_forecast, spread_prev, vis_prev,
    )