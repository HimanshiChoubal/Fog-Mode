import argparse
import json
import os
from pathlib import Path

from opensearchpy import OpenSearch

ROOT = Path(__file__).resolve().parents[2]
URL = os.getenv("OPENSEARCH_URL", "http://localhost:9201")
INDEX = os.getenv("OPENSEARCH_INDEX_HISTORY", "fog-delay-history")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("train")
    ap.add_argument("station")
    ap.add_argument("--top", type=int, default=12)
    args = ap.parse_args()

    test_start = None
    meta = ROOT / "training" / "datasets" / "out" / "meta.json"
    if meta.exists():
        test_start = (json.loads(meta.read_text(encoding="utf-8")).get("testDates") or [None])[0]

    client = OpenSearch(hosts=[URL], timeout=15)
    body = {
        "size": 1000,
        "sort": [{"runDate": "asc"}],
        "query": {
            "bool": {
                "filter": [
                    {"term": {"trainNumber": args.train}},
                    {"term": {"stationCode": args.station.upper()}},
                ],
                "must_not": [{"term": {"source": "mock"}}],
            }
        },
    }
    hits = client.search(index=INDEX, body=body)["hits"]["hits"]
    days = {h["_source"]["runDate"]: h["_source"]["delayMinutes"] for h in hits}
    if not days:
        print(f"No rows for train {args.train} at {args.station}. Run the import again (see the origin-station fix).")
        return

    ordered = sorted(days)
    print(f"{len(days)} days of data for train {args.train} at {args.station.upper()}, {ordered[0]} to {ordered[-1]}")
    if test_start:
        print(f"Days from {test_start} on were never used to train the model, so a replay there is fair.\n")
    print("most delayed days:")
    for d, v in sorted(days.items(), key=lambda x: x[1], reverse=True)[: args.top]:
        tag = "fair replay" if (test_start and d >= test_start) else "in the training period"
        print(f"  {d}   {v:>4} min   {tag}")
    print("\nThe date is the day the train starts its journey. Use it as the travel date")
    print("when the first leg boards at the train's origin station.")


if __name__ == "__main__":
    main()