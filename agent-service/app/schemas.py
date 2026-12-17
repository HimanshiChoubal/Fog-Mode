from datetime import date
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=600)
    today: Optional[date] = None


class ParsedLeg(BaseModel):
    trainNumber: Optional[str] = Field(
        default=None, description="5 digit train number exactly as the passenger wrote it, or null"
    )
    boardStation: Optional[str] = Field(
        default=None, description="station name or code where the passenger boards, exactly as written, or null"
    )
    alightStation: Optional[str] = Field(
        default=None, description="station name or code where the passenger gets off, exactly as written, or null"
    )


class ParsedJourney(BaseModel):
    travelDate: Optional[str] = Field(
        default=None, description="YYYY-MM-DD, the day the passenger boards the first train, or null"
    )
    legs: List[ParsedLeg] = Field(
        default_factory=list, description="one entry per train ride, in the order travelled"
    )


class ConnectionText(BaseModel):
    fromLeg: int = Field(description="the fromLeg number of the connection this text is about")
    text: str = Field(description="one or two plain sentences about this connection")


class WarningDraft(BaseModel):
    headline: str = Field(description="one short sentence")
    connections: List[ConnectionText]


class LegOut(BaseModel):
    trainNumber: str
    boardStation: str
    alightStation: str


class JourneyOut(BaseModel):
    travelDate: str
    legs: List[LegOut]


class WarningOut(BaseModel):
    headline: str
    connections: List[ConnectionText]
    footer: List[str]


class ChatResponse(BaseModel):
    status: Literal["ok", "needs_info", "invalid", "error"]
    question: Optional[str] = None
    problems: List[str] = Field(default_factory=list)
    journey: Optional[JourneyOut] = None
    warning: Optional[WarningOut] = None
    source: Optional[Literal["llm", "template"]] = None
    validation: Dict[str, Any] = Field(default_factory=dict)