"""Dashboard backend engine serving Polymarket-style dynamic match data and live V5 predictions."""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import poisson

from src.config import load_config, resolve_path
from src.evaluation.metrics import CLASSES, encode_targets
from src.features import build_feature_pipeline
from src.inference.predictor import MatchPredictor
from src.models import create_model
from src.models.dixon_coles import DixonColesModel
from src.simulation.paper_ledger import PaperTradingEngine
from src.simulation.season_sim import SeasonSupercomputer
from src.tactics.fm_analyzer import FMTacticalAnalyzer
from src.tactics.squad_board import SquadBoardEngine
from src.tracking.ledger import load_ledger
from src.tracking.review_engine import WeeklyReviewEngine

# Authentic EPL club badge colors & 3-letter codes (Polymarket sports style)
CLUB_META: dict[str, tuple[str, str]] = {
    "Arsenal": ("ARS", "#EF0107"),
    "Aston Villa": ("AVL", "#670E36"),
    "Bournemouth": ("BOU", "#DA291C"),
    "Brentford": ("BRE", "#E30613"),
    "Brighton": ("BHA", "#0057B8"),
    "Chelsea": ("CHE", "#034694"),
    "Coventry": ("COV", "#27A9E1"),
    "Crystal Palace": ("CRY", "#1B458F"),
    "Everton": ("EVE", "#003399"),
    "Fulham": ("FUL", "#374151"),
    "Hull": ("HUL", "#F5A12D"),
    "Ipswich": ("IPS", "#3A64A3"),
    "Leeds": ("LEE", "#D97706"),
    "Liverpool": ("LIV", "#C8102E"),
    "Man City": ("MCI", "#6CABDD"),
    "Man United": ("MUN", "#DA291C"),
    "Newcastle": ("NEW", "#241F20"),
    "Nott'm Forest": ("NFO", "#DD0000"),
    "Sunderland": ("SUN", "#EB172B"),
    "Tottenham": ("TOT", "#132257"),
}


def _elo_to_1x2(elo_h: float, elo_a: float, home_adv: float = 65.0) -> tuple[float, float, float]:
    """Convert pre-match Elo ratings into realistic 3-way football (H, D, A) probabilities."""
    diff = (elo_h + home_adv) - elo_a
    exp_h = 1.0 / (1.0 + 10.0 ** (-diff / 400.0))
    # Empirical EPL draw probability peaks around ~0.28 when teams are evenly matched
    p_d = float(np.clip(0.28 * np.exp(-((diff / 340.0) ** 2)), 0.11, 0.30))
    p_h = float(np.clip(exp_h - 0.5 * p_d, 0.03, 0.92))
    p_a = float(np.clip(1.0 - p_h - p_d, 0.03, 0.92))
    total = p_h + p_d + p_a
    return round(p_h / total, 4), round(p_d / total, 4), round(p_a / total, 4)


def _scoreline_details(
    dc: DixonColesModel, home: str, away: str, top_k: int = 5
) -> tuple[list[dict[str, Any]], float, float, float, float]:
    """Return (top_k exact scorelines, lam, mu, p_over25, p_btts)."""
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

    flat_idx = np.argsort(mat.ravel())[::-1][:top_k]
    top_scores = [
        {"score": f"{idx // 9}-{idx % 9}", "prob": round(float(mat.ravel()[idx]), 4)}
        for idx in flat_idx
    ]
    return top_scores, round(lam, 2), round(mu, 2), round(p_over25, 4), round(p_btts, 4)


