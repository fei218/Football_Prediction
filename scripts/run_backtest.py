"""Run chronological season-by-season walk-forward backtest for V1 models."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import load_config, resolve_path
from src.evaluation.walk_forward import run_walk_forward
from src.features import build_feature_pipeline
from src.models import create_model


def main() -> None:
    parser = argparse.ArgumentParser(description="Run V1 walk-forward backtest.")
    parser.add_argument("--config", default="configs/v1_market.yaml", help="Path to YAML config.")
    args = parser.parse_args()

    cfg = load_config(args.config)
    data_path = resolve_path(cfg["data"]["processed_path"])
    if not data_path.exists():
        raise FileNotFoundError(
            f"Processed dataset not found at {data_path}. Run `python scripts/download_data.py` first."
        )

    df = pd.read_csv(data_path, dtype={"season": str})
    pipeline = build_feature_pipeline(cfg["features"])
    features_df = pipeline.transform(df)

    model_factories = {
        name: (lambda c=m_cfg: create_model(c))
        for name, m_cfg in cfg["models"].items()
    }

    summary_df, per_season_df = run_walk_forward(
        df=df,
        features_df=features_df,
        feature_columns=pipeline.feature_columns,
        model_factories=model_factories,
        min_train_seasons=cfg["evaluation"].get("min_train_seasons", 4),
    )

    out_dir = resolve_path(cfg["artifacts"]["dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    summary_df.to_csv(out_dir / "backtest_summary.csv", index=False)
    per_season_df.to_csv(out_dir / "backtest_per_season.csv", index=False)

    print("=== Walk-Forward Out-of-Sample Summary (lower Log-Loss/RPS/Brier/ECE is better) ===")
    print(summary_df.to_string(index=False, float_format=lambda x: f"{x:.4f}"))

    print("\n=== Per-Season Log-Loss Comparison ===")
    pivot = per_season_df.pivot(index="season", columns="model", values="log_loss")
    print(pivot.to_string(float_format=lambda x: f"{x:.4f}"))
    print(f"\nSaved backtest reports to: {out_dir}")


if __name__ == "__main__":
    main()
