import json
import os
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import boto3
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml-service"))

from app.weather_store import summarize_days  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
OUT = ROOT / "training" / "datasets" / "out"
WEATHER_DIR = ROOT / "data" / "external" / "weather"
AWS_ENDPOINT = os.getenv("AWS_ENDPOINT_URL", "http://localhost:4566")
RAW_BUCKET = os.getenv("S3_BUCKET_RAW", "fog-raw-snapshots")


def section(title):
    print("\n" + "=" * 10, title)


def load_dataset():
    frames = []
    for name in ("train", "test"):
        p = OUT / f"{name}.csv"
        if p.exists():
            df = pd.read_csv(p)
            df["split"] = name
            frames.append(df)
    if not frames:
        print("No train.csv or test.csv. Run build_dataset.py first.")
        sys.exit(1)
    return pd.concat(frames, ignore_index=True)


def dataset_report(df):
    section("1. Dataset: weather fill rate and delay, by month and split")
    df = df.copy()
    df["month"] = df["target_date"].str[:7]
    rep = df.groupby(["month", "split"]).agg(
        rows=("target_delay", "size"),
        spread_fc=("spread_forecast_min_c", lambda s: s.notna().mean()),
        spread_prev=("spread_prev_min_c", lambda s: s.notna().mean()),
        vis_prev=("vis_prev_min_m", lambda s: s.notna().mean()),
        mean_delay=("target_delay", "mean"),
        share_60plus=("target_delay", lambda s: (s >= 60).mean()),
    ).round(2)
    print(rep.to_string())


def describe(batches):
    fc_days, vis_days, temp_rows = [], [], 0
    for b in batches:
        day = (date.fromisoformat(b["fetchedAt"][:10]) + timedelta(days=1)).isoformat()
        has_fc = has_vis = False
        for r in b["rows"]:
            if r.get("temperatureC") is not None and r.get("dewPointC") is not None:
                temp_rows += 1
                if r["time"][:10] == day:
                    has_fc = True
            if r.get("visibilityMeters") is not None and r["time"][:10] != day:
                has_vis = True
        if has_fc:
            fc_days.append(day)
        if has_vis:
            vis_days.append(day)
    return {
        "batches": len(batches),
        "rows_with_temp_and_dew": temp_rows,
        "day_ahead_forecast_days": (len(fc_days), min(fc_days, default="-"), max(fc_days, default="-")),
        "prev_day_visibility_days": (len(vis_days), min(vis_days, default="-"), max(vis_days, default="-")),
    }


def show(label, info):
    print(f"  {label}")
    for k, v in info.items():
        print(f"    {k}: {v}")


def backfill_report(station):
    section(f"2. Backfill files for station {station}")
    path = WEATHER_DIR / f"{station}.json"
    local = None
    if path.exists():
        mtime = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
        local = json.loads(path.read_text(encoding="utf-8")).get("batches", [])
        show(f"LOCAL {path.name} (written {mtime})", describe(local))
    else:
        print(f"  LOCAL file missing: {path}")

    s3_batches = None
    try:
        s3 = boto3.client(
            "s3", endpoint_url=AWS_ENDPOINT, region_name="ap-south-1",
            aws_access_key_id="test", aws_secret_access_key="test",
        )
        body = json.loads(
            s3.get_object(Bucket=RAW_BUCKET, Key=f"weather/backfill/{station}.json")["Body"].read()
        )
        s3_batches = body.get("batches", [])
        show("S3 weather/backfill/" + station + ".json", describe(s3_batches))
    except Exception as exc:
        print(f"  S3 object not readable: {exc}")
    return local if local is not None else s3_batches


def lookup_report(df, station, batches):
    section("3. Replaying the dataset lookup for sample dates")
    if not batches:
        print("  No batches to test.")
        return
    dates = sorted(df[df["station_code"] == station]["target_date"].unique())
    if not dates:
        print("  No dataset rows for this station.")
        return
    fetches = sorted(
        [(datetime.fromisoformat(b["fetchedAt"]), summarize_days(b["rows"])) for b in batches],
        key=lambda x: x[0],
    )
    for d in (dates[0], dates[len(dates) // 2], dates[-1]):
        target = date.fromisoformat(d)
        cutoff = datetime.combine(target, time.min, tzinfo=IST)
        prev = (target - timedelta(days=1)).isoformat()
        found = {}
        for key, day in (("spread_forecast", d), ("spread_prev", prev)):
            val = None
            for fetched, per_day in fetches:
                if fetched <= cutoff and day in per_day and per_day[day].get("spread") is not None:
                    val = per_day[day]["spread"]
            found[key] = None if val is None else round(val, 1)
        print(f"  {d}: {found}")


def main():
    df = load_dataset()
    dataset_report(df)
    station = df["station_code"].value_counts().index[0]
    batches = backfill_report(station)
    lookup_report(df, station, batches)


if __name__ == "__main__":
    main()