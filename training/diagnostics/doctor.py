import json
import os
import re
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
results = []

HISTORY = os.getenv("OPENSEARCH_INDEX_HISTORY", "fog-delay-history")
TIMETABLE = os.getenv("OPENSEARCH_INDEX_TIMETABLE", "fog-timetable")
STATIONS = os.getenv("OPENSEARCH_INDEX_STATIONS", "fog-stations")

SCRIPTS = [
    "training/features/backfill_weather.py",
    "training/datasets/build_dataset.py",
    "training/datasets/import_history.py",
    "training/baselines/persistence_backtest.py",
    "ml-service/app/config.py",
]


def check(name, ok, detail="", fix=""):
    results.append((name, ok, detail, fix))
    print(("[ OK ] " if ok else "[FAIL] ") + name + (f" - {detail}" if detail else ""))
    if not ok and fix:
        print(f"         fix: {fix}")


def port_open(port):
    try:
        socket.create_connection(("localhost", port), timeout=2).close()
        return True
    except OSError:
        return False


def script_default(rel):
    path = ROOT / rel
    if not path.exists():
        return None
    m = re.search(r'getenv\("OPENSEARCH_URL",\s*"([^"]+)"', path.read_text(encoding="utf-8"))
    return m.group(1) if m else None


def route_stations():
    tt = ROOT / "data" / "timetable" / "sample_timetable.json"
    trains = json.loads(tt.read_text(encoding="utf-8"))["trains"]
    return {s["stationCode"] for t in trains for s in t["stops"]}


def main():
    print(f"project root: {ROOT}")
    print(f"python: {sys.executable}\n")

    check("virtual environment is active", sys.prefix != sys.base_prefix, sys.prefix,
          r"run: venv\Scripts\Activate.ps1")

    # Link 2: which address will the scripts use?
    env_url = os.getenv("OPENSEARCH_URL")
    check("OPENSEARCH_URL environment variable", env_url is None or env_url.rstrip("/") == "http://localhost:9201",
          f"value: {env_url!r}",
          'run: $env:OPENSEARCH_URL="http://localhost:9201"   and to clear a bad saved value: '
          '[Environment]::SetEnvironmentVariable("OPENSEARCH_URL", $null, "User")')

    defaults = {rel: script_default(rel) for rel in SCRIPTS}
    bad = [rel for rel, u in defaults.items() if u and not u.endswith(":9201")]
    check("script default addresses point at port 9201", not bad,
          "still on another port: " + ", ".join(bad) if bad else "",
          "edit those files so the default is http://localhost:9201 (or always set OPENSEARCH_URL first)")

    effective = env_url or defaults.get("training/features/backfill_weather.py") or "http://localhost:9200"
    print(f"\n         scripts will connect to: {effective}\n")

    # Link 1: is anything listening?
    open9201, open9200, open4566 = port_open(9201), port_open(9200), port_open(4566)
    check("port 9201 (OpenSearch) is open", open9201, "",
          "run: docker compose -f infra/compose.yaml up -d   (start Docker Desktop first if it fails)")
    print(f"[info] port 9200 open: {open9200}, port 4566 (LocalStack) open: {open4566}")

    # Link 1 and 3: OpenSearch content at the address the scripts use
    try:
        from opensearchpy import OpenSearch

        client = OpenSearch(hosts=[effective], timeout=5)
        reachable = bool(client.ping())
    except Exception as exc:
        client, reachable = None, False
        print("         error:", str(exc)[:120])

    check(f"OpenSearch answers at {effective}", reachable, "",
          "fix the address (previous checks) or start the container")

    if reachable:
        for name in (TIMETABLE, STATIONS):
            exists = client.indices.exists(index=name)
            count = client.count(index=name)["count"] if exists else 0
            check(f"index {name} has data", count > 0, f"{count} documents",
                  "run: python infra\\opensearch\\seed\\load_seed_data.py (after create_indices.ps1)")

        if client.indices.exists(index=HISTORY):
            body = {"size": 0, "track_total_hits": True,
                    "aggs": {"s": {"terms": {"field": "source"}}}}
            res = client.search(index=HISTORY, body=body)
            buckets = {b["key"]: b["doc_count"] for b in res["aggregations"]["s"]["buckets"]}
        else:
            buckets = {}
        check("delay history contains real (historical) rows", buckets.get("historical", 0) > 0,
              f"documents by source: {buckets}",
              r"run: python training\datasets\import_history.py D:\fog-mode\data\external\pjay")

    # Link 4: weather files
    wdir = ROOT / "data" / "external" / "weather"
    need = route_stations()
    valid = set()
    if wdir.exists():
        for f in wdir.glob("*.json"):
            body = json.loads(f.read_text(encoding="utf-8"))
            n = sum(1 for b in body.get("batches", []) for r in b.get("rows", [])
                    if r.get("temperatureC") is not None)
            if n > 0:
                valid.add(f.stem)
    missing = sorted(need - valid)
    check("weather files with temperature and dew point", not missing,
          f"{len(valid)}/{len(need)} stations" + (f", missing: {missing}" if missing else ""),
          r"run: python training\features\backfill_weather.py   (add --only-missing to continue)")

    # Links 5 and 6: dataset
    train = ROOT / "training" / "datasets" / "out" / "train.csv"
    if not train.exists():
        check("training dataset exists", False, "", r"run: python training\datasets\build_dataset.py")
    else:
        import pandas as pd

        df = pd.read_csv(train)
        cols = ["spread_forecast_min_c", "spread_prev_min_c"]
        if not all(c in df.columns for c in cols):
            check("dataset has the spread columns", False, "old column layout in train.csv",
                  r"run: python training\datasets\build_dataset.py")
        else:
            fill = {c: round(float(df[c].notna().mean()), 2) for c in cols}
            check("dataset weather columns are filled", min(fill.values()) > 0.3, str(fill),
                  r"rerun build_dataset.py after the weather files exist")
        newest = max((f.stat().st_mtime for f in wdir.glob("*.json")), default=0) if wdir.exists() else 0
        check("dataset is newer than the weather files", train.stat().st_mtime >= newest, "",
              r"run: python training\datasets\build_dataset.py")

    failed = [r for r in results if not r[1]]
    print("\n" + "=" * 60)
    if not failed:
        print("All checks passed. Retrain with: python training\\models\\train_quantile.py")
    else:
        name, _, detail, fix = failed[0]
        print(f"ROOT CAUSE (first failing link): {name}")
        if detail:
            print(f"  detail: {detail}")
        print(f"  fix: {fix}")
        print("Fix this one, rerun this script, and repeat. Later failures often disappear on their own.")


if __name__ == "__main__":
    main()