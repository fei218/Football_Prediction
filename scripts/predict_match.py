"""CLI to predict an upcoming EPL match from pre-match decimal odds."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import load_config, resolve_path
from src.inference.predictor import MatchPredictor


def main() -> None:
    parser = argparse.ArgumentParser(description="Predict EPL match H/D/A probabilities from odds.")
    parser.add_argument("--home", required=True, help="Home team name (e.g., Arsenal).")
    parser.add_argument("--away", required=True, help="Away team name (e.g., Liverpool).")
    parser.add_argument("--odds-h", type=float, required=True, help="Decimal odds for Home Win.")
    parser.add_argument("--odds-d", type=float, required=True, help="Decimal odds for Draw.")
    parser.add_argument("--odds-a", type=float, required=True, help="Decimal odds for Away Win.")
    parser.add_argument("--over25", type=float, default=None, help="Optional Over 2.5 goals odds.")
    parser.add_argument("--under25", type=float, default=None, help="Optional Under 2.5 goals odds.")
    parser.add_argument("--config", default="configs/v1_market.yaml", help="Path to YAML config.")
    parser.add_argument("--model", default=None, help="Model bundle name to load.")
    args = parser.parse_args()

    cfg = load_config(args.config)
    model_name = args.model or cfg["artifacts"]["default_production_model"]
    bundle_path = resolve_path(cfg["artifacts"]["dir"]) / f"{model_name}_bundle.joblib"
    if not bundle_path.exists():
        raise FileNotFoundError(
            f"Model bundle not found at {bundle_path}. Run `python scripts/train_model.py --model {model_name}` first."
        )

    predictor = MatchPredictor.load(bundle_path)
    result = predictor.predict_from_odds(
        home_team=args.home,
        away_team=args.away,
        home_odds=args.odds_h,
        draw_odds=args.odds_d,
        away_odds=args.odds_a,
        over25_odds=args.over25,
        under25_odds=args.under25,
    )

    p = result["probabilities"]
    fair = result["fair_odds"]
    label_map = {"H": f"Home Win ({args.home})", "D": "Draw", "A": f"Away Win ({args.away})"}

    print(f"Match       : {args.home} vs {args.away}")
    print(f"Model       : {result['model_name']}")
    print(f"Input Odds  : H={args.odds_h:.2f} | D={args.odds_d:.2f} | A={args.odds_a:.2f} (Vig: {result['overround']*100:.2f}%)")
    print("-" * 58)
    print(f"Home Win (H): {p['H']*100:5.2f}%  (Fair Odds: {fair['H']:.2f})")
    print(f"Draw     (D): {p['D']*100:5.2f}%  (Fair Odds: {fair['D']:.2f})")
    print(f"Away Win (A): {p['A']*100:5.2f}%  (Fair Odds: {fair['A']:.2f})")
    print("-" * 58)
    print(f"Top Pick    : {label_map[result['predicted_outcome']]} ({result['confidence']*100:.2f}%)")


if __name__ == "__main__":
    main()
