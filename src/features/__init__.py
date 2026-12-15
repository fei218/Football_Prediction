"""Feature engineering modules."""

from src.features.base import BaseFeatureBuilder, FeaturePipeline
from src.features.context_fatigue import ContextFatigueFeatureBuilder
from src.features.dixon_coles_features import DixonColesFeatureBuilder
from src.features.elo import EloFeatureBuilder
from src.features.form import TeamFormFeatureBuilder
from src.features.line_movement import LineMovementFeatureBuilder
from src.features.market import MarketFeatureBuilder

BUILDER_REGISTRY: dict[str, type[BaseFeatureBuilder]] = {
    "market": MarketFeatureBuilder,
    "elo": EloFeatureBuilder,
    "form": TeamFormFeatureBuilder,
    "context_fatigue": ContextFatigueFeatureBuilder,
    "line_movement": LineMovementFeatureBuilder,
    "dixon_coles": DixonColesFeatureBuilder,
}


def build_feature_pipeline(feature_cfg: dict) -> FeaturePipeline:
    builders: list[BaseFeatureBuilder] = []
    for name in feature_cfg.get("builders", ["market"]):
        if name not in BUILDER_REGISTRY:
            raise ValueError(
                f"Unknown feature builder: '{name}'. Available: {list(BUILDER_REGISTRY)}"
            )
        builder_cls = BUILDER_REGISTRY[name]
        builders.append(builder_cls(config=feature_cfg.get(name, {})))
    return FeaturePipeline(builders)
