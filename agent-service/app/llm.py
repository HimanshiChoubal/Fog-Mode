import json
from datetime import date
from typing import Type, TypeVar

from pydantic import BaseModel

from app.config import settings
from app.schemas import ParsedJourney, WarningDraft

T = TypeVar("T", bound=BaseModel)

PARSE_SYSTEM = (
    "You read a passenger's message about a train journey in India and fill in a form. "
    "Copy train numbers and station names exactly as the passenger wrote them. "
    "Never invent a train number, a station or a date. Use null for anything the passenger did not say. "
    "Use one entry in legs per train ride, in the order travelled. "
    "travelDate is the day the passenger boards the FIRST train, written YYYY-MM-DD. "
    "Convert words like 'tomorrow' or '26 Dec' using today's date given in the message, "
    "and use the next upcoming occurrence when no year is given."
)

WARN_SYSTEM = (
    "You write a short, calm travel warning for a train passenger. You are given facts as JSON. "
    "Use only the facts. Never calculate, estimate or invent anything. "
    "Copy every number exactly as written in the facts. Write dates like '27 Dec' and times as HH:MM. "
    "Use minutes only, never hours. "
    "For each connection, write its missPercentText exactly (for example '12%' or 'under 1%') together with "
    "its levelWords. "
    "If a connection has level red or amber and has alternatives, name the first alternative by its train number "
    "and departure time. "
    "If a connection's status is unknown, say that no estimate is available and give no percentage. "
    "Do not use any digit that is not in the facts. Do not promise outcomes. "
    "Write one or two plain sentences per connection and one short headline. "
    "Return one entry in connections for every connection, using its fromLeg."
    "Never say a train is on time or has no delay unless its typical delay is 0. "
)


def _agent(system_prompt: str):
    from strands import Agent
    from strands.models.ollama import OllamaModel

    model = OllamaModel(
        host=settings.ollama_host,
        model_id=settings.ollama_model,
        temperature=settings.llm_temperature,
    )
    return Agent(model=model, system_prompt=system_prompt, callback_handler=None)


def _structured(agent, model_cls: Type[T], prompt: str) -> T:
    try:
        result = agent(prompt, structured_output_model=model_cls)
        out = getattr(result, "structured_output", None)
        if out is not None:
            return out
    except TypeError:
        pass  # older SDK versions: use structured_output() below
    return agent.structured_output(model_cls, prompt)


def parse_journey(message: str, today: date) -> ParsedJourney:
    prompt = f"Today is {today.strftime('%A %Y-%m-%d')} (India time).\nPassenger message: {message}"
    return _structured(_agent(PARSE_SYSTEM), ParsedJourney, prompt)


def write_warning(facts: dict) -> WarningDraft:
    prompt = f"Facts:\n{json.dumps(facts, ensure_ascii=False)}\n\nWrite the warning now."
    return _structured(_agent(WARN_SYSTEM), WarningDraft, prompt)