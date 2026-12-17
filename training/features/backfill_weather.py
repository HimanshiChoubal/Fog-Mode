import argparse
import json
import os
import sys
import time as clock
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import boto3
from opensearchpy import OpenSearch

IST = timezone(timedelta(hours=5, minutes=30))
ROOT = Path(__file__).resolve().parents[2]

STATIONS_FILE = ROOT / "data" / "stations" / "stations.json"
TIMETABLE_FILE = ROOT / "data" / "timetable" / "sample_timetable.json"
OUT_DIR = ROOT / "data" / "external" / "weather"

OPENSEARCH_URL = os.getenv("OPENSEARCH_URL", "http://localhost:9201")
HISTORY_INDEX = os.getenv("OPENSEARCH_INDEX_HISTORY", "fog-delay-history")
AWS_ENDPOINT = os.getenv("AWS_ENDPOINT_URL", "http://localhost:4566")
RAW_BUCKET = os.getenv("S3_BUCKET_RAW", "fog-raw-snapshots")

PREVIOUS_RUNS_URL = os.getenv(
    "OPEN_METEO_PREVIOUS_RUNS_URL", "https://previous-runs-api.open-meteo.com/v1/forecast"
)
HISTORICAL_FORECAST_URL = os.getenv(
    "OPEN_METEO_HISTORICAL_FORECAST_URL", "https://historical-forecast-api.open-meteo.com/v1/forecast"
)
CHUNK_DAYS = 60

FORECAST_VARS = ["temperature_2m_previous_day1", "dew_point_2m_previous_day1"]
ANALYSIS_VARS = ["visibility", "temperature_2m", "dew_point_2m"]


def log(msg):
    print(msg, flush=True)


