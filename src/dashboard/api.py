"""Precomputes rich JSON payloads and serves live V5 predictions for the V6 dashboard."""

from __future__ import annotations

from collections import defaultdict, deque
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import poisson

from src.config import load_config, resolve_path
from src.evaluation.metrics import CLASSES
from src.features import build_feature_pipeline
from src.inference.predictor import MatchPredictor
from src.models.dixon_coles import DixonColesModel
from src.tracking.ledger import load_ledger, summarize_graded_ledger


def _scoreline_matrix(dc: DixonColesModel, home: str, away: str, max_g: int = 5) -> tuple[list[list[float]], float, float, float, float]:
    """Return (5x5 probability matrix, lam, mu, p_over25, p_btts)."""
    att_h = dc.attack_[dc.team_to_idx_[home]] if home in dc.team_to_idx_ else -0.12
    dfn_h = dc.defense_[dc.team_to_idx_[home]] if home in dc.team_to_idx_ else -0.12
    att_a = dc.attack_[dc.team_to_idx_[away]] if away in dc.team_to_idx_ else -0.12
    dfn_a = dc.defense_[dc.team_to_idx_[away]] if away in dc.team_to_idx_ else -0.12

    lam = float(np.exp(np.clip(dc.intercept_ + dc.home_adv_ + att_h - dfn_a, -3.0, 3.0)))
    mu = float(np.exp(np.clip(dc.intercept_ + att_a - dfn_h, -3.0, 3.0)))
    g = np.arange(9)
    mat = np.outer(poisson.pmf(g, lam), poisson.pmf(g, mu))
    mat[0, 0] *= max(1.0 - lam * mu * dc.rho_, 1e-6)
    mat[0, 1] *= max(1.0 + lam * dc.rho_, 1e-6)
    mat[1, 0] *= max(1.0 + mu * dc.rho_, 1e-6)
    mat[1, 1] *= max(1.0 - dc.rho_, 1e-6)
    mat /= mat.sum()

    gh, ga = np.meshgrid(g, g, indexing="ij")
    p_over25 = float(mat[(gh + ga) >= 3].sum())
    p_btts = float(mat[(gh >= 1) & (ga >= 1)].sum())
    grid = [[round(float(mat[i, j]), 4) for j in range(max_g)] for i in range(max_g)]
    return grid, round(lam, 2), round(mu, 2), round(p_over25, 4), round(p_btts, 4)


