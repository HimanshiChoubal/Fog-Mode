import json
import urllib.parse
import urllib.request

LAT, LON = 28.64, 77.22
DAY = "2025-12-20"

TESTS = [
    ("A previous-runs host, previous-day", "https://previous-runs-api.open-meteo.com/v1/forecast",
     "visibility_previous_day1,temperature_2m_previous_day1,dew_point_2m_previous_day1"),
    ("B historical-forecast host, same-day", "https://historical-forecast-api.open-meteo.com/v1/forecast",
     "visibility,temperature_2m,dew_point_2m"),
    ("C historical-forecast host, previous-day", "https://historical-forecast-api.open-meteo.com/v1/forecast",
     "visibility_previous_day1,temperature_2m_previous_day1,dew_point_2m_previous_day1"),
]

for name, url, hourly in TESTS:
    params = {
        "latitude": LAT, "longitude": LON,
        "start_date": DAY, "end_date": DAY,
        "hourly": hourly, "timezone": "Asia/Kolkata",
    }
    full = f"{url}?{urllib.parse.urlencode(params)}"
    print(f"\n== {name}")
    try:
        with urllib.request.urlopen(full, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        print("   request failed:", exc)
        continue
    if "error" in data:
        print("   API error:", data.get("reason"))
        continue
    h = data.get("hourly", {})
    for var in hourly.split(","):
        vals = h.get(var)
        if vals is None:
            print(f"   {var}: not returned")
            continue
        good = [v for v in vals if v is not None]
        sample = [round(v) for v in good[:6]]
        print(f"   {var}: {len(good)}/{len(vals)} hours have values, first values {sample}")