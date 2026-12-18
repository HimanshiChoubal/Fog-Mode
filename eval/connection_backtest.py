import argparse
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("OPENSEARCH_URL", "http://127.0.0.1:9201")
os.environ.setdefault("MODEL_STORE", str(ROOT / "ml-service" / "model_store"))
os.environ.setdefault("WEATHER_BACKFILL_DIR", str(ROOT / "data" / "external" / "weather"))
sys.path.insert(0, str(ROOT / "ml-service"))

from opensearchpy import OpenSearch, helpers  # noqa: E402

from app.api.predict import _predict_item  # noqa: E402
from app.fallback.persistence import collapse_to_daily  # noqa: E402
from app.models.registry import load_latest  # noqa: E402
from app.schemas.prediction import PredictItem  # noqa: E402
from app.serving import load_series  # noqa: E402

STATION = "NDLS"
FIRST = ["12723", "12615"]            # arrive at New Delhi
SECOND = ["12497", "12013", "12724"]  # leave New Delhi
SLACKS = [-20, 0, 15, 30, 60, 90, 120, 180]  # spare minutes after the minimum change time
THRESHOLD = 0.40
Z80 = 1.2816
SAMPLES = 4000
BINS = [0.0, 0.1, 0.2, 0.4, 0.6, 0.8, 1.0001]
HISTORY_INDEX = os.getenv("OPENSEARCH_INDEX_HISTORY", "fog-delay-history")
REPORT_DIR = ROOT / "eval" / "calibration-reports"


def actuals(client, train):
    query = {"query": {"bool": {
        "filter": [{"term": {"trainNumber": train}}, {"term": {"stationCode": STATION}}],
        "must_not": [{"term": {"source": "mock"}}],
    }}}
    sources = [h["_source"] for h in helpers.scan(client, index=HISTORY_INDEX, query=query)]
    sources.sort(key=lambda s: (s.get("runDate", ""), s.get("snapshotTime", "")), reverse=True)
    return {d.run_date: max(0, d.delay_minutes) for d in collapse_to_daily(sources)}


def sample(rng, p10, p50, p90):
    z = rng.standard_normal(SAMPLES)
    lo = max(0.0, (p50 - p10) / Z80)
    hi = max(0.0, (p90 - p50) / Z80)
    return np.maximum(p50 + z * np.where(z < 0, lo, hi), 0.0)


def miss_probs(pa, pb, rng):
    diff = sample(rng, pa.p10, pa.p50, pa.p90) - sample(rng, pb.p10, pb.p50, pb.p90)
    return np.array([float((diff > s).mean()) for s in SLACKS])


def predict(train, day, model, cache):
    key = (train, day)
    if key not in cache:
        item = PredictItem(trainNumber=train, stationCode=STATION, targetDate=day)
        series = load_series(train, STATION, day)
        with_model, used = _predict_item(item, series, model)
        baseline, _ = _predict_item(item, series, None)
        cache[key] = (with_model, used, baseline)
    return cache[key]


def brier(p, y):
    return float(np.mean((p - y) ** 2))


def precision_recall(p, y):
    pred = p >= THRESHOLD
    tp = int((pred & (y == 1)).sum())
    fp = int((pred & (y == 0)).sum())
    fn = int((~pred & (y == 1)).sum())
    return (tp / (tp + fp) if tp + fp else None), (tp / (tp + fn) if tp + fn else None)


