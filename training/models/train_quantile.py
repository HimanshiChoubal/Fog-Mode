import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml-service"))
sys.path.insert(0, str(ROOT / "training"))

from app.models.calibration import apply_array, fit_offsets  # noqa: E402
from features.definitions import (  # noqa: E402
    CATEGORICAL_FEATURES,
    FEATURE_COLUMNS,
    NUMERIC_FEATURES,
    SERVE_MAX_STALE_DAYS,
    SERVE_MIN_HISTORY_DAYS,
    TARGET,
)

DATA_DIR = ROOT / "training" / "datasets" / "out"
STORE_DIR = ROOT / "ml-service" / "model_store"
QUANTILES = {"p10": 0.1, "p50": 0.5, "p90": 0.9}
MIN_TRAIN_ROWS = 300
MIN_CAL_ROWS = 200
CAL_FRACTION = 0.2
MIN_IMPROVEMENT = 0.03
MIN_FOG_ROWS = 50
WEATHER_COLUMNS = ["spread_forecast_min_c", "spread_prev_min_c"]
MIN_WEATHER_FILL = 0.30
LAGS = ["delay_lag1", "delay_lag2", "delay_lag3"]
SEVERE_MINUTES = 60
ZERO_OFFSETS = {"p10": 0.0, "p50": 0.0, "p90": 0.0}


