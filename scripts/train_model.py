"""Train and serialize the V1 production model on all available historical seasons."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import load_config, resolve_path
from src.evaluation.metrics import encode_targets
from src.features import build_feature_pipeline
from src.inference.predictor import MatchPredictor
from src.models import create_model


def main() -> None:
    parser = argparse.ArgumentParser(description="Train and save V1 match prediction model.")
    parser.add_argument("--config", default="configs/v1_market.yaml", help="Path to YAML config.")
    parser.add_argument(
        "--model",
        default=None,
        help="Model key from config (defaults to artifacts.default_production_model).",
    )
    args = parser.parse_args()

    cfg = load_config(args.config)
    model_name = args.model or cfg["artifacts"]["default_production_model"]
    if model_name not in cfg["models"]:
        raise ValueError(f"Model '{model_name}' not in config: {list(cfg['models'])}")

    data_path = resolve_path(cfg["data"]["processed_path"])
    df = pd.read_csv(data_path, dtype={"season": str})
    y = encode_targets(df["result"].to_numpy())

    pipeline = build_feature_pipeline(cfg["features"])
    features_df = pipeline.transform(df)

    model = create_model(cfg["models"][model_name])
    model.fit(features_df, y, feature_columns=pipeline.feature_columns)

    bundle_path = resolve_path(cfg["artifacts"]["dir"]) / f"{model_name}_bundle.joblib"
    predictor = MatchPredictor(model=model, feature_cfg=cfg["features"], model_name=model_name)
    predictor.save(bundle_path)

    print(f"Trained '{model_name}' on {len(df)} matches ({df['season'].min()} -> {df['season'].max()}).")
    print(f"Saved model bundle to: {bundle_path}")


if __name__ == "__main__":
    main()
