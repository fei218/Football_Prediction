"""Production inference wrapper for trained EPL match prediction bundles."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from src.evaluation.metrics import CLASSES
from src.features import build_feature_pipeline
from src.models.base import BaseMatchModel


class MatchPredictor:
    """Loads a saved model bundle and predicts H/D/A probabilities for upcoming matches."""

    def __init__(self, model: BaseMatchModel, feature_cfg: dict[str, Any], model_name: str) -> None:
        self.model = model
        self.feature_cfg = feature_cfg
        self.model_name = model_name
        self.pipeline = build_feature_pipeline(feature_cfg)

    def save(self, path: str | Path) -> Path:
        out_path = Path(path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(
            {
                "model": self.model,
                "feature_cfg": self.feature_cfg,
                "model_name": self.model_name,
            },
            out_path,
        )
        return out_path

    @classmethod
    def load(cls, path: str | Path) -> "MatchPredictor":
        payload = joblib.load(Path(path))
        return cls(
            model=payload["model"],
            feature_cfg=payload["feature_cfg"],
            model_name=payload["model_name"],
        )

    def predict_from_odds(
        self,
        home_team: str,
        away_team: str,
        home_odds: float,
        draw_odds: float,
        away_odds: float,
        avg_home_odds: float | None = None,
        avg_draw_odds: float | None = None,
        avg_away_odds: float | None = None,
        over25_odds: float | None = None,
        under25_odds: float | None = None,
    ) -> dict[str, Any]:
        """Predict a single upcoming match from decimal odds."""
        row = pd.DataFrame(
            [
                {
                    "home_team": home_team,
                    "away_team": away_team,
                    "ps_h": home_odds,
                    "ps_d": draw_odds,
                    "ps_a": away_odds,
                    "avg_h": avg_home_odds if avg_home_odds is not None else home_odds,
                    "avg_d": avg_draw_odds if avg_draw_odds is not None else draw_odds,
                    "avg_a": avg_away_odds if avg_away_odds is not None else away_odds,
                    "max_h": np.nan,
                    "max_d": np.nan,
                    "max_a": np.nan,
                    "avg_over25": over25_odds if over25_odds is not None else np.nan,
                    "avg_under25": under25_odds if under25_odds is not None else np.nan,
                }
            ]
        )
        feats = self.pipeline.transform(row)
        probs = self.model.predict_proba(feats)[0]
        pred_idx = int(np.argmax(probs))

        raw_inv = np.array([1.0 / home_odds, 1.0 / draw_odds, 1.0 / away_odds])
        overround = float(raw_inv.sum() - 1.0)

        return {
            "home_team": home_team,
            "away_team": away_team,
            "model_name": self.model_name,
            "overround": overround,
            "probabilities": {
                "H": float(probs[0]),
                "D": float(probs[1]),
                "A": float(probs[2]),
            },
            "fair_odds": {
                "H": float(1.0 / probs[0]),
                "D": float(1.0 / probs[1]),
                "A": float(1.0 / probs[2]),
            },
            "predicted_outcome": CLASSES[pred_idx],
            "confidence": float(probs[pred_idx]),
        }
