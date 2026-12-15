"""Base interface for all match prediction models."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

import joblib
import numpy as np
import pandas as pd


class BaseMatchModel(ABC):
    """Unified interface for baseline and ML models predicting (P(H), P(D), P(A))."""

    def __init__(self, **kwargs) -> None:
        self.params = kwargs
        self.feature_columns: list[str] = []

    @abstractmethod
    def fit(
        self,
        X: pd.DataFrame,
        y: np.ndarray,
        feature_columns: list[str] | None = None,
    ) -> "BaseMatchModel":
        """Fit model on training features and integer targets (0=H, 1=D, 2=A)."""

    @abstractmethod
    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        """Predict probability matrix of shape (N, 3) in [H, D, A] order."""

    def save(self, path: str | Path) -> Path:
        out_path = Path(path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self, out_path)
        return out_path

    @classmethod
    def load(cls, path: str | Path) -> "BaseMatchModel":
        return joblib.load(Path(path))
