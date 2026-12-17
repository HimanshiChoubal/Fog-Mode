import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import lightgbm as lgb
import numpy as np
import pandas as pd

from app.config import settings
from app.features.definitions import anchor_delay
from app.models.calibration import apply_values


@dataclass
class LoadedModel:
    version: str
    features: List[str]
    categorical: List[str]
    categories: Dict[str, List[str]]
    boosters: Dict[str, lgb.Booster]
    metrics: dict
    target_mode: str = "level"
    offsets: Dict[str, float] = field(default_factory=dict)
    train_dates: List[str] = field(default_factory=list)

    def predict(self, row: dict) -> Optional[Tuple[int, int, int]]:
        """Returns (p10, p50, p90) in minutes, or None when the model cannot answer safely.
        None means: fall back to the baseline."""
        for c in self.categorical:
            if str(row.get(c)) not in self.categories[c]:
                return None

        frame = {}
        for f in self.features:
            v = row.get(f)
            if f in self.categorical:
                frame[f] = pd.Categorical([str(v)], categories=self.categories[f])
            else:
                frame[f] = [np.nan if v is None else float(v)]
        x = pd.DataFrame(frame)

        values = sorted(float(self.boosters[k].predict(x)[0]) for k in ("p10", "p50", "p90"))
        if self.target_mode == "residual":
            anchor = anchor_delay(row)
            if anchor is None:
                return None
            values = [anchor + v for v in values]

        p10, p50, p90 = apply_values(values, self.offsets)
        return int(round(p10)), int(round(p50)), int(round(p90))


_cache: Optional[LoadedModel] = None


def load_latest(force: bool = False) -> Optional[LoadedModel]:
    global _cache
    if _cache is not None and not force:
        return _cache

    store = Path(settings.model_store)
    pointer = store / "latest.txt"
    if not pointer.exists():
        return None

    version = pointer.read_text(encoding="utf-8").strip()
    folder = store / version
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    boosters = {k: lgb.Booster(model_file=str(folder / f"{k}.txt")) for k in ("p10", "p50", "p90")}

    _cache = LoadedModel(
        version=version,
        features=meta["features"],
        categorical=meta["categorical"],
        categories=meta["categories"],
        boosters=boosters,
        metrics=meta["metrics"],
        target_mode=meta.get("targetMode", "level"),
        offsets=meta.get("calibration", {}).get("offsets", {}),
        train_dates=meta.get("data", {}).get("trainDates", []),
    )
    return _cache