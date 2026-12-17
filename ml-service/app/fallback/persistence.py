from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from typing import Iterable, List, Optional

Z_80 = 1.2816                 # p10 to p90 band
MIN_DAYS_FOR_SPREAD = 3
MIN_DAYS_FOR_MEDIUM = 7
SIGMA_FLOOR = 10.0
DEFAULT_SIGMA_FLOOR = 20.0
DEFAULT_SIGMA_FRACTION = 0.4
STALE_AFTER_DAYS = 2


@dataclass(frozen=True)
class DailyDelay:
    run_date: str
    delay_minutes: int
    source: str


@dataclass(frozen=True)
class BaselinePrediction:
    p10: int
    p50: int
    p90: int
    confidence: str
    data_source: str
    history_days: int
    notes: List[str] = field(default_factory=list)


def collapse_to_daily(sources: Iterable[dict]) -> List[DailyDelay]:
    """Keeps the latest snapshot per run date.
    Input must be sorted newest first (runDate desc, snapshotTime desc).
    Output is sorted newest first."""
    seen = {}
    for s in sources:
        run_date = s.get("runDate")
        delay = s.get("delayMinutes")
        if run_date is None or delay is None or run_date in seen:
            continue
        seen[run_date] = DailyDelay(run_date, int(delay), str(s.get("source", "unknown")))
    return sorted(seen.values(), key=lambda d: d.run_date, reverse=True)


def predict_from_series(series: List[DailyDelay], target_date: date) -> Optional[BaselinePrediction]:
    """Persistence baseline: tomorrow's delay equals the latest observed delay.
    The spread comes from how much this train's delay actually changed day to day.
    Returns None when there is no history. It never invents a number."""
    if not series:
        return None

    latest = series[0]
    p50 = max(0, latest.delay_minutes)
    days = len(series)
    notes: List[str] = []

    if days >= MIN_DAYS_FOR_SPREAD:
        changes = [series[i].delay_minutes - series[i + 1].delay_minutes for i in range(days - 1)]
        rms = math.sqrt(sum(c * c for c in changes) / len(changes))
        sigma = max(rms, SIGMA_FLOOR)
    else:
        sigma = max(DEFAULT_SIGMA_FLOOR, DEFAULT_SIGMA_FRACTION * p50)
        notes.append(
            f"Only {days} day(s) of history, so the delay range is a default assumption, not measured."
        )

    p10 = max(0, round(p50 - Z_80 * sigma))
    p90 = max(p50, round(p50 + Z_80 * sigma))

    sources = {d.source for d in series}
    if sources == {"mock"}:
        data_source = "mock"
    elif "mock" in sources:
        data_source = "mixed"
    elif sources == {"historical"}:
        data_source = "historical"
    else:
        data_source = "live"

    confidence = "low"
    if data_source in ("live", "historical") and days >= MIN_DAYS_FOR_MEDIUM:
        confidence = "medium"

    if data_source in ("mock", "mixed"):
        notes.append("Includes mock/test data. Do not treat this as a real prediction.")

    gap_days = (target_date - date.fromisoformat(latest.run_date)).days
    if gap_days > STALE_AFTER_DAYS:
        confidence = "low"
        notes.append(f"The latest observation is {gap_days} days before the target date.")

    return BaselinePrediction(p10, p50, p90, confidence, data_source, days, notes)