import argparse
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from opensearchpy import OpenSearch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import connection_backtest as cb  # noqa: E402

REPORT = cb.REPORT_DIR / "delay_correlation.json"
RHO_GRID = [0.0, 0.2, 0.4, 0.6, 0.8]


def z_score(actual, p):
    sigma_lo = max((p.p50 - p.p10) / cb.Z80, 1.0)
    sigma_hi = max((p.p90 - p.p50) / cb.Z80, 1.0)
    return (actual - p.p50) / (sigma_hi if actual >= p.p50 else sigma_lo)


def value(p, z):
    lo = max(0.0, (p.p50 - p.p10) / cb.Z80)
    hi = max(0.0, (p.p90 - p.p50) / cb.Z80)
    return np.maximum(p.p50 + z * np.where(z < 0, lo, hi), 0.0)


def miss_probs(pa, pb, rho, rng):
    z1 = rng.standard_normal(cb.SAMPLES)
    z2 = rho * z1 + np.sqrt(1.0 - rho ** 2) * rng.standard_normal(cb.SAMPLES)
    diff = value(pa, z1) - value(pb, z2)
    return np.array([float((diff > s).mean()) for s in cb.SLACKS])


def pearson(x, y):
    if len(x) < 3 or np.std(x) == 0 or np.std(y) == 0:
        return None
    return float(np.corrcoef(x, y)[0, 1])


def bootstrap_corr(day_idx, za, zb, n=500, seed=0):
    rng = np.random.default_rng(seed)
    uniq = np.unique(day_idx)
    by_day = {d: np.where(day_idx == d)[0] for d in uniq}
    out = []
    for _ in range(n):
        pick = rng.choice(uniq, size=len(uniq), replace=True)
        idx = np.concatenate([by_day[d] for d in pick])
        r = pearson(za[idx], zb[idx])
        if r is not None:
            out.append(r)
    if len(out) < 50:
        return None
    lo, hi = np.percentile(out, [2.5, 97.5])
    return [round(float(lo), 3), round(float(hi), 3)]


def main():
    argparse.ArgumentParser().parse_args()

    meta = json.loads((cb.ROOT / "training" / "datasets" / "out" / "meta.json").read_text(encoding="utf-8"))
    start, end = (date.fromisoformat(d) for d in meta["testDates"])
    days = [start + timedelta(days=i) for i in range((end - start).days)]

    client = OpenSearch(hosts=[os.environ["OPENSEARCH_URL"]], timeout=30)
    model = cb.load_latest()
    acts = {t: cb.actuals(client, t) for t in cb.FIRST + cb.SECOND}
    cache = {}

    rows = []  # (day index, prediction a, prediction b, actual a, actual b)
    for a in cb.FIRST:
        for b in cb.SECOND:
            for i, d in enumerate(days):
                d1 = d + timedelta(days=1)
                act_a, act_b = acts[a].get(d.isoformat()), acts[b].get(d1.isoformat())
                if act_a is None or act_b is None:
                    continue
                pa = cb.predict(a, d, model, cache)[0]
                pb = cb.predict(b, d1, model, cache)[0]
                if pa.status != "ok" or pb.status != "ok":
                    continue
                rows.append((i, pa, pb, act_a, act_b))

    if len(rows) < 30:
        print(f"Only {len(rows)} usable train pairs. Too few to say anything.")
        sys.exit(1)

    day_idx = np.array([r[0] for r in rows])
    za = np.array([z_score(r[3], r[1]) for r in rows])
    zb = np.array([z_score(r[4], r[2]) for r in rows])
    rho_hat = pearson(za, zb)
    rho_range = bootstrap_corr(day_idx, za, zb)

    y = np.array([[1.0 if r[3] - r[4] > s else 0.0 for s in cb.SLACKS] for r in rows])
    grid = sorted(set(RHO_GRID + ([round(max(0.0, min(0.95, rho_hat)), 2)] if rho_hat is not None else [])))
    brier = {}
    for rho in grid:
        rng = np.random.default_rng(0)
        p = np.array([miss_probs(r[1], r[2], rho, rng) for r in rows])
        brier[rho] = [float(np.mean((p[:, j] - y[:, j]) ** 2)) for j in range(len(cb.SLACKS))]

    print(f"Pairs: {len(rows)} from {len(set(day_idx.tolist()))} days. Test period {meta['testDates'][0]} to {meta['testDates'][1]}.")
    print(f"Correlation of the two trains' surprises (actual vs estimate): {None if rho_hat is None else round(rho_hat, 3)}, "
          f"95% range {rho_range} (resampling days)\n")
    header = "rho   " + "  ".join(f"slack {s:>4}" for s in cb.SLACKS) + "   mean"
    print("Brier score of the miss probability (lower is better)")
    print(header)
    for rho in grid:
        vals = brier[rho]
        print(f"{rho:<5} " + "  ".join(f"{v:>10.4f}" for v in vals) + f"   {np.mean(vals):.4f}")

    base = float(np.mean(brier[0.0]))
    best_rho = min(grid, key=lambda r: float(np.mean(brier[r])))
    best = float(np.mean(brier[best_rho]))
    significant = rho_range is not None and rho_range[0] > 0
    print()
    if best_rho > 0 and significant and best < base:
        print(f"The data supports correlation: rho {best_rho} lowers the mean Brier score from {base:.4f} to {best:.4f}, "
              f"and the correlation's 95% range is above zero.")
        print(f"Set DELAY_CORRELATION={best_rho} for the backend to use it.")
    else:
        print("The data does not clearly support changing the setting. Keep DELAY_CORRELATION at 0.0.")
    print("Caveat: one fog season, and pairs from the same day are not independent.")

    cb.REPORT_DIR.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps({
        "pairs": len(rows),
        "rho": rho_hat,
        "rho95Range": rho_range,
        "meanBrierByRho": {str(r): float(np.mean(brier[r])) for r in grid},
        "slacks": cb.SLACKS,
    }, indent=2), encoding="utf-8")
    print(f"\nSaved to {REPORT}")


if __name__ == "__main__":
    main()