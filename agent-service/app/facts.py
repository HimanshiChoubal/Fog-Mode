from datetime import datetime
from typing import Any, Dict, Optional, Tuple

LEVEL_WORDS = {
    "green": "likely OK",
    "amber": "at risk",
    "red": "likely to be missed",
    "unknown": "no estimate",
}


def _dt(value: Any) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def build_facts(resp: Dict[str, Any]) -> Tuple[dict, dict]:
    """Returns (facts, allowed). facts is what the wording is based on.
    allowed lists every number, date, time, train and station code that the text may contain."""
    assessment = resp["assessment"]
    journey = assessment["journey"]
    allowed = {"dates": set(), "times": set(), "percents": set(), "minutes": set(), "trains": set(), "codes": set()}

    def when(value: Any) -> str:
        dt = _dt(value)
        if dt is None:
            return str(value)
        day = f"{dt.day} {dt.strftime('%b')}"
        clock = dt.strftime("%H:%M")
        allowed["dates"].add(day)
        allowed["times"].add(clock)
        return f"{day} {clock}"

    def delay(e: Optional[dict]) -> Optional[dict]:
        if not e or e.get("status") != "ok" or e.get("p50") is None:
            return None
        for key in ("p10", "p50", "p90"):
            allowed["minutes"].add(int(e[key]))
        return {
            "train": e["trainNumber"],
            "station": e["stationCode"],
            "typical": int(e["p50"]),
            "low": int(e["p10"]),
            "high": int(e["p90"]),
        }

    legs, legs_by_no = [], {}
    for leg in journey["legs"]:
        legs_by_no[leg["number"]] = leg
        allowed["trains"].add(str(leg["trainNumber"]))
        allowed["codes"].update([leg["boardCode"], leg["alightCode"]])
        legs.append(
            {
                "leg": leg["number"],
                "train": leg["trainNumber"],
                "name": leg["trainName"],
                "from": f'{leg["boardName"]} ({leg["boardCode"]})',
                "departs": when(leg["scheduledDeparture"]),
                "to": f'{leg["alightName"]} ({leg["alightCode"]})',
                "arrives": when(leg["scheduledArrival"]),
            }
        )

    connections = []
    for i, c in enumerate(journey["connections"]):
        r = assessment["connections"][i]
        allowed["codes"].update([c["arriveStationCode"], c["departStationCode"]])
        gap, need, slack = int(c["scheduledBufferMinutes"]), int(c["minTransferMinutes"]), int(r["slackMinutes"])
        allowed["minutes"].update([gap, need, abs(slack)])

        pct_text = None
        if r["status"] == "ok" and r.get("missPercent") is not None:
            pct = int(r["missPercent"])
            pct_text = "under 1%" if pct == 0 else f"{pct}%"
            allowed["percents"].add(1 if pct == 0 else pct)

        options = []
        entry = next(
            (a for a in resp.get("alternatives", []) if a["fromLeg"] == c["fromLeg"] and a["toLeg"] == c["toLeg"]),
            None,
        )
        for o in (entry or {}).get("options", [])[:3]:
            allowed["trains"].add(str(o["trainNumber"]))
            allowed["codes"].update([o["boardCode"], o["alightCode"]])
            make = o.get("makeConnectionPercent")
            if make is not None:
                allowed["percents"].add(int(make))
            exp = o.get("expectedDelayMinutes")
            if exp is not None:
                allowed["minutes"].add(int(exp))
            options.append(
                {
                    "train": o["trainNumber"],
                    "name": o["trainName"],
                    "station": f'{o["boardName"]} ({o["boardCode"]})',
                    "departs": when(o["scheduledDeparture"]),
                    "arrives": when(o["scheduledArrival"]),
                    "makeChancePercent": None if make is None else int(make),
                }
            )

        connections.append(
            {
                "fromLeg": c["fromLeg"],
                "toLeg": c["toLeg"],
                "station": c["arriveStationName"],
                "stationCode": c["arriveStationCode"],
                "departStationCode": c["departStationCode"],
                "level": r["level"],
                "levelWords": LEVEL_WORDS.get(r["level"], "no estimate"),
                "status": r["status"],
                "missPercentText": pct_text,
                "scheduledGapMinutes": gap,
                "minChangeMinutes": need,
                "spareMinutes": slack,
                "firstTrainDelay": delay(r.get("arrivalDelay")),
                "nextTrainDelay": delay(r.get("departureDelay")),
                "confidence": r.get("confidence", "none"),
                "testData": bool(r.get("testData")),
                "alternatives": options,
                "trains": [
                    str(legs_by_no[c["fromLeg"]]["trainNumber"]),
                    str(legs_by_no[c["toLeg"]]["trainNumber"]),
                ]
                + [str(o["train"]) for o in options],
            }
        )

    facts = {
        "travelDate": str(journey["travelDate"]),
        "legs": legs,
        "connections": connections,
        "modelVersion": assessment.get("modelVersion"),
        "predictionServiceAvailable": bool(assessment.get("predictionServiceAvailable", True)),
    }
    return facts, allowed