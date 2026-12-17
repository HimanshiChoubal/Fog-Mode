from datetime import date
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator


class PredictItem(BaseModel):
    trainNumber: str = Field(pattern=r"^\d{5}$")
    stationCode: str = Field(min_length=2, max_length=6)
    targetDate: date

    @field_validator("stationCode")
    @classmethod
    def upper_station(cls, v: str) -> str:
        return v.strip().upper()


class PredictRequest(BaseModel):
    items: List[PredictItem] = Field(min_length=1, max_length=20)


class DelayPrediction(BaseModel):
    trainNumber: str
    stationCode: str
    targetDate: date
    status: Literal["ok", "no_data"]
    p10: Optional[int] = None
    p50: Optional[int] = None
    p90: Optional[int] = None
    confidence: Literal["none", "low", "medium", "high"]
    method: str
    dataSource: str
    historyDays: int
    notes: List[str]


class PredictResponse(BaseModel):
    modelVersion: str
    predictions: List[DelayPrediction]