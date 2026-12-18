import json
import os
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
BASE = os.getenv("BACKEND_URL", "http://127.0.0.1:8080")
TOKEN = os.getenv("INTERNAL_SERVICE_TOKEN", "change-me-to-a-long-random-string")
RED_FROM = float(os.getenv("MISS_PROBABILITY_THRESHOLD", "0.40"))
AMBER_FROM = 0.15
CONFIDENCE = {"none", "low", "medium", "high"}


def level_for(p):
    return "red" if p >= RED_FROM else ("amber" if p >= AMBER_FROM else "green")


def invariants(body):
    """Properties that must hold for every successful answer, whatever the data."""
    problems = []
    assessment = body["assessment"]
    risks = assessment["connections"]
    if len(risks) != len(assessment["journey"]["connections"]):
        problems.append("risk entries do not match the connections")

    for i, r in enumerate(risks, 1):
        tag = f"connection {i}"
        if r["status"] == "ok":
            p = r["missProbability"]
            if p is None or not 0 <= p <= 1:
                problems.append(f"{tag}: probability outside 0..1")
                continue
            if abs(r["missPercent"] - round(p * 100)) > 1:
                problems.append(f"{tag}: percent does not match the probability")
            if r["level"] != level_for(p):
                problems.append(f"{tag}: level {r['level']} does not match probability {p:.2f}")
            for key in ("arrivalDelay", "departureDelay"):
                e = r[key]
                if not (0 <= e["p10"] <= e["p50"] <= e["p90"]):
                    problems.append(f"{tag}: {key} quantiles are not ordered or are negative")
            if r["confidence"] not in CONFIDENCE:
                problems.append(f"{tag}: unknown confidence {r['confidence']}")
        elif r["missProbability"] is not None:
            problems.append(f"{tag}: a probability is shown without an estimate")

    for alt in body.get("alternatives", []):
        for o in alt["options"]:
            m = o["makeConnectionPercent"]
            if m is not None and not 0 <= m <= 100:
                problems.append(f"alternative {o['trainNumber']}: chance outside 0..100")
            if o["scheduledArrival"] <= o["scheduledDeparture"]:
                problems.append(f"alternative {o['trainNumber']}: arrives before it departs")
    return problems


def check(case):
    expect = case["expect"]
    r = requests.post(f"{BASE}/internal/v1/journeys/assess", json=case["request"],
                      headers={"X-Internal-Token": TOKEN}, timeout=120)
    try:
        body = r.json()
    except ValueError:
        return [f"response was not JSON (HTTP {r.status_code})"]

    problems = []
    if r.status_code != expect["http"]:
        problems.append(f"HTTP {r.status_code}, expected {expect['http']}")
    if body.get("status") != expect["status"]:
        problems.append(f"status {body.get('status')}, expected {expect['status']}")
    if "errorContains" in expect and not any(expect["errorContains"] in e for e in body.get("errors", [])):
        problems.append(f"no error contains '{expect['errorContains']}': {body.get('errors')}")

    if r.status_code == 200 and body.get("status") == "ok":
        conns = body["assessment"]["journey"]["connections"]
        if "connections" in expect and len(conns) != expect["connections"]:
            problems.append(f"{len(conns)} connections, expected {expect['connections']}")
        if conns:
            if "scheduledGapMinutes" in expect and conns[0]["scheduledBufferMinutes"] != expect["scheduledGapMinutes"]:
                problems.append(f"gap {conns[0]['scheduledBufferMinutes']}, expected {expect['scheduledGapMinutes']}")
            if "minTransferMinutes" in expect and conns[0]["minTransferMinutes"] != expect["minTransferMinutes"]:
                problems.append(f"minimum change {conns[0]['minTransferMinutes']}, expected {expect['minTransferMinutes']}")
        problems += invariants(body)
    return problems


def main():
    cases = json.loads((ROOT / "eval" / "gold-journeys" / "gold.json").read_text(encoding="utf-8"))
    failed = 0
    for case in cases:
        try:
            problems = check(case)
        except requests.RequestException as exc:
            problems = [f"request failed: {str(exc)[:100]}"]
        if problems:
            failed += 1
            print(f"[FAIL] {case['name']}")
            for p in problems:
                print(f"         {p}")
        else:
            print(f"[ OK ] {case['name']}")
    print(f"\n{len(cases) - failed} of {len(cases)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()