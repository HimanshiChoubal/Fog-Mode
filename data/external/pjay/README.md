---
license: cc-by-4.0
pretty_name: Indian Railways train delays
configs:
- config_name: 2026-10-10_
  default: true
  data_files: data/**/*.parquet
- config_name: 2025-02-08_2026-02-07
  data_files: 2025-02-08_2026-02-07/**/*.parquet
---

# Indian Railways train delays

Scheduled and actual arrival and departure times for Indian Railways passenger train runs, one row per stop of each run. Each config covers a date range and comes from one source; both share the same columns. Every Parquet file holds the runs that finished on the date in its name, so filter on `start_date` to select runs by the day they started.

## 2026-10-10_

Collected by us from NTES (National Train Enquiry System, run by CRIS) once each run has finished, and published the next day. A new file is added each day and published files never change. NTES fills in times for stations that did not report, so `arrival_reported` and `departure_reported` say whether each time was reported or estimated, and `run_quality` summarises them per run. Runs can be completed, cancelled, partially cancelled, diverted or incomplete (we gave up waiting for them to finish).

## 2025-02-08_2026-02-07

Converted from the Kaggle dataset [Indian Railways Delay Dataset](https://www.kaggle.com/datasets/rxydenxd/indian-railways-delay-dataset) by rxydenxd, published under the MIT licence (Copyright (c) rxydenxd). Thanks to its authors. Its upstream source is not stated, so this config was not collected by us and we cannot vouch for it beyond the checks below.

The source gives one delay per stop and a single timetable snapshot. Scheduled times come from that snapshot and actual times are scheduled time plus delay. The delay counts as the departure delay at the origin and the arrival delay everywhere else, so intermediate stops have an actual arrival but no actual departure. `arrival_reported`, `departure_reported` and `run_quality` are null because the source does not say how a time was obtained. `status` is always `completed`: cancelled and diverted runs cannot be told apart and are absent. `category` comes from our own NTES crawl where we have the train, and otherwise from the source's train type where it clearly matches an NTES code; it is empty for premium trains (a mixed group in the source) and trains with conflicting types.

Only clean runs are kept: a run is dropped whole if any of its stops fails a check. Of the source's 1,895,758 runs, 1,093,348 are kept (17,522,150 of 38,428,703 rows). Dropped runs:

- 486,704 named a station missing from the train's timetable;
- 279,893 had actual times going backwards between consecutive stops;
- 27,139 had no delay at any stop;
- 6,127 had a delay over 12 hours;
- 2,547 had scheduled times going backwards.

## Columns

- `train_number`, `train_name`: the train.
- `category`: NTES train type code, for example `RAJ` (Rajdhani), `SHT` (Shatabdi), `VNDB` (Vande Bharat), `SUF` (superfast), `MEX` (mail/express), `PAS` (passenger).
- `start_date`: the date the run left its origin.
- `status`: how the run ended.
- `seq`: order of the stop within the run.
- `station_code`: Indian Railways station code.
- `scheduled_arrival`, `scheduled_departure`, `actual_arrival`, `actual_departure`: timestamps in IST (+05:30); the origin has no arrival and the destination no departure.
- `arrival_reported`, `departure_reported`: whether the actual time was reported by the station rather than estimated.
- `arrival_delay_min`, `departure_delay_min`: actual minus scheduled, in minutes.
- `run_quality`: share of the run's scheduled times that were reported, from 0 to 1.
