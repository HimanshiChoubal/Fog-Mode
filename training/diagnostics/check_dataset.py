import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training" / "datasets"))

import import_history as ih  # noqa: E402


def show_layout(files):
    f = files[0]
    print(f"\n== 1. File layout (first file: {f.name})")
    if f.suffix == ".parquet":
        pf = pq.ParquetFile(f)
        print("columns:", ", ".join(pf.schema_arrow.names))
        sample = pf.read_row_group(0).to_pandas().head(5)
    else:
        sample = pd.read_csv(f, nrows=5)
        print("columns:", ", ".join(sample.columns))
    with pd.option_context("display.width", 220, "display.max_columns", 40):
        print(sample.to_string(index=False))


def show_distribution(df):
    print("\n== 2. How large are the delays? (after the importer's filter)")
    d = df["delay"]
    q = d.quantile([0.5, 0.75, 0.9, 0.95, 0.99])
    print("percentiles (min):", {f"p{int(k * 100)}": round(float(v), 1) for k, v in q.items()}, "max", round(float(d.max()), 1))
    print(f"share early (below 0): {float((d < 0).mean()):.3f}   at least 60 min: {float((d >= 60).mean()):.3f}   at least 180 min: {float((d >= 180).mean()):.3f}")
    print("A dataset cleaned of its worst days shows a thin upper tail: few delays above 180 min, even in winter.\n")
    monthly = df.assign(month=df["run_date"].str[:7]).groupby("month").agg(
        rows=("delay", "size"),
        mean_delay=("delay", "mean"),
        share_60plus=("delay", lambda s: float((s >= 60).mean())),
    ).round(2)
    print(monthly.to_string())


def show_coverage(df):
    print("\n== 3. Coverage per train and station")
    rows = []
    for (train, station), g in df.groupby(["train", "station"]):
        days = sorted(g["run_date"].unique())
        span = (date.fromisoformat(days[-1]) - date.fromisoformat(days[0])).days + 1
        rows.append({"train": train, "station": station, "days_with_data": len(days),
                     "first": days[0], "last": days[-1], "days_missing_in_span": span - len(days)})
    print(pd.DataFrame(rows).to_string(index=False))


def show_date_meaning(df, timetable):
    print("\n== 4. Is the dataset's date the day the train STARTS its journey?")
    print("For trains that arrive the next day, compare dates at the origin and at the far stop.\n")
    any_checked = False
    for t in timetable["trains"]:
        stops = t["stops"]
        origin = stops[0]
        far = next((s for s in stops if s["dayOffset"] > origin["dayOffset"]), None)
        if far is None:
            continue
        o = set(df[(df["train"] == t["trainNumber"]) & (df["station"] == origin["stationCode"])]["run_date"])
        f = set(df[(df["train"] == t["trainNumber"]) & (df["station"] == far["stationCode"])]["run_date"])
        if not o or not f:
            continue
        any_checked = True
        next_day = {(date.fromisoformat(x) + timedelta(days=1)).isoformat() for x in o}
        same, nxt = len(o & f), len(next_day & f)
        if same > 2 * nxt:
            verdict = "the date is the START date of the run (matches our assumption)"
        elif nxt > 2 * same:
            verdict = "the date is the calendar date AT EACH STOP (our assumption is wrong)"
        else:
            verdict = "unclear"
        print(f"train {t['trainNumber']}: {origin['stationCode']} to {far['stationCode']}: same date {same}, next day {nxt} -> {verdict}")
    if not any_checked:
        print("No overnight train with data at both ends was found, so this could not be tested.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path", help="the dataset folder or file, as used by import_history.py")
    args = ap.parse_args()

    timetable = json.loads(ih.TIMETABLE_FILE.read_text(encoding="utf-8"))
    trains = {t["trainNumber"] for t in timetable["trains"]}
    stations = {s["code"] for s in json.loads(ih.STATIONS_FILE.read_text(encoding="utf-8"))["stations"]}

    files = ih.list_files(args.path)
    show_layout(files)

    frames = []
    for f in files:
        frames.extend(x for x in ih.read_file(f, trains, stations) if len(x))
    if not frames:
        print("No rows matched your trains and stations.")
        sys.exit(1)
    df = pd.concat(frames, ignore_index=True)
    df = df.groupby(["train", "station", "run_date"], as_index=False).agg(delay=("delay", "last"))

    show_distribution(df)
    show_coverage(df)
    show_date_meaning(df, timetable)


if __name__ == "__main__":
    main()