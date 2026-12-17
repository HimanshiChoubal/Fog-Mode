import json
import os
import random
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

import boto3

IST = timezone(timedelta(hours=5, minutes=30))

RAW_BUCKET = os.environ.get("RAW_BUCKET", "fog-raw-snapshots")
FEATURE_QUEUE_NAME = os.environ.get("FEATURE_QUEUE_NAME", "fog-feature-queue")
SOURCE_MODE = os.environ.get("SOURCE_MODE", "mock")
BASE_URL = os.environ.get("RUNNING_STATUS_BASE_URL", "")
API_KEY = os.environ.get("RUNNING_STATUS_API_KEY", "")
TRAIN_NUMBERS = [t.strip() for t in os.environ.get("TRAIN_NUMBERS", "").split(",") if t.strip()]

# Used only by mock mode. Matches data/timetable/sample_timetable.json
MOCK_ROUTES = {
    "12723": ["NGP", "BPL", "JHS", "AGC", "NDLS"],
    "12724": ["NDLS", "AGC", "JHS", "BPL", "NGP"],
    "12615": ["NGP", "BPL", "JHS", "AGC", "NDLS"],
    "12013": ["NDLS", "UMB", "LDH", "JUC", "ASR"],
    "12014": ["ASR", "JUC", "LDH", "UMB", "NDLS"],
    "12497": ["NDLS", "UMB", "LDH", "JUC", "ASR"],
}


def _endpoint():
    explicit = os.environ.get("LOCALSTACK_ENDPOINT") or os.environ.get("AWS_ENDPOINT_URL")
    if explicit:
        return explicit
    host = os.environ.get("LOCALSTACK_HOSTNAME")
    if host:
        return f"http://{host}:4566"
    return None


def _client(service):
    kwargs = {"region_name": os.environ.get("AWS_REGION", "ap-south-1")}
    endpoint = _endpoint()
    if endpoint:
        kwargs["endpoint_url"] = endpoint
        kwargs["aws_access_key_id"] = os.environ.get("AWS_ACCESS_KEY_ID", "test")
        kwargs["aws_secret_access_key"] = os.environ.get("AWS_SECRET_ACCESS_KEY", "test")
    return boto3.client(service, **kwargs)


def fetch_mock(train_number, run_date):
    """Synthetic data for pipeline testing only. Tagged source='mock'."""
    route = MOCK_ROUTES.get(train_number, [])
    rng = random.Random(f"{train_number}-{run_date}")
    delay = rng.choice([0, 15, 45, 90, 180, 300, 360])
    stations = []
    for code in route:
        delay = max(0, delay + rng.randint(-10, 25))
        stations.append(
            {
                "code": code,
                "scheduledArrival": None,
                "actualArrival": None,
                "delayMinutes": delay,
            }
        )
    return {"stations": stations}


def fetch_live(train_number, run_date):
    """Edit the URL pattern and headers to match the data source you choose."""
    if not BASE_URL:
        raise RuntimeError("RUNNING_STATUS_BASE_URL is not set")
    url = BASE_URL.replace("{train}", train_number).replace("{date}", run_date)
    headers = {"User-Agent": "fog-mode-collector/0.1"}
    if API_KEY:
        headers["X-API-Key"] = API_KEY
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def normalize(payload, train_number, run_date, snapshot_time, source):
    """Converts a source payload to the internal record format.
    Expected payload shape: {"stations": [{"code", "scheduledArrival",
    "actualArrival", "delayMinutes"}]}. Edit this for your real source."""
    records = []
    for s in payload.get("stations", []):
        delay = s.get("delayMinutes")
        if delay is None:
            continue
        records.append(
            {
                "trainNumber": train_number,
                "runDate": run_date,
                "stationCode": s.get("code"),
                "scheduledArrival": s.get("scheduledArrival"),
                "actualArrival": s.get("actualArrival"),
                "delayMinutes": int(delay),
                "snapshotTime": snapshot_time,
                "source": source,
            }
        )
    return records


def lambda_handler(event, context):
    now = datetime.now(IST)
    run_date = now.strftime("%Y-%m-%d")
    snapshot_time = now.isoformat()
    ts = now.strftime("%Y%m%dT%H%M%S")

    s3 = _client("s3")
    sqs = _client("sqs")
    queue_url = sqs.get_queue_url(QueueName=FEATURE_QUEUE_NAME)["QueueUrl"]

    fetch = fetch_mock if SOURCE_MODE == "mock" else fetch_live
    source = "mock" if SOURCE_MODE == "mock" else "live"

    stored, failed = 0, []
    for train in TRAIN_NUMBERS:
        try:
            payload = fetch(train, run_date)
            records = normalize(payload, train, run_date, snapshot_time, source)
            if not records:
                failed.append({"train": train, "error": "no records"})
                continue

            key = f"raw/{run_date}/{train}/{ts}.json"
            s3.put_object(
                Bucket=RAW_BUCKET,
                Key=key,
                Body=json.dumps(records).encode("utf-8"),
                ContentType="application/json",
            )
            sqs.send_message(
                QueueUrl=queue_url,
                MessageBody=json.dumps(
                    {
                        "bucket": RAW_BUCKET,
                        "key": key,
                        "trainNumber": train,
                        "runDate": run_date,
                        "snapshotTime": snapshot_time,
                        "source": source,
                    }
                ),
            )
            stored += 1
        except (urllib.error.URLError, RuntimeError, ValueError, KeyError) as exc:
            failed.append({"train": train, "error": str(exc)})

    result = {"stored": stored, "failed": failed, "source": source, "runDate": run_date}
    print(json.dumps(result))
    return result