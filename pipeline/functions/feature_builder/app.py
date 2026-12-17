import json
import os
import urllib.error
import urllib.request

import boto3

OPENSEARCH_URL = os.environ.get("OPENSEARCH_URL", "http://opensearch:9200").rstrip("/")
HISTORY_INDEX = os.environ.get("OPENSEARCH_INDEX_HISTORY", "fog-delay-history")
RAW_BUCKET = os.environ.get("RAW_BUCKET", "fog-raw-snapshots")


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


def bulk_index(records):
    lines = []
    for r in records:
        doc_id = f'{r["trainNumber"]}-{r["stationCode"]}-{r["runDate"]}-{r["snapshotTime"]}'
        lines.append(json.dumps({"index": {"_index": HISTORY_INDEX, "_id": doc_id}}))
        lines.append(
            json.dumps(
                {
                    "trainNumber": r["trainNumber"],
                    "stationCode": r["stationCode"],
                    "runDate": r["runDate"],
                    "scheduledArrival": r.get("scheduledArrival"),
                    "actualArrival": r.get("actualArrival"),
                    "delayMinutes": r["delayMinutes"],
                    "snapshotTime": r["snapshotTime"],
                    "source": r.get("source", "unknown"),
                }
            )
        )
    body = ("\n".join(lines) + "\n").encode("utf-8")
    req = urllib.request.Request(
        f"{OPENSEARCH_URL}/_bulk",
        data=body,
        headers={"Content-Type": "application/x-ndjson"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        result = json.loads(resp.read().decode("utf-8"))
    return result.get("errors", False)


def build_features(records):
    """One feature row per snapshot. Rake linkage and weather joins are
    added later in training/features, where full history is available."""
    ordered = sorted(records, key=lambda r: r.get("stationCode", ""))
    delays = [r["delayMinutes"] for r in records]
    first = records[0]
    return {
        "trainNumber": first["trainNumber"],
        "runDate": first["runDate"],
        "snapshotTime": first["snapshotTime"],
        "source": first.get("source", "unknown"),
        "stationCount": len(records),
        "maxDelayMinutes": max(delays),
        "lastDelayMinutes": delays[-1],
        "meanDelayMinutes": round(sum(delays) / len(delays), 2),
        "perStation": {r["stationCode"]: r["delayMinutes"] for r in ordered},
    }


def lambda_handler(event, context):
    s3 = _s3()
    processed, failed = 0, []

    for message in event.get("Records", []):
        try:
            body = json.loads(message["body"])
            obj = s3.get_object(Bucket=body["bucket"], Key=body["key"])
            records = json.loads(obj["Body"].read().decode("utf-8"))
            if not records:
                continue

            has_errors = bulk_index(records)
            if has_errors:
                raise RuntimeError("OpenSearch bulk reported errors")

            features = build_features(records)
            feature_key = body["key"].replace("raw/", "features/", 1)
            s3.put_object(
                Bucket=RAW_BUCKET,
                Key=feature_key,
                Body=json.dumps(features).encode("utf-8"),
                ContentType="application/json",
            )
            processed += 1
        except (urllib.error.URLError, RuntimeError, ValueError, KeyError) as exc:
            failed.append({"messageId": message.get("messageId"), "error": str(exc)})

    if failed:
        # Raising makes SQS retry the batch, then move it to the dead-letter queue.
        raise RuntimeError(json.dumps({"processed": processed, "failed": failed}))

    result = {"processed": processed}
    print(json.dumps(result))
    return result