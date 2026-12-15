"""Tabular ML models for 3-way football outcome probability prediction."""

from __future__ import annotations

import os

os.environ.setdefault("LOKY_MAX_CPU_COUNT", str(os.cpu_count() or 1))

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from src.models.base import BaseMatchModel


class LogisticRegressionMatchModel(BaseMatchModel):
    """Regularized multinomial logistic regression over market (and future) features."""

    def __init__(
        self,
        C: float = 0.5,
        max_iter: int = 1000,
        selected_features: list[str] | None = None,
        **kwargs,
    ) -> None:
        super().__init__(C=C, max_iter=max_iter, selected_features=selected_features, **kwargs)
        self.selected_features = selected_features
        self.pipeline = Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                ("clf", LogisticRegression(C=C, max_iter=max_iter, random_state=42)),
            ]
        )

    def fit(
        self,
        X: pd.DataFrame,
        y: np.ndarray,
        feature_columns: list[str] | None = None,
    ) -> "LogisticRegressionMatchModel":
        if self.selected_features is not None:
            self.feature_columns = [c for c in self.selected_features if c in X.columns]
        else:
            self.feature_columns = list(feature_columns) if feature_columns is not None else list(X.columns)
        self.pipeline.fit(X[self.feature_columns], y)
        return self

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        return self.pipeline.predict_proba(X[self.feature_columns])


class HistGBDTMatchModel(BaseMatchModel):
    """Regularized histogram gradient boosting model for non-linear feature interactions."""

    def __init__(
        self,
        max_iter: int = 150,
        max_depth: int = 3,
        learning_rate: float = 0.03,
        min_samples_leaf: int = 40,
        l2_regularization: float = 5.0,
        **kwargs,
    ) -> None:
        super().__init__(
            max_iter=max_iter,
            max_depth=max_depth,
            learning_rate=learning_rate,
            min_samples_leaf=min_samples_leaf,
            l2_regularization=l2_regularization,
            **kwargs,
        )
        self.pipeline = Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                (
                    "clf",
                    HistGradientBoostingClassifier(
                        max_iter=max_iter,
                        max_depth=max_depth,
                        learning_rate=learning_rate,
                        min_samples_leaf=min_samples_leaf,
                        l2_regularization=l2_regularization,
                        random_state=42,
                    ),
                ),
            ]
        )

    def fit(
        self,
        X: pd.DataFrame,
        y: np.ndarray,
        feature_columns: list[str] | None = None,
    ) -> "HistGBDTMatchModel":
        self.feature_columns = list(feature_columns) if feature_columns is not None else list(X.columns)
        self.pipeline.fit(X[self.feature_columns], y)
        return self

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        return self.pipeline.predict_proba(X[self.feature_columns])
