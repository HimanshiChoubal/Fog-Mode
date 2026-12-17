import argparse
import csv
import json
import os
import sys
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import boto3
from opensearchpy import OpenSearch, helpers

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml-service"))
sys.path.insert(0, str(ROOT / "training"))

from app.fallback.persistence import collapse_to_daily  # noqa: E402
from app.weather_store import summarize_days  # noqa: E402
from features.definitions import FEATURE_COLUMNS, TARGET, build_row  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))

OPENSEARCH_URL = os.getenv("OPENSEARCH_URL", "http://localhost:9201")
HISTORY_INDEX = os.getenv("OPENSEARCH_INDEX_HISTORY", "fog-delay-history")
AWS_ENDPOINT = os.getenv("AWS_ENDPOINT_URL", "http://localhost:4566")
RAW_BUCKET = os.getenv("S3_BUCKET_RAW", "fog-raw-snapshots")
TIMETABLE_FILE = ROOT / "data" / "timetable" / "sample_timetable.json"
WEATHER_DIR = ROOT / "data" / "external" / "weather"
OUT_DIR = ROOT / "training" / "datasets" / "out"

MIN_DISTINCT_DATES = 8
WEATHER_COLUMNS = ["spread_forecast_min_c", "spread_prev_min_c", "vis_prev_min_m"]


def load_history(client, include_mock):
    if include_mock:
        query = {"query": {"match_all": {}}}
    else:
        query = {"query": {"bool": {"must_not": [{"term": {"source": "mock"}}]}}}
    groups = defaultdict(list)
    for hit in helpers.scan(client, index=HISTORY_INDEX, query=query, size=1000):
        src = hit["_source"]
        groups[(src["trainNumber"], src["stationCode"])].append(src)

    series = {}
    for key, sources in groups.items():
        sources.sort(key=lambda s: (s.get("runDate", ""), s.get("snapshotTime", "")), reverse=True)
        series[key] = {d.run_date: d.delay_minutes for d in collapse_to_daily(sources)}
    return series


def load_timetable():
    with open(TIMETABLE_FILE, "r", encoding="utf-8") as f:
        trains = json.load(f)["trains"]
    info = {}
    for t in trains:
        codes = [s["stationCode"] for s in t["stops"]]
        info[t["trainNumber"]] = {"type": t.get("trainType", "OTHER"), "route": codes}
    return info


def load_weather():
    """Local backfill files first (the permanent copy), then live files from S3."""
    out = defaultdict(list)
    sources = {"local": 0, "s3": 0}

    def add(body, origin):
        station = body["stationCode"]
        for b in body.get("batches", [body]):
            fetched = datetime.fromisoformat(b["fetchedAt"])
            out[station].append((fetched, summarize_days(b.get("rows", []))))
            sources[origin] += 1

    if WEATHER_DIR.exists():
        for path in sorted(WEATHER_DIR.glob("*.json")):
            add(json.loads(path.read_text(encoding="utf-8")), "local")

    try:
        s3 = boto3.client(
            "s3",
            endpoint_url=AWS_ENDPOINT,
            region_name=os.getenv("AWS_DEFAULT_REGION", "ap-south-1"),
            aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID", "test"),
            aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY", "test"),
        )
        paginator = s3.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=RAW_BUCKET, Prefix="weather/"):
            for obj in page.get("Contents", []):
                if obj["Key"].startswith("weather/backfill/"):
                    continue
                add(json.loads(s3.get_object(Bucket=RAW_BUCKET, Key=obj["Key"])["Body"].read()), "s3")
    except Exception as exc:
        print(f"[fog-mode] Could not read live weather from S3 ({str(exc)[:80]}). Using local files only.")

    for station in out:
        out[station].sort(key=lambda x: x[0])
    print(f"[fog-mode] weather loaded: {sources['local']} local batches, {sources['s3']} S3 batches, "
          f"{len(out)} stations")
    return out


def weather_value(weather, station, day, cutoff, key):
    """Latest value for the day that was fetched before the cutoff,
    so the model never sees information from after the prediction time."""
    best = None
    for fetched, per_day in weather.get(station, []):
        if fetched <= cutoff and day in per_day and per_day[day].get(key) is not None:
            best = per_day[day][key]
    return best


