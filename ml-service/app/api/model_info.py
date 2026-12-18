import json
from pathlib import Path

from fastapi import APIRouter, Depends

from app.api.predict import require_token
from app.config import settings

router = APIRouter()


def _n(value, digits=2):
    return "n/a" if value is None else (round(value, digits) if isinstance(value, float) else value)


@router.get("/model", dependencies=[Depends(require_token)])
def model_info():
    store = Path(settings.model_store)
    pointer = store / "latest.txt"
    if not pointer.exists():
        return {
            "available": False,
            "rows": [["Active model", "none registered, so the persistence baseline answers"]],
        }

    version = pointer.read_text(encoding="utf-8").strip()
    meta = json.loads((store / version / "meta.json").read_text(encoding="utf-8"))
    metrics = meta.get("metrics", {})
    slices = metrics.get("slices", {})
    overall = slices.get("overall", {})
    fog = slices.get("foggySeasonDecToFeb", {})
    event = metrics.get("event", {})
    cal = meta.get("calibration", {})
    after = cal.get("testCoverageAfter", {})
    data = meta.get("data", {})

    rows = [
        ["Active model", version],
        ["Trained at", str(meta.get("trainedAt", "n/a"))[:19]],
        ["Learns", meta.get("targetMode", "n/a") + " (corrections to the latest delay)" if meta.get("targetMode") == "residual" else str(meta.get("targetMode", "n/a"))],
        ["Training period", " to ".join(data.get("trainDates", [])) or "n/a"],
        ["Test period", " to ".join(data.get("testDates", [])) or "n/a"],
        ["Average error, model vs persistence", f"{_n(overall.get('maeModel'))} vs {_n(overall.get('maeBaseline'))} min"],
        ["95% range of the gain", f"{overall.get('gain95Range', 'n/a')} min"],
        ["Dec to Feb error, model vs persistence", f"{_n(fog.get('maeModel'))} vs {_n(fog.get('maeBaseline'))} min"],
        ["Warning score for 60+ min delays (AUC)", f"model {_n(event.get('aucModelP90'), 3)} vs persistence {_n(event.get('aucPersistence'), 3)}"],
        ["Share of actual delays below p10 (target 0.10)", str(_n(after.get("shareActualBelowP10"), 3))],
        ["Share of actual delays below p90 (target 0.90)", str(_n(after.get("shareActualBelowP90"), 3))],
        ["Share inside the p10 to p90 range (target 0.80)", str(_n(after.get("shareInsideP10toP90"), 3))],
        ["Beat the persistence baseline", "yes" if metrics.get("beatsBaseline") else "no"],
    ]
    return {"available": True, "rows": rows}