def load(path):
    df = pd.read_csv(path)
    if "history_days" not in df.columns:
        print("[fog-mode] The dataset has no history_days column. Rebuild it: python training\\datasets\\build_dataset.py")
        sys.exit(1)
    for c in NUMERIC_FEATURES + ["history_days"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    for c in CATEGORICAL_FEATURES:
        df[c] = df[c].astype(str)
    df[TARGET] = pd.to_numeric(df[TARGET], errors="coerce")
    df = df.dropna(subset=[TARGET, "history_days", "days_since_last_obs"])
    keep = (df["history_days"] >= SERVE_MIN_HISTORY_DAYS) & (df["days_since_last_obs"] <= SERVE_MAX_STALE_DAYS)
    return df[keep].reset_index(drop=True)


def anchors(df):
    return df[LAGS].bfill(axis=1).iloc[:, 0].clip(lower=0).to_numpy(dtype=float)


def to_x(df, categories):
    x = df[FEATURE_COLUMNS].copy()
    for c in CATEGORICAL_FEATURES:
        x[c] = pd.Categorical(x[c], categories=categories[c])
    return x


def fit(x, y, alpha, seed):
    model = lgb.LGBMRegressor(
        objective="quantile",
        alpha=alpha,
        n_estimators=300,
        learning_rate=0.03,
        num_leaves=7,
        min_child_samples=40,
        subsample=0.8,
        subsample_freq=1,
        colsample_bytree=0.8,
        reg_lambda=5.0,
        random_state=seed,
        verbose=-1,
    )
    model.fit(x, y)
    return model


def raw_sorted(models, x, anchor, mode):
    raw = np.vstack([models[k].predict(x) for k in ("p10", "p50", "p90")])
    if mode == "residual":
        raw = raw + anchor
    return np.sort(raw, axis=0)


def coverage(y, p10, p90):
    return {
        "shareActualBelowP90": round(float(np.mean(y <= p90)), 3),
        "shareActualBelowP10": round(float(np.mean(y < p10)), 3),
        "shareInsideP10toP90": round(float(np.mean((y >= p10) & (y <= p90))), 3),
    }


def bootstrap_gain(dates, err_base, err_model, n=1000, seed=0):
    """95% range of (baseline error - model error), resampling whole days."""
    rng = np.random.default_rng(seed)
    uniq = np.unique(dates)
    idx_by_date = {d: np.where(dates == d)[0] for d in uniq}
    gains = []
    for _ in range(n):
        pick = rng.choice(uniq, size=len(uniq), replace=True)
        idx = np.concatenate([idx_by_date[d] for d in pick])
        gains.append(err_base[idx].mean() - err_model[idx].mean())
    lo, hi = np.percentile(gains, [2.5, 97.5])
    return [round(float(lo), 2), round(float(hi), 2)]

def bootstrap_auc_gain(dates, event, s_model, s_base, n=300, seed=0):
    """95% range of (AUC of the model score minus AUC of the persistence score), resampling whole days."""
    rng = np.random.default_rng(seed)
    uniq = np.unique(dates)
    idx_by_date = {d: np.where(dates == d)[0] for d in uniq}
    gains = []
    for _ in range(n):
        pick = rng.choice(uniq, size=len(uniq), replace=True)
        idx = np.concatenate([idx_by_date[d] for d in pick])
        ev = event[idx]
        if ev.sum() == 0 or ev.sum() == len(ev):
            continue
        gains.append(roc_auc_score(ev, s_model[idx]) - roc_auc_score(ev, s_base[idx]))
    if len(gains) < 50:
        return None
    lo, hi = np.percentile(gains, [2.5, 97.5])
    return [round(float(lo), 3), round(float(hi), 3)]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["residual", "level"], default="residual")
    ap.add_argument("--no-calibration", action="store_true")
    ap.add_argument("--allow-mock", action="store_true")
    ap.add_argument("--allow-sparse-weather", action="store_true")
    ap.add_argument("--force-register", action="store_true", help="register even if not better than baseline")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    mode = args.mode

    meta = json.loads((DATA_DIR / "meta.json").read_text(encoding="utf-8"))
    if meta.get("includesMockData") and not args.allow_mock:
        print("[fog-mode] The dataset includes mock data. Refusing to train. Rebuild without --include-mock.")
        sys.exit(1)

    train_all = load(DATA_DIR / "train.csv")
    test = load(DATA_DIR / "test.csv")

    # Time-ordered split of the training data: earlier days fit the model,
    # the latest days (after a one-day gap) calibrate the ranges.
    dates = np.array(sorted(train_all["target_date"].unique()))
    n_cal = max(1, int(len(dates) * CAL_FRACTION))
    cal_dates = set(dates[-n_cal:].tolist())
    gap_dates = set(dates[-n_cal - 1:-n_cal].tolist())
    is_cal = train_all["target_date"].isin(cal_dates)
    is_gap = train_all["target_date"].isin(gap_dates)
    fit_df = train_all[~is_cal & ~is_gap].reset_index(drop=True)
    cal_df = train_all[is_cal].reset_index(drop=True)
    print(f"rows after the serving filter: fit {len(fit_df)}, calibration {len(cal_df)}, test {len(test)}")

    if len(fit_df) < MIN_TRAIN_ROWS:
        print(f"[fog-mode] Only {len(fit_df)} fitting rows; need at least {MIN_TRAIN_ROWS}.")
        sys.exit(1)

    fill = {c: float(fit_df[c].notna().mean()) for c in WEATHER_COLUMNS}
    print("weather fill rates in the fitting data:", {k: round(v, 2) for k, v in fill.items()})
    if min(fill.values()) < MIN_WEATHER_FILL and not args.allow_sparse_weather:
        print("[fog-mode] The weather features are mostly empty in the training data. Refusing to continue.")
        sys.exit(1)

    categories = {c: sorted(fit_df[c].unique().tolist()) for c in CATEGORICAL_FEATURES}
    a_fit = anchors(fit_df)
    y_fit = np.maximum(fit_df[TARGET].to_numpy(dtype=float), 0)
    target_fit = y_fit - a_fit if mode == "residual" else y_fit
    xfit = to_x(fit_df, categories)
    models = {name: fit(xfit, target_fit, alpha, args.seed) for name, alpha in QUANTILES.items()}

    # Calibration
    offsets = dict(ZERO_OFFSETS)
    cal_note = None
    if args.no_calibration:
        cal_note = "calibration switched off"
    elif len(cal_df) < MIN_CAL_ROWS:
        cal_note = f"only {len(cal_df)} calibration rows (need {MIN_CAL_ROWS}); calibration skipped"
    else:
        y_cal = np.maximum(cal_df[TARGET].to_numpy(dtype=float), 0)
        sorted_cal = raw_sorted(models, to_x(cal_df, categories), anchors(cal_df), mode)
        offsets = fit_offsets(y_cal, sorted_cal)

    # Evaluation on the untouched test period
    a_te = anchors(test)
    y_te = np.maximum(test[TARGET].to_numpy(dtype=float), 0)
    sorted_te = raw_sorted(models, to_x(test, categories), a_te, mode)
    before = apply_array(sorted_te, ZERO_OFFSETS)
    after = apply_array(sorted_te, offsets)
    p10, p50, p90 = after

    cal_info = {
        "method": "one-sided quantile offsets fitted on the latest training days",
        "offsets": {k: round(v, 2) for k, v in offsets.items()},
        "calibrationRows": int(len(cal_df)),
        "calibrationDates": [min(cal_dates), max(cal_dates)],
        "note": cal_note,
        "testCoverageBefore": coverage(y_te, before[0], before[2]),
        "testCoverageAfter": coverage(y_te, p10, p90),
        "targets": {"shareActualBelowP10": 0.10, "shareActualBelowP90": 0.90, "shareInsideP10toP90": 0.80},
    }

    err_model = np.abs(y_te - p50)
    err_base = np.abs(y_te - a_te)
    test_dates = test["target_date"].to_numpy()

    def block(sel):
        if sel.sum() == 0:
            return {"rows": 0}
        m, b = float(err_model[sel].mean()), float(err_base[sel].mean())
        return {
            "rows": int(sel.sum()),
            "maeModel": round(m, 2),
            "maeBaseline": round(b, 2),
            "gainMinutes": round(b - m, 2),
            "gain95Range": bootstrap_gain(test_dates[sel], err_base[sel], err_model[sel]),
        }

    slices = {
        "overall": block(np.ones(len(test), dtype=bool)),
        "foggySeasonDecToFeb": block(test["month"].isin([12, 1, 2]).to_numpy()),
        "yesterdayWas60PlusMin": block(a_te >= SEVERE_MINUTES),
        "yesterdayUnder30Min": block(a_te < 30),
    }

    event = y_te >= SEVERE_MINUTES
    event_metrics = {"eventDefinition": f"delay of {SEVERE_MINUTES}+ minutes", "eventRows": int(event.sum())}
    if 0 < event.sum() < len(event):
        event_metrics["aucModelP50"] = round(float(roc_auc_score(event, p50)), 3)
        event_metrics["aucModelP90"] = round(float(roc_auc_score(event, p90)), 3)
        event_metrics["aucPersistence"] = round(float(roc_auc_score(event, a_te)), 3)
        event_metrics["aucGainP90vsPersistence95Range"] = bootstrap_auc_gain(test_dates, event, p90, a_te)

    metrics = {"mode": mode, "slices": slices, "event": event_metrics}

    ov, fog = slices["overall"], slices["foggySeasonDecToFeb"]
    overall_ok = ov["maeModel"] < ov["maeBaseline"] * (1 - MIN_IMPROVEMENT) and ov["gain95Range"][0] > 0
    fog_ok = fog["rows"] < MIN_FOG_ROWS or fog["maeModel"] <= fog["maeBaseline"]
    improves = bool(overall_ok and fog_ok)
    metrics["beatsBaseline"] = improves

    gains = models["p50"].booster_.feature_importance(importance_type="gain")
    total = float(gains.sum()) or 1.0
    top = sorted(zip(FEATURE_COLUMNS, gains), key=lambda x: x[1], reverse=True)[:8]
    top_features = [(name, round(float(g) / total, 3)) for name, g in top]

    version = "lgbm-q-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = STORE_DIR / version
    out.mkdir(parents=True, exist_ok=True)
    for name, model in models.items():
        model.booster_.save_model(str(out / f"{name}.txt"))

    (out / "meta.json").write_text(
        json.dumps(
            {
                "version": version,
                "targetMode": mode,
                "features": FEATURE_COLUMNS,
                "numeric": NUMERIC_FEATURES,
                "categorical": CATEGORICAL_FEATURES,
                "categories": categories,
                "metrics": metrics,
                "calibration": cal_info,
                "topFeatures": top_features,
                "data": meta,
                "trainedAt": datetime.now(timezone.utc).isoformat(),
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    print(json.dumps(metrics, indent=2))
    print("calibration:")
    print(json.dumps(cal_info, indent=2))
    print("most used features (share of total gain):")
    for name, share in top_features:
        print(f"  {name}: {share}")

    if improves or args.force_register:
        (STORE_DIR / "latest.txt").write_text(version, encoding="utf-8")
        print(f"[fog-mode] registered {version} as the active model")
    else:
        print(f"[fog-mode] {version} saved but NOT registered: it did not clearly beat the persistence baseline.")


if __name__ == "__main__":
    main()