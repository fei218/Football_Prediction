"""Build V5 dataset by merging FPL player-aggregated xG/ICT/BPS onto base EPL matches."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import resolve_path
from src.data.fpl_data import merge_fpl_onto_matches


def main() -> None:
    parser = argparse.ArgumentParser(description="Download and merge FPL player-level stats.")
    parser.add_argument("--base", default="data/processed/epl_matches_v2.csv")
    parser.add_argument("--raw-dir", default="data/raw/fpl")
    parser.add_argument("--out", default="data/processed/epl_matches_v5_fpl.csv")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    merged = merge_fpl_onto_matches(
        base_matches_path=resolve_path(args.base),
        fpl_raw_dir=resolve_path(args.raw_dir),
        out_path=resolve_path(args.out),
        force_download=args.force,
    )

    print(f"Saved V5 FPL-enriched dataset to: {resolve_path(args.out)} (rows={len(merged)})")
    print("\nCoverage per season (ICT / Real xG):")
    cov = merged.groupby("season").agg(
        matches=("match_id", "count"),
        has_ict=("home_fpl_ict", lambda s: int(s.notna().sum())),
        has_real_xg=("home_fpl_xg", lambda s: int(s.notna().sum())),
    )
    print(cov.to_string())


if __name__ == "__main__":
    main()
