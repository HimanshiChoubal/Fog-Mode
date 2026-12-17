import json
import time
import urllib.parse
import urllib.request
from datetime import date

LAT, LON = 28.64, 77.22  # New Delhi
PREV = "https://previous-runs-api.open-meteo.com/v1/forecast"
HIST = "https://historical-forecast-api.open-meteo.com/v1/forecast"


def counts(url, day, variables):
    params = {
        "latitude": LAT, "longitude": LON,
        "start_date": day.isoformat(), "end_date": day.isoformat(),
        "hourly": ",".join(variables), "timezone": "Asia/Kolkata",
    }
    try:
        with urllib.request.urlopen(f"{url}?{urllib.parse.urlencode(params)}", timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        return {v: f"err {str(exc)[:30]}" for v in variables}
    h = data.get("hourly", {})
    return {v: sum(1 for x in h.get(v, []) if x is not None) for v in variables}


def num(x):
    return x if isinstance(x, int) else 0


def main():
    samples = [date(y, m, 15) for y in (2025, 2026) for m in range(1, 13) if (y, m) >= (2025, 2)]
    first_ok = None
    print("date        day-ahead temp+dew   same-day visibility   same-day temp+dew")
    for d in samples:
        a = counts(PREV, d, ["temperature_2m_previous_day1", "dew_point_2m_previous_day1"])
        time.sleep(0.3)
        b = counts(HIST, d, ["visibility", "temperature_2m", "dew_point_2m"])
        time.sleep(0.3)
        day_ahead = min(num(a["temperature_2m_previous_day1"]), num(a["dew_point_2m_previous_day1"]))
        same_vis = num(b["visibility"])
        same_td = min(num(b["temperature_2m"]), num(b["dew_point_2m"]))
        print(f"{d}  {day_ahead:>10}/24   {same_vis:>16}/24   {same_td:>14}/24")
        if day_ahead >= 20 and first_ok is None:
            first_ok = d
    print()
    if first_ok:
        print(f"Day-ahead weather first appears around {first_ok}.")
        print(f"Use --start {first_ok} for the backfill and --min-date {first_ok} for build_dataset.")
    else:
        print("No day-ahead weather found for any sample. Send me this output.")


if __name__ == "__main__":
    main()