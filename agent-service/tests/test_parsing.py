from datetime import date

import pytest

from app import parsing
from app.schemas import ParsedJourney, ParsedLeg

STATIONS = [
    {"code": "NGP", "name": "Nagpur"},
    {"code": "NDLS", "name": "New Delhi"},
    {"code": "DLI", "name": "Delhi Jn"},
    {"code": "ASR", "name": "Amritsar Jn"},
]
TODAY = date(2026, 12, 17)


@pytest.fixture(autouse=True)
def fake_backend(monkeypatch):
    def search(q):
        ql = q.lower()
        return [s for s in STATIONS if s["code"].lower() == ql or ql in s["name"].lower()]

    monkeypatch.setattr(parsing.backend, "search_stations", search)
    monkeypatch.setattr(parsing.backend, "trains_between", lambda frm, to, day: [])
    parsing._search.cache_clear()
    yield
    parsing._search.cache_clear()


def leg(train="12723", board="NGP", alight="NDLS"):
    return ParsedLeg(trainNumber=train, boardStation=board, alightStation=alight)


# ---- station names ----

def test_codes_and_names_resolve():
    assert parsing.resolve_station("NGP") == ("NGP", [])
    assert parsing.resolve_station("Nagpur") == ("NGP", [])
    assert parsing.resolve_station("New Delhi") == ("NDLS", [])


def test_an_ambiguous_name_is_not_guessed():
    code, options = parsing.resolve_station("Delhi")
    assert code is None
    assert {o["code"] for o in options} == {"NDLS", "DLI"}


def test_an_unknown_station_resolves_to_nothing():
    assert parsing.resolve_station("Atlantis") == (None, [])


# ---- asking instead of guessing ----

def test_a_missing_date_gets_a_question():
    journey, question = parsing.interpret(ParsedJourney(travelDate=None, legs=[leg()]), "12723 NGP to NDLS")
    assert journey is None
    assert "date" in question


def test_a_train_number_the_passenger_never_typed_is_not_used():
    parsed = ParsedJourney(travelDate="2026-12-26", legs=[leg(train="12723")])
    journey, question = parsing.interpret(parsed, "from Nagpur to New Delhi on 26 Dec 2026")
    assert journey is None
    assert "train number" in question


def test_an_ambiguous_station_gets_a_question_with_the_options():
    parsed = ParsedJourney(travelDate="2026-12-26", legs=[leg(alight="Delhi")])
    journey, question = parsing.interpret(parsed, "12723 from Nagpur to Delhi on 26 Dec 2026")
    assert journey is None
    assert "New Delhi (NDLS)" in question and "Delhi Jn (DLI)" in question


def test_a_complete_journey_goes_through():
    parsed = ParsedJourney(travelDate="2026-12-26", legs=[leg(), leg("12497", "NDLS", "ASR")])
    journey, question = parsing.interpret(parsed, "12723 NGP to NDLS then 12497 NDLS to ASR on 26 Dec 2026")
    assert question is None
    assert journey["travelDate"] == "2026-12-26"
    assert [l["trainNumber"] for l in journey["legs"]] == ["12723", "12497"]


def test_no_legs_gets_a_question():
    journey, question = parsing.interpret(ParsedJourney(travelDate="2026-12-26", legs=[]), "what is the weather")
    assert journey is None
    assert question


# ---- the fallback that needs no language model ----

def test_rules_read_trains_codes_and_a_date():
    parsed = parsing.rule_parse("12723 NGP NDLS on 26 Dec 2026, then 12497 NDLS ASR", TODAY)
    assert parsed.travelDate == "2026-12-26"
    assert [(l.trainNumber, l.boardStation, l.alightStation) for l in parsed.legs] == [
        ("12723", "NGP", "NDLS"),
        ("12497", "NDLS", "ASR"),
    ]


def test_rules_understand_tomorrow():
    parsed = parsing.rule_parse("12723 NGP NDLS tomorrow", TODAY)
    assert parsed.travelDate == "2026-12-18"


def test_a_date_without_a_year_means_the_next_one():
    parsed = parsing.rule_parse("12723 NGP NDLS on 5 Jan", TODAY)
    assert parsed.travelDate == "2027-01-05"