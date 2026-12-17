import logging
from datetime import datetime, timedelta, timezone
from typing import List

from app import backend_client as backend
from app import llm, parsing
from app.config import settings
from app.facts import build_facts
from app.schemas import ChatRequest, ChatResponse, ConnectionText, JourneyOut, LegOut, WarningOut
from app.validator import validate
from app.warning_template import footer, render

log = logging.getLogger("fogmode.agent")
IST = timezone(timedelta(hours=5, minutes=30))


def handle_chat(req: ChatRequest) -> ChatResponse:
    message = req.message.strip()
    today = req.today or datetime.now(IST).date()

    # 1. Understand the message
    parsed, from_llm = None, False
    if settings.llm_enabled:
        try:
            parsed = llm.parse_journey(message, today)
            from_llm = True
        except Exception:
            log.exception("The language model could not parse the message")
    if parsed is None:
        parsed = parsing.rule_parse(message, today)

    try:
        journey, question = parsing.interpret(parsed, message)
        if journey is None and from_llm:
            fallback_journey, _ = parsing.interpret(parsing.rule_parse(message, today), message)
            if fallback_journey:
                journey, question = fallback_journey, None
    except backend.BackendError:
        return ChatResponse(status="error", problems=["The journey service is not reachable."])

    if journey is None:
        return ChatResponse(status="needs_info", question=question)

    # 2. Let the engines compute everything
    try:
        code, body = backend.assess(journey)
    except backend.BackendError:
        return ChatResponse(status="error", problems=["The journey service is not reachable."])
    if code in (400, 422):
        return ChatResponse(status="invalid", problems=body.get("errors") or ["The journey is not valid."])
    if code != 200 or body.get("status") != "ok":
        return ChatResponse(status="error", problems=["The journey could not be assessed right now."])

    facts, allowed = build_facts(body)

    # 3. Wording: the model writes, the checker verifies, the template is the fallback
    draft, source, attempts, problems = None, "template", 0, []
    if facts["connections"] and settings.llm_enabled:
        for _ in range(1 + settings.llm_retries):
            attempts += 1
            try:
                candidate = llm.write_warning(facts)
            except Exception as exc:
                log.exception("The language model could not write the warning")
                problems.append(f"model error: {str(exc)[:120]}")
                break
            issues = validate(candidate, facts, allowed)
            if not issues:
                draft, source = candidate, "llm"
                break
            problems.extend(issues)

    if draft is not None:
        headline = draft.headline.strip()
        texts: List[ConnectionText] = sorted(draft.connections, key=lambda c: c.fromLeg)
    else:
        rendered = render(facts)
        headline = rendered["headline"]
        texts = [ConnectionText(**c) for c in rendered["connections"]]

    return ChatResponse(
        status="ok",
        journey=JourneyOut(
            travelDate=journey["travelDate"],
            legs=[LegOut(**leg) for leg in journey["legs"]],
        ),
        warning=WarningOut(headline=headline, connections=texts, footer=footer(facts)),
        source=source,
        validation={"passed": source == "llm", "attempts": attempts, "problems": problems[:10]},
    )