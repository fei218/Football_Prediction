"""Market vs V3 Fundamental Disagreement, Closing Line Value (CLV), and Simulated ROI analysis."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import load_config, resolve_path
from src.evaluation.metrics import CLASSES, encode_targets
from src.features import build_feature_pipeline
from src.models import create_model


def collect_oof_probs(
    df: pd.DataFrame,
    feats: pd.DataFrame,
    feature_cols: list[str],
    model_cfg: dict,
    min_train_seasons: int,
) -> tuple[np.ndarray, np.ndarray]:
    seasons = sorted(df["season"].astype(str).unique().tolist())
    y_all = encode_targets(df["result"].to_numpy())
    test_indices: list[np.ndarray] = []
    probs_list: list[np.ndarray] = []

    for split_idx in range(min_train_seasons, len(seasons)):
        tr_seasons = set(seasons[:split_idx])
        te_season = seasons[split_idx]
        tr_mask = df["season"].astype(str).isin(tr_seasons).to_numpy()
        te_mask = (df["season"].astype(str) == te_season).to_numpy()

        model = create_model(model_cfg)
        model.fit(feats.loc[tr_mask].reset_index(drop=True), y_all[tr_mask], feature_columns=feature_cols)
        probs = model.predict_proba(feats.loc[te_mask].reset_index(drop=True))
        test_indices.append(np.where(te_mask)[0])
        probs_list.append(probs)

    return np.concatenate(test_indices), np.concatenate(probs_list, axis=0)


def evaluate_value_strategy(
    df_test: pd.DataFrame,
    p_model: np.ndarray,
    p_open: np.ndarray,
    p_close: np.ndarray,
    label: str,
) -> pd.DataFrame:
    """Evaluate flat-stake EV bets across thresholds using both Pinnacle Open & Market Max odds."""
    y_true = encode_targets(df_test["result"].to_numpy())
    ps_odds = df_test[["ps_h", "ps_d", "ps_a"]].to_numpy(dtype=np.float64)
    avg_odds = df_test[["avg_h", "avg_d", "avg_a"]].to_numpy(dtype=np.float64)
    max_odds = df_test[["max_h", "max_d", "max_a"]].to_numpy(dtype=np.float64)

    open_odds = np.where(np.isfinite(ps_odds), ps_odds, avg_odds)
    best_odds = np.where(np.isfinite(max_odds), max_odds, open_odds)

    rows = []
    for ev_thresh in [0.00, 0.02, 0.05, 0.08, 0.12]:
        # Pick at most 1 highest-EV outcome per match
        ev_mat = p_model * open_odds - 1.0
        best_c = np.argmax(ev_mat, axis=1)
        best_ev = ev_mat[np.arange(len(df_test)), best_c]
        bet_mask = best_ev > ev_thresh

        n_bets = int(bet_mask.sum())
        if n_bets == 0:
            continue

        idx = np.where(bet_mask)[0]
        c = best_c[idx]
        won = (y_true[idx] == c).astype(np.float64)

        odds_o = open_odds[idx, c]
        odds_m = best_odds[idx, c]

        roi_open = float(np.mean(won * odds_o - 1.0))
        roi_max = float(np.mean(won * odds_m - 1.0))
        clv = float(np.mean(p_close[idx, c] - p_open[idx, c]))
        model_edge = float(np.mean(p_model[idx, c] - p_open[idx, c]))
        hit_rate = float(np.mean(won))
        avg_implied = float(np.mean(p_open[idx, c]))

        rows.append(
            {
                "model": label,
                "ev_thresh": f">{ev_thresh*100:.0f}%",
                "n_bets": n_bets,
                "hit_rate": hit_rate,
                "mkt_prob": avg_implied,
                "avg_clv": clv,
                "roi_pin_open": roi_open,
                "roi_mkt_max": roi_max,
                "avg_model_edge": model_edge,
            }
        )
    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze V3 disagreement, CLV, and simulated ROI.")
    parser.add_argument("--config", default="configs/v3_dixon_coles.yaml")
    args = parser.parse_args()

    cfg = load_config(args.config)
    df = pd.read_csv(resolve_path(cfg["data"]["processed_path"]), dtype={"season": str})
    pipeline = build_feature_pipeline(cfg["features"])
    feats = pipeline.transform(df)
    min_train = cfg["evaluation"].get("min_train_seasons", 4)

    test_idx, p_open = collect_oof_probs(df, feats, pipeline.feature_columns, cfg["models"]["baseline_open"], min_train)
    _, p_close = collect_oof_probs(df, feats, pipeline.feature_columns, cfg["models"]["baseline_closing"], min_train)
    _, p_fund = collect_oof_probs(df, feats, pipeline.feature_columns, cfg["models"]["v3_fundamental_only"], min_train)
    _, p_blend = collect_oof_probs(df, feats, pipeline.feature_columns, cfg["models"]["v3_super_blend_open"], min_train)

    df_test = df.iloc[test_idx].reset_index(drop=True)

    rep_fund = evaluate_value_strategy(df_test, p_fund, p_open, p_close, "v3_fundamental_only")
    rep_blend = evaluate_value_strategy(df_test, p_blend, p_open, p_close, "v3_super_blend_open")
    report = pd.concat([rep_fund, rep_blend], ignore_index=True)

    out_dir = resolve_path(cfg["artifacts"]["dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    report.to_csv(out_dir / "v3_value_clv_analysis.csv", index=False)

    print("=== V3 Disagreement, Closing Line Value (CLV) & Simulated Flat-Stake ROI (2019/20 - 2026/27) ===")
    print(report.to_string(index=False, float_format=lambda x: f"{x:+.4f}" if x < 0 else f"{x:.4f}"))

    # Also show top 10 biggest disagreements between v3_fundamental_only and market in 2627
    disagree = np.max(np.abs(p_fund - p_open), axis=1)
    df_2627_mask = (df_test["season"] == "2627").to_numpy()
    sub = df_test.loc[df_2627_mask, ["date", "home_team", "away_team", "home_goals", "away_goals", "result"]].copy()
    sub["mkt_H"] = p_open[df_2627_mask, 0]
    sub["mkt_A"] = p_open[df_2627_mask, 2]
    sub["fund_H"] = p_fund[df_2627_mask, 0]
    sub["fund_A"] = p_fund[df_2627_mask, 2]
    sub["max_diff"] = disagree[df_2627_mask]
    top_dis = sub.sort_values("max_diff", ascending=False).head(8)
    print("\n=== Top 8 Market vs V3 Fundamental Disagreements in 2026/27 ===")
    print(top_dis.to_string(index=False, float_format=lambda x: f"{x:.3f}"))


if __name__ == "__main__":
    main()
