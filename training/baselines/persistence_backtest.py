import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml-service"))

from opensearchpy import OpenSearch, helpers  # noqa: E402

from app.fallback.persistence import collapse_to_daily, predict_from_series  # noqa: E402

OPENSEARCH_URL = os.getenv("OPENSEARCH_URL", "http://localhost:9201")
HISTORY_INDEX = os.getenv("OPENSEARCH_INDEX_HISTORY", "fog-delay-history")
REPORT_PATH = ROOT / "eval" / "calibration-reports" / "persistence_baseline.json"
MIN_RELIABLE_PAIRS = 30


def load_groups(client, include_mock):
    if include_mock:
        query = {"query": {"match_all": {}}}
    else:
        query = {"query": {"bool": {"must_not": [{"term": {"source": "mock"}}]}}}
    groups = defaultdict(list)
    for hit in helpers.scan(client, index=HISTORY_INDEX, query=query, size=1000):
        src = hit["_source"]
        groups[(src["trainNumber"], src["stationCode"])].append(src)
    return groups


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--include-mock", action="store_true", help="plumbing test only")
    args = parser.parse_args()

    client = OpenSearch(hosts=[OPENSEARCH_URL])
    groups = load_groups(client, args.include_mock)

    abs_errors = []
    within_p90 = 0
    within_band = 0

    for sources in groups.values():
        sources.sort(key=lambda s: (s.get("runDate", ""), s.get("snapshotTime", "")), reverse=True)
        chrono = list(reversed(collapse_to_daily(sources)))
        for i in range(1, len(chrono)):
            history = list(reversed(chrono[:i]))
            actual = chrono[i]
            pred = predict_from_series(history, date.fromisoformat(actual.run_date))
            if pred is None:
                continue
            abs_errors.append(abs(actual.delay_minutes - pred.p50))
            if actual.delay_minutes <= pred.p90:
                within_p90 += 1
            if pred.p10 <= actual.delay_minutes <= pred.p90:
                within_band += 1

    n = len(abs_errors)
    if n == 0:
        print("[fog-mode] Not enough data: no consecutive-day pairs found.")
        print("Let the collector run on live data for several days, then run this again.")
        sys.exit(1)

    report = {
        "method": "persistence",
        "pairs": n,
        "maeMinutes": round(sum(abs_errors) / n, 2),
        "shareActualBelowP90": round(within_p90 / n, 3),
        "targetShareBelowP90": 0.90,
        "shareInsideP10toP90": round(within_band / n, 3),
        "targetShareInsideBand": 0.80,
        "includesMockData": args.include_mock,
        "reliable": n >= MIN_RELIABLE_PAIRS and not args.include_mock,
    }

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    if not report["reliable"]:
        print("[fog-mode] Treat these numbers as a plumbing check only, not as evidence.")


if __name__ == "__main__":
    main()