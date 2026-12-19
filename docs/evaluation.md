# Evaluation

All figures below are from the last registered model and the test period 2026-01-19 to 2026-12-12 (2,273 rows after the serving filter). Retraining changes them. The Admin page shows the current ones, and `ml-service/model_store/<version>/meta.json` has the full set.

## Delay model against persistence

Persistence means "tomorrow's delay equals the latest observed delay".

| Slice | Rows | Error, model | Error, persistence | 95% range of the gain |
|---|---|---|---|---|
| All | 2,273 | 17.66 min | 20.56 min | 0.76 to 5.41 min |
| December to February | 770 | 19.57 min | 20.46 min | -2.94 to 4.49 min |
| Latest delay under 30 min | 1,776 | 10.62 min | 11.53 min | 0.69 to 1.18 min |
| Latest delay 60+ min | 214 | 65.32 min | 82.48 min | -4.98 to 39.34 min |

The range comes from resampling whole days, so days are not treated as independent cases.

## Warning for 60+ minute delays

Scores (AUC, higher is better) over 208 cases: model p90 0.841, model p50 0.785, persistence 0.777. I did not compute a confidence range for these.

## Calibration of the delay ranges

| Share of actual delays | Target | Before | After |
|---|---|---|---|
| Below p10 | 0.10 | 0.098 | 0.101 |
| Below p90 | 0.90 | 0.883 | 0.949 |
| Inside p10 to p90 | 0.80 | 0.784 | 0.848 |

The calibration days were heavier than the test days, so the ranges are now a little wide. That is the safe direction for a warning tool.

## What the numbers support

- The model has a real, small improvement over persistence overall, and for trains already running well.
- In fog season it is **not** shown to be better. State it as "no worse".
- The gain for trains already running 60+ minutes late is large but not statistically certain (the range includes zero).
- There is one winter of data. Do not claim the model generalises to other winters.

## Other checks

| Check | Command | What it shows |
|---|---|---|
| Journey logic | `python eval\regression\run_regression.py` | 9 cases: validation messages, gaps, and rules every answer must satisfy (probabilities in range, quantiles ordered, levels matching probabilities) |
| Agent text | `python eval\agent-consistency\run_agent_eval.py` | The agent never invents a train, asks when details are missing, and its text never disagrees with the numbers (`textMismatches` must be 0). It also reports how often the model's text passes the checker. |
| Connection backtest | `python eval\connection_backtest.py` | Real pairs of trains at New Delhi, with what-if spare times, scored against what really happened (Brier score, precision and recall, reliability table) in `eval\calibration-reports` |
| Unit tests | Maven tests, agent `pytest`, policy `pytest` | Risk engine, checker rules, the fixed template passing its own checker, Cedar decisions |
| Model drift | `python eval\model_drift.py` | Whether the active model still beats persistence on the newest days (meaningful once live data keeps arriving) |
| Feature and baseline logic | `python -m pytest -q` in `ml-service` | Features never read the target day or later, baseline behaviour, calibration keeps ranges ordered |
| Agent parsing | `python -m pytest -q` in `agent-service` | The agent asks rather than guesses, and never uses a train number the passenger did not type |

The backtest and agent-evaluation results are not in this document, because they depend on your run. Copy the numbers from the reports into your write-up.