class DashboardEngine:
    """Loads V5 models and serves compact, dynamic Polymarket-style match payloads."""

    def __init__(self, config_path: str = "configs/v5_fpl_xg.yaml", refresh_squads: bool = False) -> None:
        self.cfg = load_config(config_path)
        data_path = resolve_path(self.cfg["data"]["processed_path"])
        if not data_path.exists():
            data_path = resolve_path("data/processed/epl_matches_v2.csv")
        self.hist_df = pd.read_csv(data_path, dtype={"season": str})

        self.pipeline = build_feature_pipeline(self.cfg["features"])
        self.hist_feats = self.pipeline.transform(self.hist_df)

        art_dir = resolve_path(self.cfg["artifacts"]["dir"])
        blend_path = art_dir / "v5_fpl_blend_open_bundle.joblib"
        fund_path = art_dir / "v5_fpl_fundamental_bundle.joblib"
        if not blend_path.exists() or not fund_path.exists():
            y = encode_targets(self.hist_df["result"].to_numpy())
            for name, out_path in [
                ("v5_fpl_blend_open", blend_path),
                ("v5_fpl_fundamental", fund_path),
            ]:
                if not out_path.exists():
                    model = create_model(self.cfg["models"][name])
                    model.fit(self.hist_feats, y, feature_columns=self.pipeline.feature_columns)
                    MatchPredictor(model=model, feature_cfg=self.cfg["features"], model_name=name).save(out_path)

        self.blend_pred = MatchPredictor.load(blend_path)
        self.fund_pred = MatchPredictor.load(fund_path)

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

        self.tactical_analyzer = FMTacticalAnalyzer(self.hist_df)
        try:
            self.squads_map = SquadBoardEngine(force_refresh=refresh_squads).build_payload(CLUB_META)
        except Exception as exc:
            print(f"[warn] Could not load live FPL squads ({exc}); skipping squad board.")
            self.squads_map = {}
        self.review_engine = WeeklyReviewEngine(self.hist_df, force_refresh_latest=refresh_squads)
        self.paper_engine = PaperTradingEngine(self.hist_df)
        self.season_sim = SeasonSupercomputer(self.hist_df, dc_goal=self.dc_latest, n_sims=10000)
        self._overview_cache: dict[str, Any] | None = None

    def _build_team_histories(self) -> tuple[dict[str, list[float]], dict[str, list[dict[str, Any]]], dict[str, float]]:
        """Extract each team's GW-by-GW Elo series and last-5 W/D/L results for the latest season."""
        latest_season = str(self.hist_df["season"].max())
        s_mask = (self.hist_df["season"] == latest_season).to_numpy()
        s_df = self.hist_df.loc[s_mask].reset_index(drop=True)
        s_feats = self.hist_feats.loc[s_mask].reset_index(drop=True)

        elo_hist: dict[str, list[float]] = defaultdict(list)
        form_5: dict[str, deque[dict[str, Any]]] = defaultdict(lambda: deque(maxlen=5))
        latest_elo: dict[str, float] = {}

        for i, row in s_df.iterrows():
            ht, at = str(row["home_team"]), str(row["away_team"])
            eh = float(s_feats.at[i, "elo_home"])
            ea = float(s_feats.at[i, "elo_away"])
            elo_hist[ht].append(eh)
            elo_hist[at].append(ea)
            latest_elo[ht] = eh
            latest_elo[at] = ea

            hg, ag = int(row["home_goals"]), int(row["away_goals"])
            res = str(row["result"])
            dt = str(row["date"])[:10]
            h_res = "W" if res == "H" else ("D" if res == "D" else "L")
            a_res = "W" if res == "A" else ("D" if res == "D" else "L")
            form_5[ht].append({"res": h_res, "opp": at, "score": f"{hg}-{ag}", "venue": "H", "date": dt})
            form_5[at].append({"res": a_res, "opp": ht, "score": f"{ag}-{hg}", "venue": "A", "date": dt})

        return dict(elo_hist), {t: list(q) for t, q in form_5.items()}, latest_elo

    def _build_match_timeline(
        self,
        ht: str,
        at: str,
        elo_hist: dict[str, list[float]],
        final_hybrid: dict[str, float],
        match_date: str,
    ) -> list[dict[str, Any]]:
        """Construct real GW1 -> GW15 -> Pre-Match dynamic probability evolution series."""
        h_series = elo_hist.get(ht, [1500.0])
        a_series = elo_hist.get(at, [1500.0])
        n_pts = min(len(h_series), len(a_series))

        timeline: list[dict[str, Any]] = []
        for idx in range(n_pts):
            ph, pd_, pa = _elo_to_1x2(h_series[idx], a_series[idx])
            timeline.append({"label": f"GW{idx + 1}", "H": ph, "D": pd_, "A": pa})

        # Final point: Live V5 Hybrid pre-match forecast
        timeline.append(
            {
                "label": f"赛前 ({match_date[5:]})",
                "H": final_hybrid["H"],
                "D": final_hybrid["D"],
                "A": final_hybrid["A"],
            }
        )
        return timeline

    def get_overview(self, force_refresh: bool = False) -> dict[str, Any]:
        if self._overview_cache is not None and not force_refresh:
            return self._overview_cache

        elo_hist, form_5, latest_elo = self._build_team_histories()
        ledger = load_ledger(resolve_path("artifacts/v4_automation/predictions_ledger.csv"))
        pending = ledger[~ledger["actual_result"].isin(["H", "D", "A"])].copy()
        if pending.empty:
            pending = ledger.tail(10).copy()

        matches = []
        for _, r in pending.iterrows():
            ht, at = str(r["home_team"]), str(r["away_team"])
            h_code, h_color = CLUB_META.get(ht, (ht[:3].upper(), "#10b981"))
            a_code, a_color = CLUB_META.get(at, (at[:3].upper(), "#38bdf8"))
            if h_color == a_color:
                a_color = "#6366f1"

            top_scores, lam, mu, p_o25, p_btts = _scoreline_details(self.dc_latest, ht, at, top_k=5)
            hybrid = {
                "H": round(float(r["v3_blend_H"]), 4),
                "D": round(float(r["v3_blend_D"]), 4),
                "A": round(float(r["v3_blend_A"]), 4),
            }
            mkt = {
                "H": round(float(r["mkt_H"]), 4),
                "D": round(float(r["mkt_D"]), 4),
                "A": round(float(r["mkt_A"]), 4),
            }
            fund = {
                "H": round(float(r["v3_fund_H"]), 4),
                "D": round(float(r["v3_fund_D"]), 4),
                "A": round(float(r["v3_fund_A"]), 4),
            }
            m_date = str(r["match_date"])[:10]
            timeline = self._build_match_timeline(ht, at, elo_hist, hybrid, m_date)

            matches.append(
                {
                    "match_key": str(r["match_key"]),
                    "date": m_date,
                    "home": {
                        "name": ht,
                        "code": h_code,
                        "color": h_color,
                        "elo": round(latest_elo.get(ht, 1500.0), 0),
                        "form": form_5.get(ht, []),
                    },
                    "away": {
                        "name": at,
                        "code": a_code,
                        "color": a_color,
                        "elo": round(latest_elo.get(at, 1500.0), 0),
                        "form": form_5.get(at, []),
                    },
                    "odds": {
                        "H": round(float(r["odds_h"]), 2) if pd.notna(r["odds_h"]) else round(1.0 / mkt["H"], 2),
                        "D": round(float(r["odds_d"]), 2) if pd.notna(r["odds_d"]) else round(1.0 / mkt["D"], 2),
                        "A": round(float(r["odds_a"]), 2) if pd.notna(r["odds_a"]) else round(1.0 / mkt["A"], 2),
                    },
                    "mkt": mkt,
                    "hybrid": hybrid,
                    "fundamental": fund,
                    "top_pick": str(r["top_pick"]),
                    "confidence": round(float(r["confidence"]), 4),
                    "exp_home": lam,
                    "exp_away": mu,
                    "p_over25": p_o25,
                    "p_btts": p_btts,
                    "top_scores": top_scores,
                    "max_fund_vs_mkt": str(r["max_fund_vs_mkt"]),
                    "abs_div": round(float(r["abs_div"]), 4),
                    "timeline": timeline,
                }
            )

        played_gws = max((len(v) for v in elo_hist.values()), default=16)
        has_pending = not ledger[~ledger["actual_result"].isin(["H", "D", "A"])].empty
        current_mw = played_gws + 1 if has_pending else played_gws

        self._overview_cache = {
            "meta": {
                "model_version": "V5 Real-xG",
                "season": "2026/27",
                "matchweek": int(current_mw),
                "v5_log_loss": 0.9720,
                "v5_ece": 0.0062,
            },
            "matches": matches,
            "clubs": self.tactical_analyzer.get_all_clubs_payload(
                CLUB_META, elo_hist, form_5, latest_elo
            ),
            "squads": self.squads_map,
            "reviews": self.review_engine.build_payload(CLUB_META),
            "paper_trading": self.paper_engine.build_payload(),
            "supercomputer": self.season_sim.simulate(CLUB_META, latest_elo),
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
        """Run live V5 re-pricing when user adjusts odds in the simulator."""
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
        tail_hist = self.hist_df.tail(600).reset_index(drop=True)
        combined = pd.concat([tail_hist, row], ignore_index=True)
        feats = self.pipeline.transform(combined).iloc[[-1]].reset_index(drop=True)

        p_mkt = feats[["ref_pinnacle_power_h", "ref_pinnacle_power_d", "ref_pinnacle_power_a"]].to_numpy()[0]
        p_hyb = self.blend_pred.model.predict_proba(feats)[0]
        p_fnd = self.fund_pred.model.predict_proba(feats)[0]
        pick_idx = int(np.argmax(p_hyb))
        return {
            "mkt": {"H": round(float(p_mkt[0]), 4), "D": round(float(p_mkt[1]), 4), "A": round(float(p_mkt[2]), 4)},
            "hybrid": {"H": round(float(p_hyb[0]), 4), "D": round(float(p_hyb[1]), 4), "A": round(float(p_hyb[2]), 4)},
            "fundamental": {"H": round(float(p_fnd[0]), 4), "D": round(float(p_fnd[1]), 4), "A": round(float(p_fnd[2]), 4)},
            "top_pick": CLASSES[pick_idx],
            "confidence": round(float(p_hyb[pick_idx]), 4),
        }
