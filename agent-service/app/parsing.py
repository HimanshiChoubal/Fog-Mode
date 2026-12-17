import re
from datetime import date, timedelta
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

from app import backend_client as backend
from app.schemas import ParsedJourney, ParsedLeg

FIVE_DIGITS = re.compile(r"\b\d{5}\b")
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun",
                                      "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


@lru_cache(maxsize=256)
def _search(query: str) -> tuple:
    return tuple(backend.search_stations(query))


def resolve_station(text: Optional[str]) -> Tuple[Optional[str], List[Dict[str, Any]]]:
    """(code, []) when exactly one station matches. (None, options) when none or several do."""
    q = (text or "").strip()
    if not q:
        return None, []
    hits = list(_search(q))
    exact = [h for h in hits if str(h["code"]).upper() == q.upper()]
    if exact:
        return exact[0]["code"], []
    named = [h for h in hits if str(h.get("name", "")).lower() == q.lower()]
    if len(named) == 1:
        return named[0]["code"], []
    if len(hits) == 1:
        return hits[0]["code"], []
    return None, hits


def parse_date(value: Any) -> Optional[date]:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        return None


def _safe_date(y: int, m: int, d: int) -> Optional[date]:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _rule_date(message: str, today: date) -> Optional[date]:
    low = message.lower()
    if "day after tomorrow" in low:
        return today + timedelta(days=2)
    if "tomorrow" in low:
        return today + timedelta(days=1)
    if re.search(r"\btoday\b", low):
        return today
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", message)
    if m:
        return _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.search(r"\b(\d{1,2})[-/](\d{1,2})[-/](\d{4})\b", message)
    if m:
        return _safe_date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    m = re.search(r"\b(\d{1,2})\s*([A-Za-z]{3})[a-z]*\.?(?:,?\s+(\d{4}))?", message)
    if m and m.group(2).lower() in MONTHS:
        month, day = MONTHS[m.group(2).lower()], int(m.group(1))
        year = int(m.group(3)) if m.group(3) else today.year
        d = _safe_date(year, month, day)
        if d and not m.group(3) and d < today:
            d = _safe_date(year + 1, month, day)
        return d
    return None


def rule_parse(message: str, today: date) -> ParsedJourney:
    """Fallback without the language model. Understands: train numbers, UPPERCASE station codes, a date."""
    legs: List[ParsedLeg] = []
    for m in re.finditer(r"\b\d{5}\b|\b[A-Z]{2,5}\b", message):
        tok = m.group(0)
        if tok.isdigit():
            legs.append(ParsedLeg(trainNumber=tok))
            continue
        if not legs:
            continue
        leg = legs[-1]
        if leg.boardStation and leg.alightStation:
            continue
        if any(str(h["code"]).upper() == tok for h in _search(tok)):
            if leg.boardStation is None:
                leg.boardStation = tok
            elif leg.alightStation is None:
                leg.alightStation = tok
    d = _rule_date(message, today)
    return ParsedJourney(travelDate=d.isoformat() if d else None, legs=legs)


def _station_question(n: int, verb: str, typed: Optional[str], options: List[Dict[str, Any]]) -> str:
    if options:
        names = "; ".join(f"{h['name']} ({h['code']})" for h in options[:5])
        return f"Which station do you mean for leg {n}: {names}?"
    if typed and typed.strip():
        return f"I could not find a station called '{typed.strip()}'. Please give the station name or code where you {verb} for leg {n}."
    return f"Where do you {verb} for leg {n}?"


def _train_question(n: int, board: str, alight: str, day: date) -> str:
    base = f"Which train number is leg {n}?"
    if n != 1:
        return base
    trips = backend.trains_between(board, alight, day.isoformat())[:4]
    if not trips:
        return base
    items = []
    for t in trips:
        dep = str(t.get("departure", ""))
        clock = dep[11:16] if len(dep) >= 16 else ""
        items.append(f"{t['trainNumber']} {t['trainName']}" + (f" (leaves {clock})" if clock else ""))
    return f"{base} Trains from {board} to {alight} around {day.strftime('%d %b %Y')}: " + "; ".join(items) + "."


def interpret(parsed: ParsedJourney, message: str) -> Tuple[Optional[dict], Optional[str]]:
    """(journey, None) when everything needed is present and resolved, else (None, question)."""
    day = parse_date(parsed.travelDate)
    if day is None:
        return None, "Which date will you board your first train? For example 26 Dec 2026."
    if not parsed.legs:
        return None, "Which trains are you taking? Give each train number and where you board and leave it."

    typed_numbers = set(FIVE_DIGITS.findall(message))
    legs = []
    for i, leg in enumerate(parsed.legs[:4], 1):
        board, board_opts = resolve_station(leg.boardStation)
        if board is None:
            return None, _station_question(i, "board", leg.boardStation, board_opts)
        alight, alight_opts = resolve_station(leg.alightStation)
        if alight is None:
            return None, _station_question(i, "get off", leg.alightStation, alight_opts)
        train = (leg.trainNumber or "").strip()
        if not train or train not in typed_numbers:
            return None, _train_question(i, board, alight, day)
        legs.append({"trainNumber": train, "boardStation": board, "alightStation": alight})
    return {"travelDate": day.isoformat(), "legs": legs}, None