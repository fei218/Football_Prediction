"""Leak-free Over/Under 2.5 Goals feature builder (Tempo + Time-Decayed Dixon-Coles totals)."""

from __future__ import annotations

from collections import defaultdict, deque

import numpy as np
import pandas as pd
from scipy.stats import poisson

from src.features.base import BaseFeatureBuilder
from src.models.dixon_coles import DixonColesModel


def _dc_over25(dc: DixonColesModel, home: str, away: str) -> tuple[float, float]:
    """Return (P(total_goals >= 3), expected_total_goals) from fitted Dixon-Coles."""
    att_h = dc.attack_[dc.team_to_idx_[home]] if home in dc.team_to_idx_ else -0.12
    dfn_h = dc.defense_[dc.team_to_idx_[home]] if home in dc.team_to_idx_ else -0.12
    att_a = dc.attack_[dc.team_to_idx_[away]] if away in dc.team_to_idx_ else -0.12
    dfn_a = dc.defense_[dc.team_to_idx_[away]] if away in dc.team_to_idx_ else -0.12

    lam = float(np.exp(np.clip(dc.intercept_ + dc.home_adv_ + att_h - dfn_a, -3.0, 3.0)))
    mu = float(np.exp(np.clip(dc.intercept_ + att_a - dfn_h, -3.0, 3.0)))
    g = np.arange(10)
    mat = np.outer(poisson.pmf(g, lam), poisson.pmf(g, mu))
    if dc.rho_ != 0.0:
        mat[0, 0] *= max(1.0 - lam * mu * dc.rho_, 1e-6)
        mat[0, 1] *= max(1.0 + lam * dc.rho_, 1e-6)
        mat[1, 0] *= max(1.0 + mu * dc.rho_, 1e-6)
        mat[1, 1] *= max(1.0 - dc.rho_, 1e-6)
    mat /= mat.sum()

    gh, ga = np.meshgrid(g, g, indexing="ij")
    p_o25 = float(mat[(gh + ga) >= 3].sum())
    return p_o25, lam + mu