def upstream_station(timetable, train, station):
    route = timetable.get(train, {}).get("route", [])
    if station in route:
        i = route.index(station)
        if i > 0:
            return route[i - 1]
    return None


def write_csv(path, rows):
    cols = FEATURE_COLUMNS + ["history_days", TARGET, "target_date", "train_number"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c) for c in cols})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--include-mock", action="store_true", help="plumbing test only")
    ap.add_argument("--test-fraction", type=float, default=0.2)
    ap.add_argument("--gap-days", type=int, default=1)
    ap.add_argument("--min-date", default=None, help="drop rows before this date (YYYY-MM-DD)")
    ap.add_argument("--allow-no-weather", action="store_true")
    args = ap.parse_args()

    client = OpenSearch(hosts=[OPENSEARCH_URL])
    series = load_history(client, args.include_mock)
    timetable = load_timetable()
    weather = load_weather()

    if not weather and not args.allow_no_weather:
        print("[fog-mode] No weather was loaded. Refusing to write a dataset without it.")
        print("Check that D:\\fog-mode\\data\\external\\weather has one .json file per station,")
        print("or run: python training\\features\\backfill_weather.py")
        sys.exit(1)

    rows = []
    for (train, station), own in series.items():
        up_station = upstream_station(timetable, train, station)
        up_series = series.get((train, up_station)) if up_station else None
        train_type = timetable.get(train, {}).get("type", "OTHER")

        for day_str, actual in own.items():
            target = date.fromisoformat(day_str)
            own_before = {d: v for d, v in own.items() if d < day_str}
            up_before = (
                {d: v for d, v in up_series.items() if d < day_str} if up_series else None
            )
            cutoff = datetime.combine(target, time.min, tzinfo=IST)
            prev_day = (target - timedelta(days=1)).isoformat()
            row = build_row(
                target,
                own_before,
                up_before,
                train_type,
                station,
                weather_value(weather, station, day_str, cutoff, "spread"),
                weather_value(weather, station, prev_day, cutoff, "spread"),
                weather_value(weather, station, prev_day, cutoff, "vis"),
            )
            if row is None:
                continue
            row[TARGET] = actual
            row["target_date"] = day_str
            row["train_number"] = train
            rows.append(row)

    if args.min_date:
        rows = [r for r in rows if r["target_date"] >= args.min_date]

    dates = sorted({r["target_date"] for r in rows})
    if len(dates) < MIN_DISTINCT_DATES:
        print(f"[fog-mode] Only {len(dates)} usable day(s) of data; need at least {MIN_DISTINCT_DATES}.")
        sys.exit(1)

    fill = {c: round(sum(1 for r in rows if r.get(c) is not None) / len(rows), 2) for c in WEATHER_COLUMNS}
    print(f"[fog-mode] weather fill across all {len(rows)} rows: {fill}")
    if fill["spread_forecast_min_c"] == 0 and not args.allow_no_weather:
        print("[fog-mode] Weather was loaded but none of it matched a dataset row. Refusing to continue.")
        print("Send me this output together with the result of: python training\\diagnostics\\check_pipeline.py")
        sys.exit(1)

    n_test = max(1, int(len(dates) * args.test_fraction))
    test_dates = set(dates[-n_test:])
    cutoff_idx = len(dates) - n_test - args.gap_days
    train_dates = set(dates[: max(0, cutoff_idx)])

    train_rows = [r for r in rows if r["target_date"] in train_dates]
    test_rows = [r for r in rows if r["target_date"] in test_dates]

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    write_csv(OUT_DIR / "train.csv", train_rows)
    write_csv(OUT_DIR / "test.csv", test_rows)

    meta = {
        "rows": len(rows),
        "trainRows": len(train_rows),
        "testRows": len(test_rows),
        "trainDates": [min(train_dates), max(train_dates)] if train_dates else [],
        "testDates": [min(test_dates), max(test_dates)],
        "gapDays": args.gap_days,
        "includesMockData": args.include_mock,
        "features": FEATURE_COLUMNS,
        "target": TARGET,
        "weatherFill": fill,
        "split": "by date (time-ordered), never random",
    }
    (OUT_DIR / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps(meta, indent=2))
    if args.include_mock:
        print("[fog-mode] Mock data included: plumbing check only, never train a real model on this.")


if __name__ == "__main__":
    main()