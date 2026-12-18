from app.facts import build_facts
from app.schemas import ConnectionText, WarningDraft
from app.validator import validate
from app.warning_template import render


def make_response(level="green", miss=0, with_alt=False):
    legs = [
        {"number": 1, "trainNumber": "12723", "trainName": "Telangana Express", "trainType": "SUPERFAST",
         "boardCode": "NGP", "boardName": "Nagpur", "alightCode": "NDLS", "alightName": "New Delhi",
         "scheduledDeparture": "2026-12-26T16:50:00", "scheduledArrival": "2026-12-27T09:30:00"},
        {"number": 2, "trainNumber": "12497", "trainName": "Shan-e-Punjab Express", "trainType": "SUPERFAST",
         "boardCode": "NDLS", "boardName": "New Delhi", "alightCode": "ASR", "alightName": "Amritsar Jn",
         "scheduledDeparture": "2026-12-27T15:15:00", "scheduledArrival": "2026-12-27T22:45:00"},
    ]
    conn = {"fromLeg": 1, "toLeg": 2, "arriveStationCode": "NDLS", "arriveStationName": "New Delhi",
            "departStationCode": "NDLS", "departStationName": "New Delhi",
            "scheduledArrival": "2026-12-27T09:30:00", "scheduledDeparture": "2026-12-27T15:15:00",
            "scheduledBufferMinutes": 345, "minTransferMinutes": 40, "stationChange": False}
    risk = {"fromLeg": 1, "toLeg": 2, "stationName": "New Delhi", "scheduledBufferMinutes": 345,
            "minTransferMinutes": 40, "slackMinutes": 305, "status": "ok", "missPercent": miss,
            "level": level, "confidence": "medium", "testData": False,
            "arrivalDelay": {"trainNumber": "12723", "stationCode": "NDLS", "status": "ok",
                             "p10": 2, "p50": 13, "p90": 82},
            "departureDelay": {"trainNumber": "12497", "stationCode": "NDLS", "status": "ok",
                               "p10": 0, "p50": 0, "p90": 41}}
    alts = []
    if with_alt:
        alts = [{"fromLeg": 1, "toLeg": 2, "notes": [], "options": [
            {"trainNumber": "12013", "trainName": "Amritsar Shatabdi", "boardCode": "NDLS",
             "boardName": "New Delhi", "alightCode": "ASR", "alightName": "Amritsar Jn",
             "scheduledDeparture": "2026-12-28T07:20:00", "scheduledArrival": "2026-12-28T13:35:00",
             "makeConnectionPercent": 90, "expectedDelayMinutes": 10}]}]
    return {"status": "ok", "assessment": {"journey": {"travelDate": "2026-12-26", "legs": legs,
            "connections": [conn]}, "connections": [risk], "modelVersion": "x",
            "predictionServiceAvailable": True, "warnings": []}, "alternatives": alts}


def draft_from(text, headline="Your connection is at risk."):
    return WarningDraft(headline=headline, connections=[ConnectionText(fromLeg=1, text=text)])


def test_template_passes_the_validator():
    for level, miss, alt in [("green", 0, False), ("red", 72, True), ("amber", 20, False)]:
        facts, allowed = build_facts(make_response(level, miss, alt))
        rendered = render(facts)
        draft = WarningDraft(
            headline=rendered["headline"],
            connections=[ConnectionText(**c) for c in rendered["connections"]],
        )
        assert validate(draft, facts, allowed) == []


def test_invented_percentage_is_rejected():
    facts, allowed = build_facts(make_response("red", 72, True))
    problems = validate(draft_from("There is a 45% chance of missing it. Train 12013 leaves at 07:20."), facts, allowed)
    assert any("45%" in p for p in problems)


def test_invented_train_is_rejected():
    facts, allowed = build_facts(make_response("red", 72, True))
    problems = validate(draft_from("About 72% chance of missing it. Take train 12951 instead."), facts, allowed)
    assert any("12951" in p for p in problems)


def test_missing_percentage_is_rejected():
    facts, allowed = build_facts(make_response("red", 72, True))
    problems = validate(draft_from("You are likely to miss it. Take train 12013."), facts, allowed)
    assert any("exactly" in p for p in problems)


def test_reassuring_words_on_a_risky_connection_are_rejected():
    facts, allowed = build_facts(make_response("red", 72, True))
    problems = validate(draft_from("About 72% chance of missing it, but it is safe. Train 12013."), facts, allowed)
    assert any("reassuring" in p for p in problems)

def test_on_time_claim_is_rejected_when_a_delay_is_expected():
    facts, allowed = build_facts(make_response("green", 0, False))
    problems = validate(
        draft_from("Under 1% chance of missing it, and both trains run on time.", headline="Your connections look OK."),
        facts,
        allowed,
    )
    assert any("on time" in p for p in problems)    

def test_wording_that_contradicts_the_level_is_rejected():
    facts, allowed = build_facts(make_response("green", 0, False))
    problems = validate(
        draft_from("Under 1% chance of missing it, but the connection is at risk.", headline="Your connections look OK."),
        facts,
        allowed,
    )
    assert any("contradicts" in p for p in problems)


def test_not_at_risk_is_fine_for_a_green_connection():
    facts, allowed = build_facts(make_response("green", 0, False))
    problems = validate(
        draft_from("Under 1% chance of missing it, so you are not at risk.", headline="Your connections look OK."),
        facts,
        allowed,
    )
    assert problems == []    