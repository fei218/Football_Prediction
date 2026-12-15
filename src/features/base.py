"""Base interfaces for modular, leak-free feature builders."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

import pandas as pd


class BaseFeatureBuilder(ABC):
    """Abstract base class for a feature group (e.g., market, elo, form, xg)."""

    name: str = "base"

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config = config or {}

    @property
    @abstractmethod
    def feature_columns(self) -> list[str]:
        """Exact list of model input feature columns produced by this builder."""

    @abstractmethod
    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        """Return a DataFrame indexed identically to `df` containing engineered columns."""


class FeaturePipeline:
    """Composes multiple BaseFeatureBuilders in order without mutating the input frame."""

    def __init__(self, builders: list[BaseFeatureBuilder]) -> None:
        self.builders = builders

    @property
    def feature_columns(self) -> list[str]:
        cols: list[str] = []
        for builder in self.builders:
            cols.extend(builder.feature_columns)
        return cols

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        parts = [builder.transform(df) for builder in self.builders]
        if not parts:
            return pd.DataFrame(index=df.index)
        return pd.concat(parts, axis=1)
