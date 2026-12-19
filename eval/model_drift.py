import argparse
import os
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from opensearchpy import OpenSearch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import connection_backtest as cb  # noqa: E402

MIN_ROWS = 30


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=60, help="how many of the newest days with data to look at")
    args = ap.parse_args()

    model = cb.load_latest()
    if model is None:
        print("No model is registered, so the baseline answers. Nothing to check.")
        return

    client = OpenSearch(hosts=[os.environ["OPENSEARCH_URL"]], timeout=30)
    trains = cb.FIRST + cb.SECOND
    acts = {t: cb.actuals(client, t) for t in trains}
    latest = max((date.fromisoformat(d) for a in acts.values() for d in a), default=None)
    if latest is None:
        print("There is no delay history.")
        sys.exit(1)
    first_day = latest - timedelta(days=args.days)

    cache = {}
    rows = []  # (day, error of the model, error of persistence)
    for t in trains:
        for d_str, actual in acts[t].items():
            d = date.fromisoformat(d_str)
            if d <= first_day or d > latest:
                continue
            pred, used, base = cb.predict(t, d, model, cache)
            if not used or pred.status != "ok" or base.status != "ok":
                continue
            rows.append((d, abs(actual - pred.p50), abs(actual - base.p50)))

    if len(rows) < MIN_ROWS:
        print(f"Only {len(rows)} comparable cases in the newest {args.days} days (the model must be usable on them). Too few to say anything.")
        sys.exit(1)

    rows.sort(key=lambda r: r[0])
    mid = len(rows) // 2

    def mae(sel, k):
        return float(np.mean([r[k] for r in sel]))

    print(f"Model {model.version}. Newest {args.days} days of history, up to {latest}. Station {cb.STATION}.\n")
    gains = {}
    for name, sel in (("whole window", rows), ("older half", rows[:mid]), ("newer half", rows[mid:])):
        m, b = mae(sel, 1), mae(sel, 2)
        gains[name] = b - m
        print(f"{name:<13} cases {len(sel):>4}   model {m:6.2f} min   persistence {b:6.2f} min   gain {b - m:+6.2f}")

    print()
    if gains["newer half"] < 0:
        print("WARNING: on the newest days the model is worse than persistence. Retrain it, or remove model_store\\latest.txt so the baseline answers.")
    elif gains["newer half"] < gains["older half"] - 1.0:
        print("The model's gain is shrinking. Keep watching, and retrain when new data arrives.")
    else:
        print("No sign of drift: the model's gain has held on the newest days.")
    print("Caveat: with a fixed dataset these newest days are the same days as the test period. The check becomes meaningful when live data keeps arriving.")


if __name__ == "__main__":
    main()