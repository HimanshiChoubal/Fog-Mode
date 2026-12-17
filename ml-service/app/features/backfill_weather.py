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


def get_json(url, params):
    full = f"{url}?{urllib.parse.urlencode(params)}"
    for attempt in range(4):
        try:
            req = urllib.request.Request(full, headers={"User-Agent": "fog-mode-backfill/0.1"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 429:
                clock.sleep(30 * (attempt + 1))
                continue
            detail = e.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"HTTP {e.code} from {url}: {detail}") from e
        except (urllib.error.URLError, TimeoutError, OSError):
            clock.sleep(5)
    raise RuntimeError(f"Could not reach {url}")


def fetch_range(url, lat, lon, start, end, variables):
    out = {v: {} for v in variables}
    cur = start
    while cur <= end:
        chunk_end = min(cur + timedelta(days=CHUNK_DAYS - 1), end)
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
        print("[fog-mode] No historical rows found. Run import_history.py first, or pass --start and --end.")
        sys.exit(1)
    return date.fromisoformat(lo[:10]), date.fromisoformat(hi[:10])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    ap.add_argument("--no-upload", action="store_true")
    args = ap.parse_args()

    if args.start and args.end:
        start, end = date.fromisoformat(args.start), date.fromisoformat(args.end)
    else:
        start, end = history_range()
    print(f"[fog-mode] backfilling weather for {start} to {end}")

    stations = json.loads(STATIONS_FILE.read_text(encoding="utf-8"))["stations"]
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
    covered_any = False

    for s in stations:
        code, lat, lon = s["code"], s["location"]["lat"], s["location"]["lon"]

        # Forecast issued about a day earlier: what a passenger could have known.
        fc = fetch_range(PREVIOUS_RUNS_URL, lat, lon, start, end, FORECAST_VARS)
        # Near-observed conditions, used for "yesterday".
        an = fetch_range(HISTORICAL_FORECAST_URL, lat, lon, start - timedelta(days=1), end, ANALYSIS_VARS)

        batches, days_with_forecast = [], 0
        d = start
        while d <= end:
            prev = d - timedelta(days=1)
            rows, forecast_rows = [], 0
            for h in range(24):
                t = f"{d.isoformat()}T{h:02d}:00"
                ft, fd = fc["temperature_2m_previous_day1"].get(t), fc["dew_point_2m_previous_day1"].get(t)
                if ft is not None and fd is not None:
                    rows.append({"time": t, "temperatureC": ft, "dewPointC": fd})
                    forecast_rows += 1

                t2 = f"{prev.isoformat()}T{h:02d}:00"
                row = {"time": t2}
                if t2 in an["visibility"]:
                    row["visibilityMeters"] = an["visibility"][t2]
                if t2 in an["temperature_2m"] and t2 in an["dew_point_2m"]:
                    row["temperatureC"] = an["temperature_2m"][t2]
                    row["dewPointC"] = an["dew_point_2m"][t2]
                if len(row) > 1:
                    rows.append(row)

            if forecast_rows:
                days_with_forecast += 1
            if rows:
                batches.append(
                    {
                        "fetchedAt": datetime.combine(prev, time(23, 59), tzinfo=IST).isoformat(),
                        "rows": rows,
                    }
                )
            d += timedelta(days=1)

        covered_any = covered_any or days_with_forecast > 0
        print(f"[fog-mode] {code}: day-ahead forecast for {days_with_forecast}/{total_days} days")

        body = json.dumps({"stationCode": code, "batches": batches})
        (OUT_DIR / f"{code}.json").write_text(body, encoding="utf-8")
        if s3 is not None:
            s3.put_object(
                Bucket=RAW_BUCKET,
                Key=f"weather/backfill/{code}.json",
                Body=body.encode("utf-8"),
                ContentType="application/json",
            )

    if not covered_any:
        print("[fog-mode] No day-ahead forecast came back for any station. Send me the output above.")
        sys.exit(1)
    print("[fog-mode] done.")


if __name__ == "__main__":
    main()