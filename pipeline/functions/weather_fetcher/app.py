import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3

IST = timezone(timedelta(hours=5, minutes=30))

RAW_BUCKET = os.environ.get("RAW_BUCKET", "fog-raw-snapshots")
OPEN_METEO_URL = os.environ.get("OPEN_METEO_URL", "https://api.open-meteo.com/v1/forecast")
PAST_DAYS = int(os.environ.get("PAST_DAYS", "2"))
FORECAST_DAYS = int(os.environ.get("FORECAST_DAYS", "2"))
HOURLY_VARS = "visibility,temperature_2m,relative_humidity_2m,dew_point_2m,wind_speed_10m"

STATIONS_FILE = Path(__file__).parent / "stations.json"


def _endpoint():
    explicit = os.environ.get("LOCALSTACK_ENDPOINT") or os.environ.get("AWS_ENDPOINT_URL")
    if explicit:
        return explicit
    host = os.environ.get("LOCALSTACK_HOSTNAME")
    if host:
        return f"http://{host}:4566"
    return None


def _s3():
    kwargs = {"region_name": os.environ.get("AWS_REGION", "ap-south-1")}
    endpoint = _endpoint()
    if endpoint:
        kwargs["endpoint_url"] = endpoint
        kwargs["aws_access_key_id"] = os.environ.get("AWS_ACCESS_KEY_ID", "test")
        kwargs["aws_secret_access_key"] = os.environ.get("AWS_SECRET_ACCESS_KEY", "test")
    return boto3.client("s3", **kwargs)


def load_stations():
    with open(STATIONS_FILE, "r", encoding="utf-8") as f:
        return json.load(f)["stations"]


def fetch_weather(lat, lon):
    params = {
        "latitude": lat,
        "longitude": lon,
        "hourly": HOURLY_VARS,
        "past_days": PAST_DAYS,
        "forecast_days": FORECAST_DAYS,
        "timezone": "Asia/Kolkata",
    }
    url = f"{OPEN_METEO_URL}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": "fog-mode-weather/0.1"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def to_rows(station_code, payload):
    hourly = payload.get("hourly", {})
    times = hourly.get("time", [])
    rows = []
    for i, t in enumerate(times):
        rows.append(
            {
                "stationCode": station_code,
                "time": t,
                "visibilityMeters": _at(hourly, "visibility", i),
                "temperatureC": _at(hourly, "temperature_2m", i),
                "humidityPct": _at(hourly, "relative_humidity_2m", i),
                "dewPointC": _at(hourly, "dew_point_2m", i),
                "windKmh": _at(hourly, "wind_speed_10m", i),
            }
        )
    return rows


def _at(hourly, name, i):
    values = hourly.get(name)
    if values is None or i >= len(values):
        return None
    return values[i]


def lambda_handler(event, context):
    now = datetime.now(IST)
    run_date = now.strftime("%Y-%m-%d")
    ts = now.strftime("%Y%m%dT%H%M%S")

    s3 = _s3()
    stations = load_stations()

    stored, failed = 0, []
    for s in stations:
        code = s["code"]
        try:
            payload = fetch_weather(s["location"]["lat"], s["location"]["lon"])
            rows = to_rows(code, payload)
            if not rows:
                failed.append({"station": code, "error": "no rows"})
                continue
            body = {"fetchedAt": now.isoformat(), "stationCode": code, "rows": rows}
            key = f"weather/{run_date}/{code}/{ts}.json"
            s3.put_object(
                Bucket=RAW_BUCKET,
                Key=key,
                Body=json.dumps(body).encode("utf-8"),
                ContentType="application/json",
            )
            stored += 1
        except (urllib.error.URLError, ValueError, KeyError) as exc:
            failed.append({"station": code, "error": str(exc)})

    result = {"stored": stored, "failed": failed, "runDate": run_date}
    print(json.dumps(result))
    return result