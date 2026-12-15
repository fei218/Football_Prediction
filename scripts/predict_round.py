"""Predict a full upcoming EPL matchweek using V3 models (Market + Dixon-Coles + Elo/Form)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import poisson

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import load_config, resolve_path
from src.evaluation.metrics import CLASSES
from src.features import build_feature_pipeline
from src.inference.predictor import MatchPredictor
from src.models.dixon_coles import DixonColesModel


def top_scorelines(dc: DixonColesModel, home: str, away: str, k: int = 2) -> tuple[str, float, float]:
    att_h = dc.attack_[dc.team_to_idx_[home]] if home in dc.team_to_idx_ else -0.12
    dfn_h = dc.defense_[dc.team_to_idx_[home]] if home in dc.team_to_idx_ else -0.12
    att_a = dc.attack_[dc.team_to_idx_[away]] if away in dc.team_to_idx_ else -0.12
    dfn_a = dc.defense_[dc.team_to_idx_[away]] if away in dc.team_to_idx_ else -0.12

    lam = float(np.exp(np.clip(dc.intercept_ + dc.home_adv_ + att_h - dfn_a, -3.0, 3.0)))
    mu = float(np.exp(np.clip(dc.intercept_ + att_a - dfn_h, -3.0, 3.0)))
    g = np.arange(8)
    mat = np.outer(poisson.pmf(g, lam), poisson.pmf(g, mu))
    mat[0, 0] *= max(1.0 - lam * mu * dc.rho_, 1e-6)
    mat[0, 1] *= max(1.0 + lam * dc.rho_, 1e-6)
    mat[1, 0] *= max(1.0 + mu * dc.rho_, 1e-6)
    mat[1, 1] *= max(1.0 - dc.rho_, 1e-6)
    mat /= mat.sum()

    flat_idx = np.argsort(mat.ravel())[::-1][:k]
    scores = [f"{idx // 8}-{idx % 8} ({mat.ravel()[idx]*100:.1f}%)" for idx in flat_idx]
    return ", ".join(scores), lam, mu


def main() -> None:
    parser = argparse.ArgumentParser(description="Predict an upcoming EPL round using V3 models.")
    parser.add_argument("--fixtures", default="data/gw16_2026_fixtures.csv")
    parser.add_argument("--config", default="configs/v3_dixon_coles.yaml")
    parser.add_argument("--out", default="artifacts/v3_dixon_coles/gw16_2026_predictions.csv")
    args = parser.parse_args()

    cfg = load_config(args.config)
    hist_df = pd.read_csv(resolve_path(cfg["data"]["processed_path"]), dtype={"season": str})
    fix_df = pd.read_csv(resolve_path(args.fixtures), dtype={"season": str})
    fix_df["result"] = np.nan

    # Concatenate history + upcoming fixtures so Elo, Form, and Dixon-Coles compute up-to-date states
    combined = pd.concat([hist_df, fix_df], ignore_index=True)
    pipeline = build_feature_pipeline(cfg["features"])
    all_feats = pipeline.transform(combined)
    upcoming_feats = all_feats.iloc[len(hist_df) :].reset_index(drop=True)

    # Load trained V3 bundles
    art_dir = resolve_path(cfg["artifacts"]["dir"])
    blend_pred = MatchPredictor.load(art_dir / "v3_super_blend_open_bundle.joblib")
    fund_pred = MatchPredictor.load(art_dir / "v3_fundamental_only_bundle.joblib")

    p_mkt = upcoming_feats[["ref_pinnacle_power_h", "ref_pinnacle_power_d", "ref_pinnacle_power_a"]].to_numpy()
    p_blend = blend_pred.model.predict_proba(upcoming_feats)
    p_fund = fund_pred.model.predict_proba(upcoming_feats)

    # Fit latest Goal Dixon-Coles on all historical matches for exact scoreline forecast
    dates = pd.to_datetime(hist_df["date"])
    ref_day = pd.to_datetime(fix_df["date"]).min()
    days_ago = (ref_day - dates).dt.days.to_numpy(dtype=np.float64)
    recent = days_ago <= 1460.0
    dc_latest = DixonColesModel(xi=0.0018, l2_reg=0.015).fit(
        hist_df.loc[recent, "home_team"].to_numpy(),
        hist_df.loc[recent, "away_team"].to_numpy(),
        hist_df.loc[recent, "home_goals"].to_numpy(),
        hist_df.loc[recent, "away_goals"].to_numpy(),
        days_ago[recent],
        use_rho=True,
    )

    rows = []
    for i, row in fix_df.iterrows():
        top_sc, lam, mu = top_scorelines(dc_latest, row["home_team"], row["away_team"], k=2)
        pick_idx = int(np.argmax(p_blend[i]))
        # Largest probability divergence between pure football V3 and market
        diff_vec = p_fund[i] - p_mkt[i]
        max_diff_idx = int(np.argmax(np.abs(diff_vec)))
        rows.append(
            {
                "date": row["date"],
                "home_team": row["home_team"],
                "away_team": row["away_team"],
                "mkt_H": p_mkt[i, 0],
                "mkt_D": p_mkt[i, 1],
                "mkt_A": p_mkt[i, 2],
                "v3_blend_H": p_blend[i, 0],
                "v3_blend_D": p_blend[i, 1],
                "v3_blend_A": p_blend[i, 2],
                "v3_fund_H": p_fund[i, 0],
                "v3_fund_D": p_fund[i, 1],
                "v3_fund_A": p_fund[i, 2],
                "top_pick": CLASSES[pick_idx],
                "confidence": p_blend[i, pick_idx],
                "exp_goals": f"{lam:.2f} - {mu:.2f}",
                "top_scores": top_sc,
                "max_fund_vs_mkt": f"{CLASSES[max_diff_idx]} {diff_vec[max_diff_idx]*100:+.1f}%",
                "abs_div": float(np.abs(diff_vec[max_diff_idx])),
            }
        )

    out_df = pd.DataFrame(rows)
    out_path = resolve_path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_df.to_csv(out_path, index=False)

    print(f"Saved GW16 predictions to: {out_path}\n")
    disp = out_df.copy()
    disp["Match"] = disp["home_team"] + " vs " + disp["away_team"]
    disp["V3 Hybrid (H/D/A)"] = (
        (disp["v3_blend_H"] * 100).round(1).astype(str)
        + "% / "
        + (disp["v3_blend_D"] * 100).round(1).astype(str)
        + "% / "
        + (disp["v3_blend_A"] * 100).round(1).astype(str)
        + "%"
    )
    disp["V3 Pure Football (H/D/A)"] = (
        (disp["v3_fund_H"] * 100).round(1).astype(str)
        + "% / "
        + (disp["v3_fund_D"] * 100).round(1).astype(str)
        + "% / "
        + (disp["v3_fund_A"] * 100).round(1).astype(str)
        + "%"
    )
    print(
        disp[
            ["date", "Match", "V3 Hybrid (H/D/A)", "V3 Pure Football (H/D/A)", "top_pick", "exp_goals", "top_scores", "max_fund_vs_mkt"]
        ].to_string(index=False)
    )


if __name__ == "__main__":
    main()
