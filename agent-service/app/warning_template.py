from typing import Dict, List


def _connection_text(c: dict) -> str:
    station = c["station"]
    if c["status"] != "ok":
        return (
            f"Change at {station}: no delay estimate is available, so no probability is shown. "
            f"The schedule gives {c['scheduledGapMinutes']} min and you need {c['minChangeMinutes']} min to change."
        )

    pct = c["missPercentText"]
    lead = pct if pct.startswith("under") else f"about {pct}"
    parts = [f"Change at {station}: {lead} chance of missing the connection."]

    first, nxt = c.get("firstTrainDelay"), c.get("nextTrainDelay")
    if first:
        parts.append(
            f"Train {first['train']} is expected about {first['typical']} min late at {first['station']} "
            f"(usual range {first['low']} to {first['high']} min)."
        )
    if nxt:
        parts.append(
            f"Train {nxt['train']} is expected about {nxt['typical']} min late when it leaves {nxt['station']} "
            f"(usual range {nxt['low']} to {nxt['high']} min)."
        )

    slack = c["spareMinutes"]
    if slack >= 0:
        parts.append(f"The schedule leaves {slack} min spare after the {c['minChangeMinutes']} min needed to change.")
    else:
        parts.append(
            f"The schedule is already {abs(slack)} min short of the {c['minChangeMinutes']} min needed to change."
        )

    if c["level"] in ("red", "amber"):
        alts = c.get("alternatives") or []
        if alts:
            o = alts[0]
            sentence = f"Alternative: train {o['train']} {o['name']} leaves {o['station']} at {o['departs']}"
            if o.get("makeChancePercent") is not None:
                sentence += f", about {o['makeChancePercent']}% chance of making it"
            parts.append(sentence + ".")
        else:
            parts.append("No other direct train was found within a day.")
    return " ".join(parts)


def render(facts: dict) -> Dict:
    conns = facts["connections"]
    if not conns:
        return {"headline": "You have one train, so there is no connection to check.", "connections": []}

    levels = {c["level"] for c in conns}
    if "red" in levels:
        headline = "At least one connection is likely to be missed."
    elif "amber" in levels:
        headline = "At least one connection is at risk."
    elif "unknown" in levels:
        headline = "We could not estimate the risk for at least one connection."
    else:
        headline = "Your connections look OK."

    return {
        "headline": headline,
        "connections": [{"fromLeg": c["fromLeg"], "text": _connection_text(c)} for c in conns],
    }


def footer(facts: dict) -> List[str]:
    lines: List[str] = []
    conns = facts["connections"]
    if conns:
        lines.append("These are estimates from past delays, not guarantees.")
        lines.append(
            "Confidence: " + "; ".join(f"change at {c['station']}: {c['confidence']}" for c in conns) + "."
        )
        lines.append(
            "The two trains' delays are treated as independent. Fog often affects both, so real risk can differ."
        )
    if any(c["testData"] for c in conns):
        lines.append("Some estimates use mock or test data, not real train running status.")
    if not facts.get("predictionServiceAvailable", True):
        lines.append("The delay prediction service was not reachable.")
    return lines