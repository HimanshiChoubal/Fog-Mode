import json
import os
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
os.environ["OPENSEARCH_URL"] = os.environ.get("FOG_OPENSEARCH_URL", "http://127.0.0.1:9201")
os.environ.setdefault("MODEL_STORE", str(ROOT / "ml-service" / "model_store"))
os.environ.setdefault("WEATHER_BACKFILL_DIR", str(ROOT / "data" / "external" / "weather"))
sys.path.insert(0, str(ROOT / "ml-service"))

from app.features.definitions import (  # noqa: E402
    SERVE_MAX_STALE_DAYS,
    SERVE_MIN_HISTORY_DAYS,
    anchor_delay,
)
from app.models.registry import load_latest  # noqa: E402
from app.serving import build_model_row, load_series  # noqa: E402

SAMPLE = int(sys.argv[1]) if len(sys.argv) > 1 else 300
TEST_CSV = ROOT / "training" / "datasets" / "out" / "test.csv"


def clean(value):
    return None if pd.isna(value) else value


def main():
    from opensearchpy import OpenSearch
    print(f"OpenSearch address: {os.environ['OPENSEARCH_URL']}")
    if not OpenSearch(hosts=[os.environ["OPENSEARCH_URL"]], timeout=10).ping():
        print("OpenSearch does not answer at that address. Start it: docker compose -f infra/compose.yaml up -d opensearch")
        sys.exit(1)
        
    model = load_latest()
    if model is None:
        print("No model is registered, so the persistence baseline answers. Train one first.")
        sys.exit(1)

    meta_path = Path(os.environ["MODEL_STORE"]) / model.version / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    overall = meta.get("metrics", {}).get("slices", {}).get("overall", {})
    print(f"Registered model: {model.version} (learns: {meta.get('targetMode')})")
    print(f"Its own test result when it was trained: model {overall.get('maeModel')} min, "
          f"persistence {overall.get('maeBaseline')} min, 95% range of the gain {overall.get('gain95Range')}\n")

    test = pd.read_csv(TEST_CSV, dtype={"train_number": str, "station_code": str})
    test = test[(test["history_days"] >= SERVE_MIN_HISTORY_DAYS) & (test["days_since_last_obs"] <= SERVE_MAX_STALE_DAYS)]
    sample = test.sample(min(SAMPLE, len(test)), random_state=0)

    served, trained, actual, anchor, lo, hi = [], [], [], [], [], []
    no_row = gated = mock_seen = 0

    for _, rec in sample.iterrows():
        day = date.fromisoformat(rec["target_date"])
        train, station = str(rec["train_number"]), str(rec["station_code"])

        series = load_series(train, station, day)
        mock_seen += sum(1 for d in series if d.source == "mock")
        row = build_model_row(train, station, day, series)
        if row is None:
            no_row += 1
            continue
        if row["history_days"] < SERVE_MIN_HISTORY_DAYS or row["days_since_last_obs"] > SERVE_MAX_STALE_DAYS:
            gated += 1
            continue
        from_serving = model.predict(row)

        csv_row = {c: clean(rec[c]) for c in model.features}
        from_training = model.predict(csv_row)
        if from_serving is None or from_training is None:
            no_row += 1
            continue

        served.append(from_serving[1])
        trained.append(from_training[1])
        lo.append(from_serving[0])
        hi.append(from_serving[2])
        actual.append(max(0.0, float(rec["target_delay"])))
        anchor.append(anchor_delay(csv_row))

    n = len(served)
    print(f"Cases tested: {n} of {len(sample)} sampled test-period rows "
          f"(no feature row: {no_row}, blocked by the safety limits: {gated})")
    if n < 30:
        print("Too few cases to judge. Check that the history and the weather files are loaded.")
        sys.exit(1)

    served, trained = np.array(served), np.array(trained)
    actual, anchor = np.array(actual), np.array(anchor, dtype=float)
    lo, hi = np.array(lo), np.array(hi)

    diff = np.abs(served - trained)
    agree = float(np.mean(diff <= 2))
    print("\n1. Is the website's prediction the same as the one made in training?")
    print(f"   median difference {np.median(diff):.1f} min, largest {diff.max():.0f} min, "
          f"within 2 min in {agree:.0%} of cases")

    print(f"\n2. Mock rows that reached a prediction: {mock_seen}")

    mae_model = float(np.mean(np.abs(actual - served)))
    mae_base = float(np.mean(np.abs(actual - anchor)))
    print("\n3. How good are the served predictions on these real test days?")
    print(f"   average error: model {mae_model:.2f} min, persistence {mae_base:.2f} min, gain {mae_base - mae_model:+.2f} min")
    print(f"   actual delay below p90: {np.mean(actual <= hi):.0%} (target 90%), "
          f"below p10: {np.mean(actual < lo):.0%} (target 10%), "
          f"inside the range: {np.mean((actual >= lo) & (actual <= hi)):.0%} (target 80%)")

    print("\nVerdict")
    ok = True
    if mock_seen:
        ok = False
        print("  FAIL: mock rows reach the predictions. Fix 1 and 2 above are not in place.")
    if agree < 0.95:
        ok = False
        print("  FAIL: the website computes different predictions than training did. Send me this output.")
    if mae_model >= mae_base:
        ok = False
        print("  NOT BETTER: on this sample the model is not more accurate than persistence.")
    if ok:
        print("  OK: served predictions match training, no mock data, and the model beats persistence on real days.")
    print("  This sample comes from the test period, which the model never trained on.")


if __name__ == "__main__":
    main()