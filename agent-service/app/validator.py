import re
from typing import List

from app.schemas import WarningDraft

MONTHS = "Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec"
CODE_WORDS_OK = {"OK", "AM", "PM", "IST"}

OVERCONFIDENT = [
    r"\bwill miss\b", r"\bcertain\b", r"\bdefinitely\b", r"\bguaranteed?\b", r"\bno chance of making\b",
]
SAFE_WORDS = [
    r"\bsafe\b", r"\bno risk\b", r"\bno problem\b", r"\bcomfortabl[ey]\b", r"\beasily\b",
    r"\bnothing to worry\b", r"\ball good\b", r"\blooks? ok\b",
]
ALARM_WORDS = [r"\blikely to miss\b", r"\bhigh risk\b", r"\bdanger", r"\bprobably miss\b"]
UNSUPPORTED_ON_TIME = [r"\bon time\b", r"\bon schedule\b", r"\bno delays?\b", r"\bpunctual", r"\bwithout delay"]




LEVEL_CONTRADICTIONS = {
    "green": [r"(?<!not )\bat risk\b", r"\blikely to (?:be )?missed?\b", r"\bunlikely to make\b"],
    "amber": [r"\blikely ok\b", r"\blooks? (?:ok|fine)\b", r"\blikely to (?:be )?missed?\b"],
    "red": [r"\blikely ok\b", r"\blooks? (?:ok|fine)\b", r"\bnot at risk\b"],
    "unknown": [r"\blikely ok\b", r"\blooks? (?:ok|fine)\b", r"\bat risk\b", r"\blikely to (?:be )?missed?\b"],
}

levels = {c["level"] for c in conns}
    if len(levels) == 1 and _any(LEVEL_CONTRADICTIONS.get(next(iter(levels)), []), headline):
        problems.append("headline: wording contradicts the connection level")

def _any(patterns: List[str], text: str) -> bool:
    return any(re.search(p, text, re.IGNORECASE) for p in patterns)


def _scan_numbers(text: str, allowed: dict, label: str) -> List[str]:
    problems: List[str] = []
    work = text

    def consume(pattern: str, check) -> None:
        nonlocal work

        def repl(m):
            msg = check(m)
            if msg:
                problems.append(f"{label}: {msg}")
            return " " * len(m.group(0))

        work = re.sub(pattern, repl, work, flags=re.IGNORECASE)

    def date_ok(m):
        return None if f"{int(m.group(1))} {m.group(2).title()}" in allowed["dates"] else f"date '{m.group(0)}' is not in the facts"

    def time_ok(m):
        return None if f"{int(m.group(1)):02d}:{m.group(2)}" in allowed["times"] else f"time '{m.group(0)}' is not in the facts"

    def pct_ok(m):
        return None if int(m.group(1)) in allowed["percents"] else f"percentage '{m.group(0)}' is not in the facts"

    def range_ok(m):
        bad = [v for v in (m.group(1), m.group(2)) if int(v) not in allowed["minutes"]]
        return f"minutes {', '.join(bad)} are not in the facts" if bad else None

    def mins_ok(m):
        return None if int(m.group(1)) in allowed["minutes"] else f"'{m.group(0)}' is not in the facts"

    consume(rf"\b(\d{{1,2}})\s+({MONTHS})\b", date_ok)
    consume(r"\b(\d{1,2}):(\d{2})\b", time_ok)
    consume(r"\b(\d{1,3})\s*%", pct_ok)
    consume(r"\b(\d{1,4})\s*(?:to|-|–)\s*(\d{1,4})\s*(?:mins?|minutes?)\b", range_ok)
    consume(r"\b(\d{1,4})\s*(?:[A-Za-z]+\s+){0,2}(?:mins?|minutes?)\b", mins_ok)
    consume(r"\b\d{1,2}\s*(?:hours?|hrs?)\b", lambda m: f"'{m.group(0)}' uses hours; only minutes are allowed")
    consume(r"\b\d{5}\b", lambda m: None if m.group(0) in allowed["trains"] else f"train {m.group(0)} is not in the facts")

    for leftover in re.findall(r"\d+", work):
        problems.append(f"{label}: the number {leftover} is not in the facts")
    return problems


