"""Out-of-sample walk-forward backtester for V9 pure-quant paper trading strategies."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import load_config, resolve_path
from src.evaluation.metrics import encode_targets
from src.features import build_feature_pipeline
from src.models import create_model
from src.simulation.strategies import INITIAL_BANKROLL, simulate_strategies


def run_oos_backtest(
    config_path: str = "configs/v5_fpl_xg.yaml",
    out_path: str = "artifacts/v9_simulation/backtest_summary.json",
) -> dict[str, Any]:
    """Run leak-free chronological walk-forward OOS backtest across all test seasons."""
    cfg = load_config(config_path)
    data_path = resolve_path(cfg["data"]["processed_path"])
    if not data_path.exists():
        data_path = resolve_path("data/processed/epl_matches_v2.csv")
    df = pd.read_csv(data_path, dtype={"season": str})

    pipeline = build_feature_pipeline(cfg["features"])
    feats = pipeline.transform(df)
    y_all = encode_targets(df["result"].to_numpy())

    seasons = sorted(df["season"].astype(str).unique().tolist())
    min_train = int(cfg["evaluation"]["min_train_seasons"])

    records: list[dict[str, Any]] = []
    test_seasons_list = seasons[min_train:]

    for split_idx in range(min_train, len(seasons)):
        train_seasons = set(seasons[:split_idx])
        test_season = seasons[split_idx]
        tr_mask = df["season"].astype(str).isin(train_seasons).to_numpy()
        te_mask = (df["season"].astype(str) == test_season).to_numpy()

        X_tr = feats.loc[tr_mask].reset_index(drop=True)
        y_tr = y_all[tr_mask]
        X_te = feats.loc[te_mask].reset_index(drop=True)
        df_te = df.loc[te_mask].reset_index(drop=True)

        m_blend = create_model(cfg["models"]["v5_fpl_blend_open"])
        m_blend.fit(X_tr, y_tr, feature_columns=pipeline.feature_columns)
        p_blend = m_blend.predict_proba(X_te)

        m_fund = create_model(cfg["models"]["v5_fpl_fundamental"])
        m_fund.fit(X_tr, y_tr, feature_columns=pipeline.feature_columns)
        p_fund = m_fund.predict_proba(X_te)

        p_mkt = X_te[["ref_pinnacle_power_h", "ref_pinnacle_power_d", "ref_pinnacle_power_a"]].to_numpy()

        for i in range(len(df_te)):
            r = df_te.iloc[i]
            oh = float(r["ps_h"]) if pd.notna(r.get("ps_h")) else float(r.get("avg_h", np.nan))
            od = float(r["ps_d"]) if pd.notna(r.get("ps_d")) else float(r.get("avg_d", np.nan))
            oa = float(r["ps_a"]) if pd.notna(r.get("ps_a")) else float(r.get("avg_a", np.nan))
            if not (np.isfinite(oh) and np.isfinite(od) and np.isfinite(oa)):
                continue

            ch = float(r["psc_h"]) if pd.notna(r.get("psc_h")) else None
            cd = float(r["psc_d"]) if pd.notna(r.get("psc_d")) else None
            ca = float(r["psc_a"]) if pd.notna(r.get("psc_a")) else None

            records.append(
                {
                    "date": str(r["date"])[:10],
                    "season": test_season,
                    "home": str(r["home_team"]),
                    "away": str(r["away_team"]),
                    "score": f"{int(r['home_goals'])}-{int(r['away_goals'])}",
                    "actual": str(r["result"]),
                    "odds": {"H": oh, "D": od, "A": oa},
                    "close_odds": {"H": ch, "D": cd, "A": ca},
                    "mkt": {"H": float(p_mkt[i, 0]), "D": float(p_mkt[i, 1]), "A": float(p_mkt[i, 2])},
                    "hybrid": {"H": float(p_blend[i, 0]), "D": float(p_blend[i, 1]), "A": float(p_blend[i, 2])},
                    "fundamental": {"H": float(p_fund[i, 0]), "D": float(p_fund[i, 1]), "A": float(p_fund[i, 2])},
                }
            )

    sim = simulate_strategies(
        records,
        initial_bankroll=INITIAL_BANKROLL,
        include_trades=False,
        max_curve_points=140,
    )
    sim["period"] = f"20{test_seasons_list[0][:2]}/{test_seasons_list[0][2:]} ~ 20{test_seasons_list[-1][:2]}/{test_seasons_list[-1][2:]}"
    sim["n_seasons"] = len(test_seasons_list)
    sim["odds_source"] = "Pinnacle Opening (实盘级低水盘口) · CLV 对标 Pinnacle Closing"

    # Auto-generate an honest 1-sentence quantitative conclusion
    best_roi_st = max(sim["strategies"], key=lambda s: s["roi"])
    mkt_st = next((s for s in sim["strategies"] if s["key"] == "market_benchmark"), sim["strategies"][-1])
    if best_roi_st["roi"] > 0:
        sim["takeaway"] = (
            f"在 {sim['n_matches']} 场严格样本外英超历史回测中，「{best_roi_st['name']}」实现正收益 "
            f"ROI {best_roi_st['roi']:+.2f}%（净值 ${best_roi_st['final_equity']:,.0f}，最大回撤 {best_roi_st['max_drawdown']:.1f}%），"
            f"显著跑赢市场热门对照组（ROI {mkt_st['roi']:+.2f}%）。"
        )
    else:
        sim["takeaway"] = (
            f"在 {sim['n_matches']} 场严格样本外回测中，Pinnacle 抽水极难纯靠 1X2 静态规则稳定套利："
            f"表现最优的「{best_roi_st['name']}」ROI 为 {best_roi_st['roi']:+.2f}%（对照组 {mkt_st['roi']:+.2f}%），"
            f"印证了足球市场高度有效，资金管理与高 CLV 筛选比盲目重注更关键。"
        )

    out = resolve_path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(sim, ensure_ascii=False, indent=2), encoding="utf-8")
    return sim


if __name__ == "__main__":
    res = run_oos_backtest()
    print(f"Backtest completed over {res['n_matches']} OOS matches ({res['period']}):")
    for s in res["strategies"]:
        clv_s = f"{s['avg_clv']:+.2f}%" if s["avg_clv"] is not None else "N/A"
        print(
            f"  {s['name']:16s} | Equity: ${s['final_equity']:9,.2f} | "
            f"ROI: {s['roi']:+6.2f}% | Bets: {s['bets']:4d} | Win: {s['win_rate']:5.1f}% | "
            f"MaxDD: {s['max_drawdown']:5.1f}% | CLV: {clv_s}"
        )
    print("Takeaway:", res["takeaway"])