class DashboardEngine:
    """Loads V5 models, historical EPL data, backtest benchmarks, and forward ledger."""

    def __init__(self, config_path: str = "configs/v5_fpl_xg.yaml") -> None:
        self.cfg = load_config(config_path)
        data_path = resolve_path(self.cfg["data"]["processed_path"])
        if not data_path.exists():
            data_path = resolve_path("data/processed/epl_matches_v2.csv")
        self.hist_df = pd.read_csv(data_path, dtype={"season": str})

        art_dir = resolve_path(self.cfg["artifacts"]["dir"])
        self.blend_pred = MatchPredictor.load(art_dir / "v5_fpl_blend_open_bundle.joblib")
        self.fund_pred = MatchPredictor.load(art_dir / "v5_fpl_fundamental_bundle.joblib")

        # Fit latest Goal Dixon-Coles on recent 4 years for live attack/defense & scorelines
        dates = pd.to_datetime(self.hist_df["date"])
        ref_day = dates.max()
        days_ago = (ref_day - dates).dt.days.to_numpy(dtype=np.float64)
        recent = days_ago <= 1460.0
        self.dc_latest = DixonColesModel(xi=0.0018, l2_reg=0.015).fit(
            self.hist_df.loc[recent, "home_team"].to_numpy(),
            self.hist_df.loc[recent, "away_team"].to_numpy(),
            self.hist_df.loc[recent, "home_goals"].to_numpy(),
            self.hist_df.loc[recent, "away_goals"].to_numpy(),
            days_ago[recent],
            use_rho=True,
        )

        self.pipeline = build_feature_pipeline(self.cfg["features"])
        self.hist_feats = self.pipeline.transform(self.hist_df)
        self._overview_cache: dict[str, Any] | None = None

    def _build_team_power(self) -> dict[str, Any]:
        latest_season = str(self.hist_df["season"].max())
        s_mask = (self.hist_df["season"] == latest_season).to_numpy()
        s_df = self.hist_df.loc[s_mask].reset_index(drop=True)
        s_feats = self.hist_feats.loc[s_mask].reset_index(drop=True)

        teams_20 = sorted(set(s_df["home_team"].unique()) | set(s_df["away_team"].unique()))

        # Track Elo trajectory and recent 5-match PPG/GD per team in latest season
        elo_series: dict[str, list[dict[str, Any]]] = defaultdict(list)
        recent5: dict[str, deque[tuple[float, float]]] = defaultdict(lambda: deque(maxlen=5))
        latest_elo: dict[str, float] = {}

        for i, row in s_df.iterrows():
            dt = str(row["date"])[:10]
            ht, at = row["home_team"], row["away_team"]
            eh = float(s_feats.at[i, "elo_home"])
            ea = float(s_feats.at[i, "elo_away"])
            elo_series[ht].append({"date": dt, "elo": round(eh, 1)})
            elo_series[at].append({"date": dt, "elo": round(ea, 1)})
            latest_elo[ht] = eh
            latest_elo[at] = ea

            res = str(row["result"])
            gd = float(row["home_goals"] - row["away_goals"])
            recent5[ht].append((3.0 if res == "H" else (1.0 if res == "D" else 0.0), gd))
            recent5[at].append((3.0 if res == "A" else (1.0 if res == "D" else 0.0), -gd))

        team_cards = []
        for t in teams_20:
            att = float(self.dc_latest.attack_[self.dc_latest.team_to_idx_[t]]) if t in self.dc_latest.team_to_idx_ else 0.0
            dfn = float(self.dc_latest.defense_[self.dc_latest.team_to_idx_[t]]) if t in self.dc_latest.team_to_idx_ else 0.0
            r5 = list(recent5[t])
            ppg5 = sum(x[0] for x in r5) / len(r5) if r5 else 1.3
            gd5 = sum(x[1] for x in r5) if r5 else 0.0
            team_cards.append(
                {
                    "team": t,
                    "elo": round(latest_elo.get(t, 1500.0), 1),
                    "attack": round(att, 3),
                    "defense": round(dfn, 3),
                    "ppg5": round(ppg5, 2),
                    "gd5": int(gd5),
                }
            )
        team_cards.sort(key=lambda x: x["elo"], reverse=True)
        return {
            "season": latest_season,
            "teams": team_cards,
            "elo_trajectories": dict(elo_series),
        }

    def _build_matchweek(self) -> list[dict[str, Any]]:
        ledger = load_ledger(resolve_path("artifacts/v4_automation/predictions_ledger.csv"))
        pending = ledger[~ledger["actual_result"].isin(["H", "D", "A"])].copy()
        if pending.empty:
            pending = ledger.tail(10).copy()

        matches = []
        for _, r in pending.iterrows():
            ht, at = str(r["home_team"]), str(r["away_team"])
            grid, lam, mu, p_o25, p_btts = _scoreline_matrix(self.dc_latest, ht, at, max_g=5)
            matches.append(
                {
                    "match_key": str(r["match_key"]),
                    "date": str(r["match_date"])[:10],
                    "home_team": ht,
                    "away_team": at,
                    "odds": {
                        "H": round(float(r["odds_h"]), 2) if pd.notna(r["odds_h"]) else None,
                        "D": round(float(r["odds_d"]), 2) if pd.notna(r["odds_d"]) else None,
                        "A": round(float(r["odds_a"]), 2) if pd.notna(r["odds_a"]) else None,
                    },
                    "mkt": {
                        "H": round(float(r["mkt_H"]), 4),
                        "D": round(float(r["mkt_D"]), 4),
                        "A": round(float(r["mkt_A"]), 4),
                    },
                    "hybrid": {
                        "H": round(float(r["v3_blend_H"]), 4),
                        "D": round(float(r["v3_blend_D"]), 4),
                        "A": round(float(r["v3_blend_A"]), 4),
                    },
                    "fundamental": {
                        "H": round(float(r["v3_fund_H"]), 4),
                        "D": round(float(r["v3_fund_D"]), 4),
                        "A": round(float(r["v3_fund_A"]), 4),
                    },
                    "top_pick": str(r["top_pick"]),
                    "confidence": round(float(r["confidence"]), 4),
                    "exp_home": lam,
                    "exp_away": mu,
                    "p_over25": p_o25,
                    "p_btts": p_btts,
                    "top_scores": str(r["top_scores"]),
                    "max_fund_vs_mkt": str(r["max_fund_vs_mkt"]),
                    "abs_div": round(float(r["abs_div"]), 4),
                    "score_matrix": grid,
                }
            )
        return matches

    def _build_benchmarks(self) -> dict[str, Any]:
        # Load V1, V3, V5 backtest summaries
        comparison = [
            {"version": "Ref", "model": "Closing Odds (1h Pre-KO)", "log_loss": 0.9687, "rps": 0.1975, "ece": 0.0061, "accuracy": 0.5420},
            {"version": "V5", "model": "V5 FPL Real-xG Blend", "log_loss": 0.9720, "rps": 0.1988, "ece": 0.0062, "accuracy": 0.5370},
            {"version": "V3", "model": "Market Avg Open", "log_loss": 0.9721, "rps": 0.1988, "ece": 0.0104, "accuracy": 0.5406},
            {"version": "V1", "model": "Pinnacle Open Baseline", "log_loss": 0.9723, "rps": 0.1988, "ece": 0.0100, "accuracy": 0.5388},
            {"version": "V3", "model": "V3 Dixon-Coles Blend", "log_loss": 0.9724, "rps": 0.1989, "ece": 0.0085, "accuracy": 0.5374},
            {"version": "V1", "model": "V1 Raw LogReg", "log_loss": 0.9802, "rps": 0.2006, "ece": 0.0143, "accuracy": 0.5317},
            {"version": "V5", "model": "V5 Pure Football (0 Odds)", "log_loss": 0.9815, "rps": 0.2009, "ece": 0.0106, "accuracy": 0.5299},
        ]

        # Per-season Log-Loss from V5 backtest report
        per_season_path = resolve_path("artifacts/v5_fpl_xg/backtest_per_season.csv")
        per_season: dict[str, Any] = {"seasons": [], "series": {}}
        if per_season_path.exists():
            ps_df = pd.read_csv(per_season_path, dtype={"season": str})
            seasons = sorted(ps_df["season"].unique().tolist())
            per_season["seasons"] = seasons
            for key, label in [
                ("v5_fpl_blend_open", "V5 Real-xG Blend"),
                ("baseline_open", "V1 Pinnacle Open"),
                ("baseline_closing", "Closing Odds"),
                ("v5_fpl_fundamental", "V5 Pure Football"),
            ]:
                sub = ps_df[ps_df["model"] == key].set_index("season")
                per_season["series"][label] = [
                    round(float(sub.loc[s, "log_loss"]), 4) if s in sub.index else None for s in seasons
                ]

        # Calibration curve from V1 baseline test predictions (2,810 matches)
        cal_points = []
        cal_path = resolve_path("artifacts/v1_market/test_predictions_baseline.csv")
        if cal_path.exists():
            c_df = pd.read_csv(cal_path)
            p_flat = np.concatenate([c_df["prob_H"], c_df["prob_D"], c_df["prob_A"]])
            y_flat = np.concatenate(
                [(c_df["result"] == "H").astype(int), (c_df["result"] == "D").astype(int), (c_df["result"] == "A").astype(int)]
            )
            bins = np.linspace(0.0, 1.0, 11)
            for i in range(10):
                lo, hi = bins[i], bins[i + 1]
                m = (p_flat >= lo) & (p_flat <= hi if i == 9 else p_flat < hi)
                if np.any(m):
                    cal_points.append(
                        {
                            "predicted": round(float(p_flat[m].mean()), 4),
                            "actual": round(float(y_flat[m].mean()), 4),
                            "count": int(m.sum()),
                        }
                    )

        return {
            "comparison": comparison,
            "per_season": per_season,
            "calibration": cal_points,
        }

    def _build_ledger(self) -> dict[str, Any]:
        ledger = load_ledger(resolve_path("artifacts/v4_automation/predictions_ledger.csv"))
        summary = summarize_graded_ledger(ledger)
        rows = []
        for _, r in ledger.iloc[::-1].iterrows():
            is_graded = pd.notna(r["actual_result"]) and str(r["actual_result"]) in ("H", "D", "A")
            rows.append(
                {
                    "match_date": str(r["match_date"])[:10],
                    "home_team": str(r["home_team"]),
                    "away_team": str(r["away_team"]),
                    "hybrid_H": round(float(r["v3_blend_H"]), 4),
                    "hybrid_D": round(float(r["v3_blend_D"]), 4),
                    "hybrid_A": round(float(r["v3_blend_A"]), 4),
                    "top_pick": str(r["top_pick"]),
                    "confidence": round(float(r["confidence"]), 4),
                    "status": "graded" if is_graded else "pending",
                    "score": f"{int(r['actual_home_goals'])}-{int(r['actual_away_goals'])}" if is_graded else "-",
                    "actual_result": str(r["actual_result"]) if is_graded else "-",
                    "hit": bool(int(r["hit_blend"]) == 1) if is_graded and pd.notna(r["hit_blend"]) else None,
                    "log_loss": round(float(r["logloss_blend"]), 4) if is_graded and pd.notna(r["logloss_blend"]) else None,
                }
            )
        return {
            "total": len(ledger),
            "graded": int(sum(1 for x in rows if x["status"] == "graded")),
            "pending": int(sum(1 for x in rows if x["status"] == "pending")),
            "summary": summary.to_dict(orient="records") if not summary.empty else [],
            "rows": rows,
        }

    def get_overview(self, force_refresh: bool = False) -> dict[str, Any]:
        if self._overview_cache is None or force_refresh:
            self._overview_cache = {
                "meta": {
                    "model_version": "V5 (FPL Real-xG + Dixon-Coles)",
                    "total_matches": int(len(self.hist_df)),
                    "latest_match_date": str(self.hist_df["date"].max())[:10],
                    "season": str(self.hist_df["season"].max()),
                    "backtest_matches": 2810,
                    "v5_log_loss": 0.9720,
                    "v5_ece": 0.0062,
                },
                "matchweek": self._build_matchweek(),
                "power": self._build_team_power(),
                "benchmark": self._build_benchmarks(),
                "ledger": self._build_ledger(),
            }
        return self._overview_cache

    def predict_live(
        self,
        home_team: str,
        away_team: str,
        odds_h: float,
        odds_d: float,
        odds_a: float,
    ) -> dict[str, Any]:
        """Run live V5 Hybrid + V5 Pure Football + Dixon-Coles scoreline prediction."""
        latest_season = str(self.hist_df["season"].max())
        next_date = (pd.to_datetime(self.hist_df["date"]).max() + pd.Timedelta(days=5)).strftime("%Y-%m-%d")
        row = pd.DataFrame(
            [
                {
                    "season": latest_season,
                    "date": next_date,
                    "home_team": home_team,
                    "away_team": away_team,
                    "ps_h": odds_h,
                    "ps_d": odds_d,
                    "ps_a": odds_a,
                    "avg_h": odds_h,
                    "avg_d": odds_d,
                    "avg_a": odds_a,
                    "result": np.nan,
                }
            ]
        )
        # Re-use last 600 matches of history for fast (<0.3s) live feature extraction
        tail_hist = self.hist_df.tail(600).reset_index(drop=True)
        combined = pd.concat([tail_hist, row], ignore_index=True)
        feats = self.pipeline.transform(combined).iloc[[-1]].reset_index(drop=True)

        p_mkt = feats[["ref_pinnacle_power_h", "ref_pinnacle_power_d", "ref_pinnacle_power_a"]].to_numpy()[0]
        p_hyb = self.blend_pred.model.predict_proba(feats)[0]
        p_fnd = self.fund_pred.model.predict_proba(feats)[0]
        grid, lam, mu, p_o25, p_btts = _scoreline_matrix(self.dc_latest, home_team, away_team, max_g=5)

        pick_idx = int(np.argmax(p_hyb))
        vig = float((1.0 / odds_h + 1.0 / odds_d + 1.0 / odds_a) - 1.0)
        return {
            "home_team": home_team,
            "away_team": away_team,
            "vig": round(vig, 4),
            "mkt": {"H": round(float(p_mkt[0]), 4), "D": round(float(p_mkt[1]), 4), "A": round(float(p_mkt[2]), 4)},
            "hybrid": {"H": round(float(p_hyb[0]), 4), "D": round(float(p_hyb[1]), 4), "A": round(float(p_hyb[2]), 4)},
            "fundamental": {"H": round(float(p_fnd[0]), 4), "D": round(float(p_fnd[1]), 4), "A": round(float(p_fnd[2]), 4)},
            "fair_odds": {
                "H": round(float(1.0 / p_hyb[0]), 2),
                "D": round(float(1.0 / p_hyb[1]), 2),
                "A": round(float(1.0 / p_hyb[2]), 2),
            },
            "top_pick": CLASSES[pick_idx],
            "confidence": round(float(p_hyb[pick_idx]), 4),
            "exp_home": lam,
            "exp_away": mu,
            "p_over25": p_o25,
            "p_btts": p_btts,
            "score_matrix": grid,
        }
