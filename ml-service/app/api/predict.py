import hmac
import logging
from typing import List, Optional, Tuple

from fastapi import APIRouter, Depends, Header, HTTPException

from app.config import settings
from app.fallback.persistence import BaselinePrediction, DailyDelay, predict_from_series
from app.models.registry import LoadedModel, load_latest
from app.schemas.prediction import DelayPrediction, PredictItem, PredictRequest, PredictResponse
from app.serving import build_model_row, load_series

log = logging.getLogger("fogmode.predict")

MODEL_MIN_HISTORY_DAYS = 14
MODEL_MAX_STALE_DAYS = 3

router = APIRouter()


def require_token(x_internal_token: str = Header(default="")) -> None:
    expected = settings.internal_token.encode("utf-8")
    given = x_internal_token.encode("utf-8")
    if not hmac.compare_digest(given, expected):
        raise HTTPException(status_code=401, detail="Invalid service token")


def _active_model() -> Optional[LoadedModel]:
    try:
        return load_latest()
    except Exception:
        log.exception("Could not load the registered model")
        return None


def _no_data(item: PredictItem) -> DelayPrediction:
    return DelayPrediction(
        trainNumber=item.trainNumber,
        stationCode=item.stationCode,
        targetDate=item.targetDate,
        status="no_data",
        confidence="none",
        method="none",
        dataSource="none",
        historyDays=0,
        notes=["No delay history for this train and station. No estimate is given."],
    )


def _from_baseline(item: PredictItem, base: BaselinePrediction, extra_note: Optional[str]) -> DelayPrediction:
    notes = list(base.notes)
    if extra_note:
        notes.append(extra_note)
    return DelayPrediction(
        trainNumber=item.trainNumber,
        stationCode=item.stationCode,
        targetDate=item.targetDate,
        status="ok",
        p10=base.p10,
        p50=base.p50,
        p90=base.p90,
        confidence=base.confidence,
        method="persistence",
        dataSource=base.data_source,
        historyDays=base.history_days,
        notes=notes,
    )


def _from_model(item: PredictItem, row: dict, result: Tuple[int, int, int], base: BaselinePrediction, model: LoadedModel) -> DelayPrediction:
    p10, p50, p90 = result
    stale = row["days_since_last_obs"]
    notes: List[str] = []
    if base.data_source in ("mock", "mixed"):
        notes.append("Includes mock/test data. Do not treat this as a real prediction.")
    if stale > 2:
        notes.append(f"The latest observation is {stale} days before the target date.")
    if len(model.train_dates) == 2 and model.train_dates[0] <= item.targetDate.isoformat() <= model.train_dates[1]:
        notes.append(
            "This date is inside the period the model was trained on, so a replay flatters the model. "
            "Use dates after the training period for a fair test."
        )
    real = base.data_source in ("live", "historical")
    return DelayPrediction(
        trainNumber=item.trainNumber,
        stationCode=item.stationCode,
        targetDate=item.targetDate,
        status="ok",
        p10=p10,
        p50=p50,
        p90=p90,
        confidence="medium" if (real and stale <= 2) else "low",
        method="lgbm-quantile",
        dataSource=base.data_source,
        historyDays=row["history_days"],
        notes=notes,
    )


def _predict_item(
    item: PredictItem, series: List[DailyDelay], model: Optional[LoadedModel]
) -> Tuple[DelayPrediction, bool]:
    base = predict_from_series(series, item.targetDate)
    if base is None:
        return _no_data(item), False
    if model is None:
        return _from_baseline(item, base, None), False

    reason = None
    try:
        row = build_model_row(item.trainNumber, item.stationCode, item.targetDate, series)
        if row is None:
            reason = "No recent observation for the model, so the baseline was used."
        elif row["history_days"] < MODEL_MIN_HISTORY_DAYS:
            reason = f"Only {row['history_days']} day(s) of history, so the baseline was used."
        elif row["days_since_last_obs"] > MODEL_MAX_STALE_DAYS:
            reason = "The latest observation is too old for the model, so the baseline was used."
        else:
            result = model.predict(row)
            if result is None:
                reason = "This train or station was not seen in training, so the baseline was used."
            else:
                return _from_model(item, row, result, base, model), True
    except Exception:
        log.exception("Model path failed for %s at %s", item.trainNumber, item.stationCode)
        reason = "The model could not run, so the baseline was used."

    return _from_baseline(item, base, reason), False


@router.post("/predict", response_model=PredictResponse, dependencies=[Depends(require_token)])
def predict(req: PredictRequest) -> PredictResponse:
    model = _active_model()
    results: List[DelayPrediction] = []
    used_model = False

    for item in req.items:
        try:
            series = load_series(item.trainNumber, item.stationCode, item.targetDate)
        except Exception as exc:
            raise HTTPException(status_code=503, detail="Delay history store is unavailable") from exc
        pred, used = _predict_item(item, series, model)
        results.append(pred)
        used_model = used_model or used

    version = model.version if (used_model and model is not None) else settings.model_version
    return PredictResponse(modelVersion=version, predictions=results)