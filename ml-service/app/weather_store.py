import json
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import boto3

from app.config import settings

IST = timezone(timedelta(hours=5, minutes=30))
PerDay = Dict[str, Dict[str, Optional[float]]]
Fetch = Tuple[datetime, PerDay]


def summarize_days(rows) -> PerDay:
    """Per day: lowest visibility (m) and smallest temperature minus dew point (C)."""
    vis: Dict[str, float] = {}
    spread: Dict[str, float] = {}
    for r in rows:
        day = r["time"][:10]
        v = r.get("visibilityMeters")
        if v is not None:
            vis[day] = min(vis.get(day, v), v)
        t, d = r.get("temperatureC"), r.get("dewPointC")
        if t is not None and d is not None:
            s = t - d
            spread[day] = min(spread.get(day, s), s)
    return {day: {"vis": vis.get(day), "spread": spread.get(day)} for day in set(vis) | set(spread)}


@lru_cache(maxsize=64)
def _backfill(station: str) -> Tuple[Fetch, ...]:
    path = Path(settings.weather_backfill_dir) / f"{station}.json"
    if not path.exists():
        return tuple()
    body = json.loads(path.read_text(encoding="utf-8"))
    return tuple(
        (datetime.fromisoformat(b["fetchedAt"]), summarize_days(b["rows"])) for b in body.get("batches", [])
    )


def _live(station: str, target: date) -> List[Fetch]:
    """Latest weather fetch from each of the two days before the target date."""
    out: List[Fetch] = []
    try:
        s3 = boto3.client(
            "s3",
            endpoint_url=settings.aws_endpoint,
            region_name=settings.aws_region,
            aws_access_key_id="test",
            aws_secret_access_key="test",
        )
        for back in (1, 2):
            prefix = f"weather/{(target - timedelta(days=back)).isoformat()}/{station}/"
            resp = s3.list_objects_v2(Bucket=settings.raw_bucket, Prefix=prefix)
            keys = sorted(o["Key"] for o in resp.get("Contents", []))
            for key in keys[-1:]:
                body = json.loads(s3.get_object(Bucket=settings.raw_bucket, Key=key)["Body"].read())
                out.append((datetime.fromisoformat(body["fetchedAt"]), summarize_days(body["rows"])))
    except Exception:
        return []
    return out


def _lookup(fetches: List[Fetch], day: str, cutoff: datetime, key: str) -> Optional[float]:
    best = None
    for fetched, per_day in fetches:
        if fetched <= cutoff and day in per_day and per_day[day].get(key) is not None:
            best = per_day[day][key]
    return best


def weather_features(station: str, target: date) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """(forecast spread for the target day, spread of the day before, visibility of the day before).
    Only weather fetched before the target day started is used."""
    cutoff = datetime.combine(target, time.min, tzinfo=IST)
    fetches = sorted(list(_backfill(station)) + _live(station, target), key=lambda x: x[0])
    prev = (target - timedelta(days=1)).isoformat()
    return (
        _lookup(fetches, target.isoformat(), cutoff, "spread"),
        _lookup(fetches, prev, cutoff, "spread"),
        _lookup(fetches, prev, cutoff, "vis"),
    )