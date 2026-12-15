"""Download and normalize historical EPL market data."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import load_config, resolve_path
from src.data.football_data import build_dataset


def main() -> None:
    parser = argparse.ArgumentParser(description="Download and clean EPL market data.")
    parser.add_argument("--config", default="configs/v1_market.yaml", help="Path to YAML config.")
    parser.add_argument("--force", action="store_true", help="Re-download existing raw CSVs.")
    args = parser.parse_args()

    cfg = load_config(args.config)
    data_cfg = cfg["data"]
    df = build_dataset(
        seasons=data_cfg["seasons"],
        raw_dir=resolve_path(data_cfg["raw_dir"]),
        processed_path=resolve_path(data_cfg["processed_path"]),
        league=data_cfg.get("league", "E0"),
        force_download=args.force,
    )

    print(f"Saved processed dataset to: {resolve_path(data_cfg['processed_path'])}")
    print(f"Total matches: {len(df)}")
    print("Matches per season:")
    print(df.groupby("season").size().to_string())


if __name__ == "__main__":
    main()