def fmt(x, digits=3):
    return "n/a" if x is None else f"{x:.{digits}f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-days", type=int, default=0)
    args = ap.parse_args()

    meta_path = ROOT / "training" / "datasets" / "out" / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    start, end = (date.fromisoformat(d) for d in meta["testDates"])
    days = [start + timedelta(days=i) for i in range((end - start).days)]
    if args.max_days:
        days = days[: args.max_days]

    client = OpenSearch(hosts=[os.environ["OPENSEARCH_URL"]], timeout=30)
    model = load_latest()
    acts = {t: actuals(client, t) for t in FIRST + SECOND}
    rng = np.random.default_rng(0)
    cache = {}

    p_model, p_base, y_rows, used_flags = [], [], [], []
    skipped = 0
    for a in FIRST:
        for b in SECOND:
            for d in days:
                d1 = d + timedelta(days=1)
                act_a, act_b = acts[a].get(d.isoformat()), acts[b].get(d1.isoformat())
                if act_a is None or act_b is None:
                    continue
                ma, used_a, ba = predict(a, d, model, cache)
                mb, used_b, bb = predict(b, d1, model, cache)
                if any(p.status != "ok" for p in (ma, mb, ba, bb)):
                    skipped += 1
                    continue
                p_model.append(miss_probs(ma, mb, rng))
                p_base.append(miss_probs(ba, bb, rng))
                y_rows.append([1.0 if act_a - act_b > s else 0.0 for s in SLACKS])
                used_flags.append(bool(used_a and used_b))

    if not y_rows:
        print("No usable test cases. Check the history, the weather files and the registered model.")
        sys.exit(1)

    pm, pb, y = np.array(p_model), np.array(p_base), np.array(y_rows)
    report = {
        "testRange": meta["testDates"],
        "pairDays": int(len(y)),
        "skippedNoPrediction": skipped,
        "modelVersion": model.version if model else None,
        "modelUsedShare": round(float(np.mean(used_flags)), 3),
        "stations": STATION,
        "trains": {"arriving": FIRST, "leaving": SECOND},
        "samplesPerCase": SAMPLES,
        "threshold": THRESHOLD,
        "perSlack": [],
    }

    for j, s in enumerate(SLACKS):
        base_rate = float(y[:, j].mean())
        climatology = base_rate * (1 - base_rate)
        prec_m, rec_m = precision_recall(pm[:, j], y[:, j])
        prec_b, rec_b = precision_recall(pb[:, j], y[:, j])
        report["perSlack"].append({
            "slackMinutes": s,
            "n": int(len(y)),
            "missRate": round(base_rate, 3),
            "brierModel": round(brier(pm[:, j], y[:, j]), 4),
            "brierPersistence": round(brier(pb[:, j], y[:, j]), 4),
            "brierAlwaysBaseRate": round(climatology, 4),
            "precisionModel": prec_m, "recallModel": rec_m,
            "precisionPersistence": prec_b, "recallPersistence": rec_b,
        })

    flat_p, flat_y = pm.ravel(), y.ravel()
    reliability = []
    for lo, hi in zip(BINS[:-1], BINS[1:]):
        sel = (flat_p >= lo) & (flat_p < hi)
        reliability.append({
            "range": f"{lo:.1f} to {min(hi, 1.0):.1f}",
            "cases": int(sel.sum()),
            "meanPredicted": None if not sel.any() else round(float(flat_p[sel].mean()), 3),
            "observedMissRate": None if not sel.any() else round(float(flat_y[sel].mean()), 3),
        })
    report["reliability"] = reliability

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    (REPORT_DIR / "connection_backtest.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    lines = [
        "# Connection-miss backtest",
        "",
        f"Test period {meta['testDates'][0]} to {meta['testDates'][1]}, {report['pairDays']} train pairs at {STATION}, "
        f"model `{report['modelVersion']}` used for {report['modelUsedShare']:.0%} of cases (the rest fell back to persistence).",
        "",
        "Each pair is a real first train and a real second train. The spare time is a what-if value, because the "
        "placeholder timetable has few real connections. A miss means the first train's real delay minus the second "
        "train's real delay was more than the spare time.",
        "",
        "| Spare min | Miss rate | Brier model | Brier persistence | Brier always-base-rate | "
        "Recall model | Precision model | Recall persistence | Precision persistence |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in report["perSlack"]:
        lines.append(
            f"| {r['slackMinutes']} | {r['missRate']:.3f} | {r['brierModel']:.4f} | {r['brierPersistence']:.4f} | "
            f"{r['brierAlwaysBaseRate']:.4f} | {fmt(r['recallModel'])} | {fmt(r['precisionModel'])} | "
            f"{fmt(r['recallPersistence'])} | {fmt(r['precisionPersistence'])} |"
        )
    lines += ["", "Lower Brier is better. Recall and precision use the warning threshold "
              f"{THRESHOLD:.2f}.", "", "## Reliability of the model's probabilities", "",
              "| Predicted range | Cases | Mean predicted | Observed miss rate |", "|---|---|---|---|"]
    for r in reliability:
        lines.append(f"| {r['range']} | {r['cases']} | {fmt(r['meanPredicted'])} | {fmt(r['observedMissRate'])} |")
    lines += ["", "Caveats: one winter of fog data; cases from the same day are not independent; the engine treats the two "
              "trains' delays as independent, which the real data may not be."]
    (REPORT_DIR / "connection_backtest.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"\nSaved to {REPORT_DIR}")


if __name__ == "__main__":
    main()