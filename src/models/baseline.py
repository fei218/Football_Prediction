"""Zero-training market de-vigged probability baseline."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.models.base import BaseMatchModel

PROB_SOURCES = {
    "pinnacle_power": ["ref_pinnacle_power_h", "ref_pinnacle_power_d", "ref_pinnacle_power_a"],
    "pinnacle_mult": ["ref_pinnacle_mult_h", "ref_pinnacle_mult_d", "ref_pinnacle_mult_a"],
    "avg_power": ["ref_avg_power_h", "ref_avg_power_d", "ref_avg_power_a"],
    "closing_power": ["ref_closing_power_h", "ref_closing_power_d", "ref_closing_power_a"],
    "dc_combo": ["ref_dc_combo_h", "ref_dc_combo_d", "ref_dc_combo_a"],
}


class MarketBaselineModel(BaseMatchModel):
    """Directly outputs de-vigged market implied probabilities as benchmark."""

    def __init__(self, prob_source: str = "pinnacle_power", **kwargs) -> None:
        super().__init__(prob_source=prob_source, **kwargs)
        if prob_source not in PROB_SOURCES:
            raise ValueError(
                f"Unknown prob_source '{prob_source}'. Choose from {list(PROB_SOURCES)}"
            )
        self.prob_source = prob_source
        self.prob_cols = PROB_SOURCES[prob_source]

    def fit(
        self,
        X: pd.DataFrame,
        y: np.ndarray,
        feature_columns: list[str] | None = None,
    ) -> "MarketBaselineModel":
        self.feature_columns = list(self.prob_cols)
        return self

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        probs = X[self.prob_cols].to_numpy(dtype=np.float64)
        probs = np.clip(probs, 1e-6, 1.0 - 1e-6)
        return probs / probs.sum(axis=1, keepdims=True)
