"""Live forward-tracking paper trading engine synced with predictions_ledger.csv."""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd

from src.config import resolve_path
from src.simulation.strategies import INITIAL_BANKROLL, simulate_strategies
from src.tracking.ledger import load_ledger


class PaperTradingEngine:
    """Builds live forward-tracking paper trading + cached OOS backtest payload for the dashboard."""

    def __init__(self, hist_df: pd.DataFrame) -> None:
        self.hist_df = hist_df.copy()
        self.hist_df["dt"] = pd.to_datetime(self.hist_df["date"], errors="coerce")

    def _lookup_closing_odds(self, match_date: str, home: str, away: str) -> dict[str, float | None]:
        pred_dt = pd.to_datetime(match_date, errors="coerce")
        if pd.isna(pred_dt):
            return {}
        cand = self.hist_df[
            (self.hist_df["home_team"] == home)
            & (self.hist_df["away_team"] == away)
            & ((self.hist_df["dt"] - pred_dt).abs().dt.days <= 4)
        ]
        if cand.empty:
            return {}
        m = cand.iloc[0]
        return {
            "H": float(m["psc_h"]) if pd.notna(m.get("psc_h")) else None,
            "D": float(m["psc_d"]) if pd.notna(m.get("psc_d")) else None,
            "A": float(m["psc_a"]) if pd.notna(m.get("psc_a")) else None,
        }

    def build_live_payload(self) -> dict[str, Any]:
        ledger = load_ledger(resolve_path("artifacts/v4_automation/predictions_ledger.csv"))
        if ledger.empty:
            return simulate_strategies([], initial_bankroll=INITIAL_BANKROLL, include_trades=True)

        ledger = ledger.sort_values(["match_date", "home_team"]).reset_index(drop=True)
        records: list[dict[str, Any]] = []
        for _, r in ledger.iterrows():
            m_date = str(r["match_date"])[:10]
            ht, at = str(r["home_team"]), str(r["away_team"])
            actual = str(r["actual_result"]) if pd.notna(r.get("actual_result")) else None
            score = (
                f"{int(r['actual_home_goals'])}-{int(r['actual_away_goals'])}"
                if actual in ("H", "D", "A")
                else ""
            )

            oh = float(r["odds_h"]) if pd.notna(r.get("odds_h")) else round(1.0 / max(float(r["mkt_H"]), 0.02), 2)
            od = float(r["odds_d"]) if pd.notna(r.get("odds_d")) else round(1.0 / max(float(r["mkt_D"]), 0.02), 2)
            oa = float(r["odds_a"]) if pd.notna(r.get("odds_a")) else round(1.0 / max(float(r["mkt_A"]), 0.02), 2)

            close_odds = self._lookup_closing_odds(m_date, ht, at) if actual in ("H", "D", "A") else {}

            records.append(
                {
                    "date": m_date,
                    "home": ht,
                    "away": at,
                    "score": score,
                    "actual": actual,
                    "odds": {"H": oh, "D": od, "A": oa},
                    "close_odds": close_odds,
                    "mkt": {"H": float(r["mkt_H"]), "D": float(r["mkt_D"]), "A": float(r["mkt_A"])},
                    "hybrid": {"H": float(r["v3_blend_H"]), "D": float(r["v3_blend_D"]), "A": float(r["v3_blend_A"])},
                    "fundamental": {"H": float(r["v3_fund_H"]), "D": float(r["v3_fund_D"]), "A": float(r["v3_fund_A"])},
                }
            )

        sim = simulate_strategies(
            records,
            initial_bankroll=INITIAL_BANKROLL,
            include_trades=True,
            max_curve_points=200,
        )
        graded_dates = [r["date"] for r in records if r["actual"] in ("H", "D", "A")]
        sim["period"] = f"{min(graded_dates)} ~ {max(graded_dates)}" if graded_dates else "待结算"
        sim["odds_source"] = "赛前实盘锁定赔率（GW16 起自动追踪）"

        if sim["n_matches"] > 0:
            active_strats = [s for s in sim["strategies"] if s["bets"] > 0]
            leader = max(active_strats, key=lambda s: s["final_equity"]) if active_strats else sim["strategies"][0]
            sim["takeaway"] = (
                f"实盘前瞻已自动结算 {sim['n_matches']} 场（当前待结算 {sim['n_pending']} 场）："
                f"暂列第一的是「{leader['name']}」（净值 ${leader['final_equity']:,.0f}，ROI {leader['roi']:+.1f}%，命中 {leader['wins']}/{leader['bets']} 笔）。"
            )
        else:
            sim["takeaway"] = "暂无已结算实盘记录，待本轮完赛后自动结算。"
        return sim

    def build_payload(self) -> dict[str, Any]:
        bt_path = resolve_path("artifacts/v9_simulation/backtest_summary.json")
        bt_ps = bt_max = bt_ou25 = bt_ah = None
        if bt_path.exists():
            try:
                raw = json.loads(bt_path.read_text(encoding="utf-8"))
                if "pinnacle" in raw:
                    bt_ps = raw.get("pinnacle")
                    bt_max = raw.get("max_odds")
                    bt_ou25 = raw.get("ou25")
                    bt_ah = raw.get("ah")
                else:
                    bt_ps = raw
            except Exception:
                pass
        return {
            "live": self.build_live_payload(),
            "backtest": bt_ps,
            "backtest_max": bt_max,
            "backtest_ou25": bt_ou25,
            "backtest_ah": bt_ah,
        }
