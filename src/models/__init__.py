"""Model registry and factory."""

from __future__ import annotations

from typing import Any

from src.models.base import BaseMatchModel
from src.models.baseline import MarketBaselineModel
from src.models.residual import (
    MarketFundamentalBlendModel,
    MarketResidualLogitModel,
    MultiSourceBlendModel,
)
from src.models.tabular import HistGBDTMatchModel, LogisticRegressionMatchModel

MODEL_REGISTRY: dict[str, type[BaseMatchModel]] = {
    "market_baseline": MarketBaselineModel,
    "logistic_regression": LogisticRegressionMatchModel,
    "hist_gbdt": HistGBDTMatchModel,
    "market_residual_logit": MarketResidualLogitModel,
    "market_fundamental_blend": MarketFundamentalBlendModel,
    "multi_source_blend": MultiSourceBlendModel,
}


def create_model(model_cfg: dict[str, Any]) -> BaseMatchModel:
    cfg = dict(model_cfg)
    model_type = cfg.pop("type")
    if model_type not in MODEL_REGISTRY:
        raise ValueError(f"Unknown model type '{model_type}'. Available: {list(MODEL_REGISTRY)}")
    return MODEL_REGISTRY[model_type](**cfg)
