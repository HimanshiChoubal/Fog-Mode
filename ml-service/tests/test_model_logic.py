from datetime import date, timedelta

import numpy as np

from app.fallback.persistence import DailyDelay, collapse_to_daily, predict_from_series
from app.features.definitions import anchor_delay, build_row
from app.models.calibration import apply_array, fit_offsets

TARGET = date(2026, 12, 10)


def row(own, upstream=None, spread=None, spread_prev=None, vis=None):
    return build_row(TARGET, own, upstream, "SUPERFAST", "NDLS", spread, spread_prev, vis)


def series(delays, source="live", last="2026-12-09"):
    """Newest first, the newest on `last`."""
    end = date.fromisoformat(last)
    return [DailyDelay((end - timedelta(days=i)).isoformat(), d, source) for i, d in enumerate(delays)]


# ---- features never look at the target day or later ----

def test_features_ignore_the_target_day_and_later():
    own = {"2026-12-09": 30, "2026-12-08": 20, "2026-12-10": 999, "2026-12-11": 999}
    r = row(own)
    assert r["delay_lag1"] == 30
    assert r["delay_lag2"] == 20
    assert r["delay_max7"] == 30


def test_no_row_without_a_recent_observation():
    assert row({"2026-11-20": 10}) is None


def test_days_since_the_last_observation_are_counted():
    r = row({"2026-12-07": 15})
    assert r["days_since_last_obs"] == 3
    assert r["delay_lag1"] is None


def test_upstream_delay_comes_from_the_day_before():
    r = row({"2026-12-09": 10}, upstream={"2026-12-09": 45, "2026-12-10": 500})
    assert r["upstream_delay_lag1"] == 45


def test_anchor_uses_the_latest_known_delay_and_floors_at_zero():
    assert anchor_delay({"delay_lag1": None, "delay_lag2": 40, "delay_lag3": 10}) == 40.0
    assert anchor_delay({"delay_lag1": -5, "delay_lag2": 40}) == 0.0
    assert anchor_delay({}) is None


# ---- the persistence baseline ----

def test_baseline_uses_the_latest_delay_and_keeps_the_order():
    p = predict_from_series(series([60, 50, 40, 55, 45, 50, 52, 48]), TARGET)
    assert p.p50 == 60
    assert p.p10 <= p.p50 <= p.p90


def test_no_history_gives_no_number():
    assert predict_from_series([], TARGET) is None


def test_mock_data_is_labelled_and_never_gets_medium_confidence():
    p = predict_from_series(series([10] * 10, "mock"), TARGET)
    assert p.data_source == "mock"
    assert p.confidence == "low"


def test_old_history_lowers_the_confidence():
    p = predict_from_series(series([20] * 10, last="2026-11-20"), TARGET)
    assert p.confidence == "low"
    assert any("days before the target date" in n for n in p.notes)


def test_recent_real_history_can_reach_medium_confidence():
    assert predict_from_series(series([20] * 10), TARGET).confidence == "medium"


def test_the_latest_snapshot_of_each_day_is_kept():
    daily = collapse_to_daily([
        {"runDate": "2026-12-09", "delayMinutes": 30, "source": "live"},
        {"runDate": "2026-12-09", "delayMinutes": 10, "source": "live"},
        {"runDate": "2026-12-08", "delayMinutes": 5},
    ])
    assert [(d.run_date, d.delay_minutes) for d in daily] == [("2026-12-09", 30), ("2026-12-08", 5)]


# ---- calibration ----

def test_calibration_hits_the_target_rates_on_its_own_data():
    y = np.linspace(0, 100, 1001)
    raw = np.vstack([np.zeros_like(y), np.full_like(y, 10.0), np.full_like(y, 20.0)])
    out = apply_array(raw, fit_offsets(y, raw))
    assert abs(np.mean(y < out[0]) - 0.10) < 0.02
    assert abs(np.mean(y <= out[2]) - 0.90) < 0.02


def test_calibrated_quantiles_stay_ordered_and_never_negative():
    raw = np.vstack([[5.0, 0.0], [10.0, 1.0], [20.0, 2.0]])
    out = apply_array(raw, {"p10": 50.0, "p50": 0.0, "p90": -100.0})
    assert (out >= 0).all()
    assert (out[0] <= out[1]).all()
    assert (out[1] <= out[2]).all()