def _scan_codes(text: str, allowed: dict, label: str) -> List[str]:
    out = []
    for tok in sorted(set(re.findall(r"\b[A-Z]{2,5}\b", text))):
        if tok not in allowed["codes"] and tok not in CODE_WORDS_OK:
            out.append(f"{label}: '{tok}' is not a station code from the facts")
    return out


def _check_connection(text: str, conn: dict, label: str) -> List[str]:
    problems: List[str] = []
    low = text.lower()

    if conn["status"] == "ok":
        if conn["missPercentText"].lower() not in low:
            problems.append(f"{label}: must state the miss chance exactly as '{conn['missPercentText']}'")
    elif "%" in text:
        problems.append(f"{label}: no percentage may be given when there is no estimate")

    if _any(OVERCONFIDENT, text):
        problems.append(f"{label}: overconfident wording")
    
    if _any(LEVEL_CONTRADICTIONS.get(conn["level"], []), text):
        problems.append(f"{label}: wording contradicts the connection's level ({conn['level']})")
    if conn["level"] in ("red", "amber") and _any(SAFE_WORDS, text):
        problems.append(f"{label}: reassuring wording on a risky connection")
    if conn["level"] == "green" and _any(ALARM_WORDS, text):
        problems.append(f"{label}: alarming wording on a connection that is likely OK")

    allowed_trains = set(conn["trains"])
    for t in re.findall(r"\b\d{5}\b", text):
        if t not in allowed_trains:
            problems.append(f"{label}: train {t} is not part of this connection")

    typical = [d["typical"] for d in (conn.get("firstTrainDelay"), conn.get("nextTrainDelay")) if d]
    if any(t > 0 for t in typical) and _any(UNSUPPORTED_ON_TIME, text):
        problems.append(f"{label}: says a train is on time, but the facts give a delay")

    if conn["level"] in ("red", "amber") and conn["alternatives"]:
        if str(conn["alternatives"][0]["train"]) not in text:
            problems.append(f"{label}: must name the first alternative train")
    return problems


def validate(draft: WarningDraft, facts: dict, allowed: dict) -> List[str]:
    problems: List[str] = []
    conns = facts["connections"]

    expected = sorted(c["fromLeg"] for c in conns)
    got = sorted(c.fromLeg for c in draft.connections)
    if expected != got:
        problems.append(f"expected connection entries {expected}, got {got}")

    headline = draft.headline.strip()
    if not headline or len(headline) > 140:
        problems.append("headline is empty or too long")
    problems += _scan_numbers(headline, allowed, "headline")
    problems += _scan_codes(headline, allowed, "headline")
    if any(c["level"] in ("red", "amber") for c in conns) and _any(SAFE_WORDS, headline):
        problems.append("headline: reassuring wording although a connection is at risk")
    if _any(OVERCONFIDENT, headline):
        problems.append("headline: overconfident wording")
    typicals = [d["typical"] for c in conns for d in (c.get("firstTrainDelay"), c.get("nextTrainDelay")) if d]
    if any(t > 0 for t in typicals) and _any(UNSUPPORTED_ON_TIME, headline):
        problems.append("headline: says a train is on time, but the facts give a delay")
    by_leg = {c["fromLeg"]: c for c in conns}
    for item in draft.connections:
        conn = by_leg.get(item.fromLeg)
        if conn is None:
            continue
        label = f"connection {item.fromLeg}"
        if not item.text.strip() or len(item.text) > 700:
            problems.append(f"{label}: text is empty or too long")
        problems += _scan_numbers(item.text, allowed, label)
        problems += _scan_codes(item.text, allowed, label)
        problems += _check_connection(item.text, conn, label)
    return problems