def get_json(url, params):
    full = f"{url}?{urllib.parse.urlencode(params)}"
    last = None
    for attempt in range(4):
        try:
            req = urllib.request.Request(full, headers={"User-Agent": "fog-mode-backfill/0.1"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 429:
                clock.sleep(30 * (attempt + 1))
                continue
            detail = e.read().decode("utf-8", errors="replace")[:200]
            raise RuntimeError(f"HTTP {e.code}: {detail}") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last = e
            clock.sleep(5)
    raise RuntimeError(f"unreachable after retries: {last}")


def fetch_range(url, lat, lon, start, end, variables, problems):
    out = {v: {} for v in variables}
    cur = start
    while cur <= end:
        chunk_end = min(cur + timedelta(days=CHUNK_DAYS - 1), end)
        try:
            data = get_json(
                url,
                {
                    "latitude": lat,
                    "longitude": lon,
                    "start_date": cur.isoformat(),
                    "end_date": chunk_end.isoformat(),
                    "hourly": ",".join(variables),
                    "timezone": "Asia/Kolkata",
                },
            )
            hourly = data.get("hourly", {})
            times = hourly.get("time", [])
            for var in variables:
                for t, v in zip(times, hourly.get(var, [])):
                    if v is not None:
                        out[var][t] = float(v)
        except RuntimeError as exc:
            problems.append(f"{cur} to {chunk_end}: {exc}")
        cur = chunk_end + timedelta(days=1)
        clock.sleep(0.4)
    return out


def history_range():
    client = OpenSearch(hosts=[OPENSEARCH_URL])
    body = {
        "size": 0,
        "query": {"term": {"source": "historical"}},
        "aggs": {"lo": {"min": {"field": "runDate"}}, "hi": {"max": {"field": "runDate"}}},
    }
    res = client.search(index=HISTORY_INDEX, body=body)["aggregations"]
    lo, hi = res["lo"].get("value_as_string"), res["hi"].get("value_as_string")
    if not lo or not hi:
        log("[fog-mode] No historical rows found. Run import_history.py first, or pass --start and --end.")
        sys.exit(1)
    return date.fromisoformat(lo[:10]), date.fromisoformat(hi[:10])


def route_stations():
    trains = json.loads(TIMETABLE_FILE.read_text(encoding="utf-8"))["trains"]
    return {s["stationCode"] for t in trains for s in t["stops"]}


def file_has_weather(path):
    if not path.exists():
        return False
    body = json.loads(path.read_text(encoding="utf-8"))
    return any(
        r.get("temperatureC") is not None for b in body.get("batches", []) for r in b.get("rows", [])
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    ap.add_argument("--stations", help="comma separated station codes (default: the route stations)")
    ap.add_argument("--only-missing", action="store_true", help="skip stations that already have weather")
    ap.add_argument("--no-upload", action="store_true")
    args = ap.parse_args()

    if args.start and args.end:
        start, end = date.fromisoformat(args.start), date.fromisoformat(args.end)
    elif args.start:
        start, end = date.fromisoformat(args.start), history_range()[1]
    else:
        start, end = history_range()
    log(f"[fog-mode] weather backfill for {start} to {end}")

    all_stations = json.loads(STATIONS_FILE.read_text(encoding="utf-8"))["stations"]
    wanted = set(args.stations.split(",")) if args.stations else route_stations()
    stations = [s for s in all_stations if s["code"] in wanted]
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    s3 = None
    if not args.no_upload:
        s3 = boto3.client(
            "s3",
            endpoint_url=AWS_ENDPOINT,
            region_name=os.getenv("AWS_DEFAULT_REGION", "ap-south-1"),
            aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID", "test"),
            aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY", "test"),
        )

    total_days = (end - start).days + 1
    summary = []

    for i, s in enumerate(stations, 1):
        code, lat, lon = s["code"], s["location"]["lat"], s["location"]["lon"]
        path = OUT_DIR / f"{code}.json"
        if args.only_missing and file_has_weather(path):
            log(f"[fog-mode] ({i}/{len(stations)}) {code}: already has weather, skipping")
            continue

        log(f"[fog-mode] ({i}/{len(stations)}) {code}: fetching...")
        problems = []
        fc = fetch_range(PREVIOUS_RUNS_URL, lat, lon, start, end, FORECAST_VARS, problems)
        an = fetch_range(
            HISTORICAL_FORECAST_URL, lat, lon, start - timedelta(days=1), end, ANALYSIS_VARS, problems
        )

        batches, days_fc, days_an = [], 0, 0
        d = start
        while d <= end:
            prev = d - timedelta(days=1)
            rows, has_fc, has_an = [], False, False
            for h in range(24):
                t = f"{d.isoformat()}T{h:02d}:00"
                ft = fc["temperature_2m_previous_day1"].get(t)
                fd = fc["dew_point_2m_previous_day1"].get(t)
                if ft is not None and fd is not None:
                    rows.append({"time": t, "temperatureC": ft, "dewPointC": fd})
                    has_fc = True

                t2 = f"{prev.isoformat()}T{h:02d}:00"
                row = {"time": t2}
                if t2 in an["visibility"]:
                    row["visibilityMeters"] = an["visibility"][t2]
                if t2 in an["temperature_2m"] and t2 in an["dew_point_2m"]:
                    row["temperatureC"] = an["temperature_2m"][t2]
                    row["dewPointC"] = an["dew_point_2m"][t2]
                    has_an = True
                if len(row) > 1:
                    rows.append(row)

            days_fc += has_fc
            days_an += has_an
            if rows:
                batches.append(
                    {
                        "fetchedAt": datetime.combine(prev, time(23, 59), tzinfo=IST).isoformat(),
                        "rows": rows,
                    }
                )
            d += timedelta(days=1)

        body = json.dumps({"stationCode": code, "batches": batches})
        path.write_text(body, encoding="utf-8")
        if s3 is not None:
            try:
                s3.put_object(
                    Bucket=RAW_BUCKET,
                    Key=f"weather/backfill/{code}.json",
                    Body=body.encode("utf-8"),
                    ContentType="application/json",
                )
            except Exception as exc:
                log(f"    could not upload to S3 (the local file is saved): {exc}")

        log(f"    day-ahead forecast {days_fc}/{total_days} days, yesterday's conditions {days_an}/{total_days} days")
        for p in problems[:3]:
            log(f"    problem: {p}")
        if len(problems) > 3:
            log(f"    ... and {len(problems) - 3} more problems")
        summary.append((code, days_fc, days_an))

    log("\n[fog-mode] summary")
    for code, f, a in summary:
        log(f"  {code}: day-ahead {f}, yesterday {a}, of {total_days} days")
    if summary and all(f == 0 for _, f, _ in summary):
        log("[fog-mode] No day-ahead forecast came back for any station. Send me the output above.")
        sys.exit(1)
    log("[fog-mode] done.")


if __name__ == "__main__":
    main()