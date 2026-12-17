import json
import os
import sys
from pathlib import Path

from opensearchpy import OpenSearch, helpers

ROOT = Path(__file__).resolve().parents[3]
OPENSEARCH_URL = os.getenv("OPENSEARCH_URL", "http://localhost:9201")
STATIONS_FILE = ROOT / "data" / "stations" / "stations.json"
TIMETABLE_FILE = ROOT / "data" / "timetable" / "sample_timetable.json"

STATIONS_INDEX = os.getenv("OPENSEARCH_INDEX_STATIONS", "fog-stations")
TIMETABLE_INDEX = os.getenv("OPENSEARCH_INDEX_TIMETABLE", "fog-timetable")


def load_json(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def station_actions(stations: list):
    for s in stations:
        yield {
            "_index": STATIONS_INDEX,
            "_id": s["code"],
            "_source": {
                "code": s["code"],
                "name": s["name"],
                "state": s.get("state"),
                "location": s["location"],
                "isJunction": s.get("isJunction", False),
                "minTransferMinutes": s.get("minTransferMinutes", 30),
                "nearbyStations": s.get("nearbyStations", []),
            },
        }


def timetable_actions(trains: list, station_names: dict):
    for t in trains:
        stops = t["stops"]
        origin = stops[0]["stationCode"]
        destination = stops[-1]["stationCode"]
        for seq, stop in enumerate(stops):
            code = stop["stationCode"]
            yield {
                "_index": TIMETABLE_INDEX,
                "_id": f'{t["trainNumber"]}-{seq}',
                "_source": {
                    "trainNumber": t["trainNumber"],
                    "trainName": t["trainName"],
                    "trainType": t.get("trainType", "OTHER"),
                    "runsOn": t["runsOn"],
                    "stopSequence": seq,
                    "stationCode": code,
                    "stationName": station_names.get(code, code),
                    "arrival": stop.get("arrival"),
                    "departure": stop.get("departure"),
                    "dayOffset": stop.get("dayOffset", 0),
                    "distanceKm": stop.get("distanceKm"),
                    "originCode": origin,
                    "destinationCode": destination,
                },
            }


def main():
    client = OpenSearch(hosts=[OPENSEARCH_URL])
    if not client.ping():
        print(f"[fog-mode] cannot reach OpenSearch at {OPENSEARCH_URL}")
        sys.exit(1)

    stations = load_json(STATIONS_FILE)["stations"]
    trains = load_json(TIMETABLE_FILE)["trains"]
    station_names = {s["code"]: s["name"] for s in stations}

    ok, errors = helpers.bulk(client, station_actions(stations), raise_on_error=False)
    print(f"[fog-mode] stations indexed: {ok}, errors: {len(errors)}")

    ok, errors = helpers.bulk(
        client, timetable_actions(trains, station_names), raise_on_error=False
    )
    print(f"[fog-mode] timetable stops indexed: {ok}, errors: {len(errors)}")

    client.indices.refresh(index=f"{STATIONS_INDEX},{TIMETABLE_INDEX}")
    print("[fog-mode] done.")


if __name__ == "__main__":
    main()