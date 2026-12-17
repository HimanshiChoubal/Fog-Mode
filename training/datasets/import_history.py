import argparse
import json
import os
import sys
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
from opensearchpy import OpenSearch, helpers

ROOT = Path(__file__).resolve().parents[2]
OPENSEARCH_URL = os.getenv("OPENSEARCH_URL", "http://localhost:9201")
HISTORY_INDEX = os.getenv("OPENSEARCH_INDEX_HISTORY", "fog-delay-history")
TIMETABLE_FILE = ROOT / "data" / "timetable" / "sample_timetable.json"
STATIONS_FILE = ROOT / "data" / "stations" / "stations.json"

REQUIRED = {
    "date": ["date", "run_date", "start_date"],
    "train": ["train_no", "train_number", "trainNumber"],
    "station": ["station_code", "stationCode"],
    "arrival": ["delay_arrival_min", "arrival_delay_min", "arrival_delay"],
}
OPTIONAL = {
    "departure": ["delay_departure_min", "departure_delay_min", "departure_delay"],
}

_announced = False


def detect(names):
    global _announced
    found = {}
    for key, options in REQUIRED.items():
        match = next((n for n in options if n in names), None)
        if match is None:
            print(f"[fog-mode] Could not find a '{key}' column. Columns available:")
            print(", ".join(names))
            print("Add the right name to REQUIRED in this script and run again.")
            sys.exit(1)
        found[key] = match
    for key, options in OPTIONAL.items():
        match = next((n for n in options if n in names), None)
        if match:
            found[key] = match

    if not _announced:
        _announced = True
        print(f"[fog-mode] columns used: {found}")
        if "departure" not in found:
            print("[fog-mode] WARNING: no departure-delay column found, so the first stop of each train stays empty.")
            print("           Columns in this file: " + ", ".join(names))
            print("           Add the right name to OPTIONAL in this script and run again.")
    return found


def list_files(path):
    p = Path(path)
    if p.is_file():
        return [p]
    files = sorted(list(p.rglob("*.parquet")) + list(p.rglob("*.csv")))
    if not files:
        print(f"[fog-mode] No .parquet or .csv files found under {p}")
        sys.exit(1)
    return files


def read_file(f, trains, stations):
    if f.suffix == ".parquet":
        cols = detect(pq.ParquetFile(f).schema_arrow.names)
        df = pd.read_parquet(f, columns=list(cols.values()))
        yield filter_frame(df, cols, trains, stations)
    else:
        cols = detect(list(pd.read_csv(f, nrows=0).columns))
        for chunk in pd.read_csv(f, usecols=list(cols.values()), dtype=str, chunksize=500_000):
            yield filter_frame(chunk, cols, trains, stations)


def filter_frame(df, cols, trains, stations):
    df = df.rename(columns={v: k for k, v in cols.items()})
    df["train"] = df["train"].astype(str).str.strip()
    df["station"] = df["station"].astype(str).str.strip().str.upper()
    df = df[df["train"].isin(trains) & df["station"].isin(stations)].copy()

    df["arrival"] = pd.to_numeric(df["arrival"], errors="coerce")
    if "departure" in df.columns:
        df["departure"] = pd.to_numeric(df["departure"], errors="coerce")
    else:
        df["departure"] = float("nan")

    # Where a train starts there is no arrival delay, so use the departure delay.
    df["delay"] = df["arrival"].fillna(df["departure"])
    df["from_departure"] = df["arrival"].isna() & df["departure"].notna()
    df["run_date"] = pd.to_datetime(df["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    return df.dropna(subset=["delay", "run_date"])[["train", "station", "run_date", "delay", "from_departure"]]


def actions(df):
    for r in df.itertuples(index=False):
        yield {
            "_index": HISTORY_INDEX,
            "_id": f"{r.train}-{r.station}-{r.run_date}-hist",
            "_source": {
                "trainNumber": r.train,
                "stationCode": r.station,
                "runDate": r.run_date,
                "delayMinutes": int(round(r.delay)),
                "snapshotTime": f"{r.run_date}T23:59:00+05:30",
                "source": "historical",
            },
        }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path", help="a .parquet/.csv file, or a folder of them")
    args = ap.parse_args()

    trains = {t["trainNumber"] for t in json.loads(TIMETABLE_FILE.read_text(encoding="utf-8"))["trains"]}
    stations = {s["code"] for s in json.loads(STATIONS_FILE.read_text(encoding="utf-8"))["stations"]}

    frames = []
    for f in list_files(args.path):
        print(f"[fog-mode] reading {f.name}")
        frames.extend(read_file(f, trains, stations))
    frames = [x for x in frames if len(x)]
    if not frames:
        print("[fog-mode] No rows matched your trains and stations. Check the train numbers and station codes.")
        sys.exit(1)

    df = pd.concat(frames, ignore_index=True)
    df = df.groupby(["train", "station", "run_date"], as_index=False).agg(
        delay=("delay", "last"), from_departure=("from_departure", "last")
    )

    client = OpenSearch(hosts=[OPENSEARCH_URL])
    if not client.ping():
        print(f"[fog-mode] cannot reach OpenSearch at {OPENSEARCH_URL}")
        sys.exit(1)

    ok, errors = helpers.bulk(client, actions(df), chunk_size=2000, raise_on_error=False)
    client.indices.refresh(index=HISTORY_INDEX)
    print(f"[fog-mode] indexed {ok} rows, errors {len(errors)}")
    print(f"[fog-mode] rows filled from the departure delay (train starts here): {int(df['from_departure'].sum())}")
    print(f"[fog-mode] dates {df['run_date'].min()} to {df['run_date'].max()}, "
          f"trains {df['train'].nunique()}, stations {df['station'].nunique()}, "
          f"max delay {int(df['delay'].max())} min")


if __name__ == "__main__":
    main()