class OU25FeatureBuilder(BaseFeatureBuilder):
    """Builds strictly pre-match scoring-tempo and Dixon-Coles total-goal features."""

    name = "ou25"

    _FEATURE_COLS = [
        "tempo_total_goals_5",
        "tempo_total_goals_15",
        "tempo_o25_rate_15",
        "tempo_total_shots_15",
        "tempo_total_sot_15",
        "dc_goal_p_o25",
        "dc_goal_exp_total",
        "dc_xg_p_o25",
        "dc_xg_exp_total",
        "dc_combo_p_o25",
    ]

    @property
    def feature_columns(self) -> list[str]:
        return list(self._FEATURE_COLS)

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        short_w = int(self.config.get("short_window", 5))
        long_w = int(self.config.get("long_window", 15))
        xi = float(self.config.get("xi", 0.0018))
        l2_reg = float(self.config.get("l2_reg", 0.015))
        refit_days = int(self.config.get("refit_every_days", 14))
        min_hist = int(self.config.get("min_history_matches", 150))

        n = len(df)
        out = {
            "tempo_total_goals_5": np.full(n, 2.75, dtype=np.float64),
            "tempo_total_goals_15": np.full(n, 2.75, dtype=np.float64),
            "tempo_o25_rate_15": np.full(n, 0.54, dtype=np.float64),
            "tempo_total_shots_15": np.full(n, 25.0, dtype=np.float64),
            "tempo_total_sot_15": np.full(n, 8.5, dtype=np.float64),
            "dc_goal_p_o25": np.full(n, 0.54, dtype=np.float64),
            "dc_goal_exp_total": np.full(n, 2.75, dtype=np.float64),
            "dc_xg_p_o25": np.full(n, 0.54, dtype=np.float64),
            "dc_xg_exp_total": np.full(n, 2.75, dtype=np.float64),
            "dc_combo_p_o25": np.full(n, 0.54, dtype=np.float64),
        }

        dates = pd.to_datetime(df["date"], errors="coerce")
        homes = df["home_team"].astype(str).to_numpy()
        aways = df["away_team"].astype(str).to_numpy()
        hg = pd.to_numeric(df.get("home_goals"), errors="coerce").to_numpy(dtype=np.float64)
        ag = pd.to_numeric(df.get("away_goals"), errors="coerce").to_numpy(dtype=np.float64)
        hs = pd.to_numeric(df.get("home_shots"), errors="coerce").to_numpy(dtype=np.float64)
        as_ = pd.to_numeric(df.get("away_shots"), errors="coerce").to_numpy(dtype=np.float64)
        hst = pd.to_numeric(df.get("home_sot"), errors="coerce").to_numpy(dtype=np.float64)
        ast = pd.to_numeric(df.get("away_sot"), errors="coerce").to_numpy(dtype=np.float64)
        hc = pd.to_numeric(df.get("home_corners"), errors="coerce").to_numpy(dtype=np.float64)
        ac = pd.to_numeric(df.get("away_corners"), errors="coerce").to_numpy(dtype=np.float64)
        results = df["result"].astype(str).to_numpy() if "result" in df.columns else [None] * n

        # 1. Rolling tempo features (strictly pre-match)
        # Per team deque of (total_goals, is_over25, total_shots, total_sot)
        hist_tempo: dict[str, deque[tuple[float, float, float, float]]] = defaultdict(
            lambda: deque(maxlen=long_w)
        )

        def _agg_t(q: deque, w: int) -> tuple[float, float, float, float]:
            if not q:
                return 2.75, 0.54, 25.0, 8.5
            items = list(q)[-w:]
            m = len(items)
            return (
                sum(x[0] for x in items) / m,
                sum(x[1] for x in items) / m,
                sum(x[2] for x in items) / m,
                sum(x[3] for x in items) / m,
            )

        for i in range(n):
            ht, at = homes[i], aways[i]
            hg5, _, _, _ = _agg_t(hist_tempo[ht], short_w)
            ag5, _, _, _ = _agg_t(hist_tempo[at], short_w)
            hg15, ho15, hsh15, hsot15 = _agg_t(hist_tempo[ht], long_w)
            ag15, ao15, ash15, asot15 = _agg_t(hist_tempo[at], long_w)

            out["tempo_total_goals_5"][i] = 0.5 * (hg5 + ag5)
            out["tempo_total_goals_15"][i] = 0.5 * (hg15 + ag15)
            out["tempo_o25_rate_15"][i] = 0.5 * (ho15 + ao15)
            out["tempo_total_shots_15"][i] = 0.5 * (hsh15 + ash15)
            out["tempo_total_sot_15"][i] = 0.5 * (hsot15 + asot15)

            if results[i] in ("H", "D", "A") and np.isfinite(hg[i]) and np.isfinite(ag[i]):
                tg = float(hg[i] + ag[i])
                o25 = 1.0 if tg >= 3.0 else 0.0
                tsh = float((hs[i] if np.isfinite(hs[i]) else 12.5) + (as_[i] if np.isfinite(as_[i]) else 12.5))
                tsot = float((hst[i] if np.isfinite(hst[i]) else 4.2) + (ast[i] if np.isfinite(ast[i]) else 4.2))
                hist_tempo[ht].append((tg, o25, tsh, tsot))
                hist_tempo[at].append((tg, o25, tsh, tsot))

        # 2. Rolling Dixon-Coles Total-Goals engine (strictly pre-match)
        h_sxg = np.where(
            np.isfinite(hst) & np.isfinite(hs),
            0.27 * hst + 0.035 * np.maximum(hs - hst, 0.0) + 0.02 * np.nan_to_num(hc, nan=5.0),
            np.nan_to_num(hg, nan=1.4),
        )
        a_sxg = np.where(
            np.isfinite(ast) & np.isfinite(as_),
            0.27 * ast + 0.035 * np.maximum(as_ - ast, 0.0) + 0.02 * np.nan_to_num(ac, nan=4.5),
            np.nan_to_num(ag, nan=1.15),
        )

        has_result = np.isfinite(hg) & np.isfinite(ag) & dates.notna().to_numpy()
        date_ns = dates.astype("int64").to_numpy() // 86_400_000_000_000

        dc_goal: DixonColesModel | None = None
        dc_xg: DixonColesModel | None = None
        last_fit_day: int | None = None

        for i in range(n):
            cur_day = int(date_ns[i]) if pd.notna(dates.iloc[i]) else None
            if cur_day is None:
                continue

            if last_fit_day is None or (cur_day - last_fit_day) >= refit_days:
                hist_mask = has_result & (date_ns < cur_day)
                if int(hist_mask.sum()) >= min_hist:
                    days_ago = (cur_day - date_ns[hist_mask]).astype(np.float64)
                    recent_mask = hist_mask.copy()
                    recent_mask[hist_mask] = days_ago <= 1460.0
                    if int(recent_mask.sum()) >= min_hist:
                        hist_mask = recent_mask
                        days_ago = (cur_day - date_ns[hist_mask]).astype(np.float64)

                    dc_goal = DixonColesModel(xi=xi, l2_reg=l2_reg).fit(
                        homes[hist_mask], aways[hist_mask], hg[hist_mask], ag[hist_mask], days_ago, use_rho=True
                    )
                    dc_xg = DixonColesModel(xi=xi, l2_reg=l2_reg).fit(
                        homes[hist_mask], aways[hist_mask], h_sxg[hist_mask], a_sxg[hist_mask], days_ago, use_rho=False
                    )
                    last_fit_day = cur_day

            if dc_goal is not None and dc_xg is not None:
                gp, gtot = _dc_over25(dc_goal, homes[i], aways[i])
                xp, xtot = _dc_over25(dc_xg, homes[i], aways[i])
                out["dc_goal_p_o25"][i] = gp
                out["dc_goal_exp_total"][i] = gtot
                out["dc_xg_p_o25"][i] = xp
                out["dc_xg_exp_total"][i] = xtot
                out["dc_combo_p_o25"][i] = 0.5 * (gp + xp)

        return pd.DataFrame(out, index=df.index)
