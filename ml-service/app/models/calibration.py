from typing import Dict, Sequence, Tuple

import numpy as np

LOW_LEVEL = 0.10
HIGH_LEVEL = 0.90


def fit_offsets(y: Sequence[float], sorted_raw: np.ndarray) -> Dict[str, float]:
    """Offsets that make the lower and upper quantiles hit their nominal rates
    on a held-out slice. sorted_raw has shape (3, n): p10, p50, p90 before flooring."""
    y = np.asarray(y, dtype=float)
    return {
        "p10": float(np.quantile(y - sorted_raw[0], LOW_LEVEL)),
        "p50": 0.0,
        "p90": float(np.quantile(y - sorted_raw[2], HIGH_LEVEL)),
    }


def apply_array(sorted_raw: np.ndarray, offsets: Dict[str, float]) -> np.ndarray:
    shifted = np.vstack(
        [
            sorted_raw[0] + offsets.get("p10", 0.0),
            sorted_raw[1] + offsets.get("p50", 0.0),
            sorted_raw[2] + offsets.get("p90", 0.0),
        ]
    )
    return np.maximum(np.sort(shifted, axis=0), 0.0)


def apply_values(values: Sequence[float], offsets: Dict[str, float]) -> Tuple[float, float, float]:
    arr = np.array(sorted(float(v) for v in values), dtype=float).reshape(3, 1)
    out = apply_array(arr, offsets)
    return float(out[0, 0]), float(out[1, 0]), float(out[2, 0])