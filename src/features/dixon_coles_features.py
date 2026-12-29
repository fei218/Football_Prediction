"""Leak-free rolling Time-Decayed Dixon-Coles (Goals + Synthetic-xG) feature builder."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.features.base import BaseFeatureBuilder
from src.models.dixon_coles import DixonColesModel


class DixonColesFeatureBuilder(BaseFeatureBuilder):
    """Refits Goal-DC and Synthetic-xG-DC chronologically using only strictly past matches."""

    name = "dixon_coles"

    _FEATURE_COLS = [
        "dc_goal_p_h",
        "dc_goal_p_d",
        "dc_goal_p_a",
        "dc_goal_exp_gd",
        "dc_xg_p_h",
        "dc_xg_p_d",
        "dc_xg_p_a",
        "dc_xg_exp_gd",
        "dc_combo_p_h",
        "dc_combo_p_d",
        "dc_combo_p_a",
    ]

    @property
    def feature_columns(self) -> list[str]:
        return list(self._FEATURE_COLS)

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        xi = float(self.config.get("xi", 0.0018))
        l2_reg = float(self.config.get("l2_reg", 0.015))
        refit_days = int(self.config.get("refit_every_days", 14))
        min_hist = int(self.config.get("min_history_matches", 150))

        n = len(df)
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

        # Synthetic-xG proxy from box-score shot quality (calibrated to ~1.4 goals/team/match)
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
        # Optional V5 upgrade: override synthetic xG with real FPL Opta xG wherever available
        if bool(self.config.get("use_real_fpl_xg", False)) and "home_fpl_xg" in df.columns:
            h_real_xg = pd.to_numeric(df["home_fpl_xg"], errors="coerce").to_numpy(dtype=np.float64)
            a_real_xg = pd.to_numeric(df["away_fpl_xg"], errors="coerce").to_numpy(dtype=np.float64)
            h_sxg = np.where(np.isfinite(h_real_xg), h_real_xg, h_sxg)
            a_sxg = np.where(np.isfinite(a_real_xg), a_real_xg, a_sxg)

        # Default neutral EPL priors before enough history exists
        out = {
            "dc_goal_p_h": np.full(n, 0.44, dtype=np.float64),
            "dc_goal_p_d": np.full(n, 0.25, dtype=np.float64),
            "dc_goal_p_a": np.full(n, 0.31, dtype=np.float64),
            "dc_goal_exp_gd": np.full(n, 0.25, dtype=np.float64),
            "dc_xg_p_h": np.full(n, 0.44, dtype=np.float64),
            "dc_xg_p_d": np.full(n, 0.25, dtype=np.float64),
            "dc_xg_p_a": np.full(n, 0.31, dtype=np.float64),
            "dc_xg_exp_gd": np.full(n, 0.25, dtype=np.float64),
            "dc_combo_p_h": np.full(n, 0.44, dtype=np.float64),
            "dc_combo_p_d": np.full(n, 0.25, dtype=np.float64),
            "dc_combo_p_a": np.full(n, 0.31, dtype=np.float64),
            "ref_dc_lam": np.full(n, 1.48, dtype=np.float64),
            "ref_dc_mu": np.full(n, 1.22, dtype=np.float64),
        }

        has_result = np.isfinite(hg) & np.isfinite(ag) & dates.notna().to_numpy()
        date_ns = dates.astype("int64").to_numpy() // 86_400_000_000_000  # integer days

        dc_goal: DixonColesModel | None = None
        dc_xg: DixonColesModel | None = None
        last_fit_day: int | None = None

        for i in range(n):
            cur_day = int(date_ns[i]) if pd.notna(dates.iloc[i]) else None
            if cur_day is None:
                continue

            # Refit periodically using ONLY matches with strictly earlier dates (date < cur_day)
            if last_fit_day is None or (cur_day - last_fit_day) >= refit_days:
                hist_mask = has_result & (date_ns < cur_day)
                if int(hist_mask.sum()) >= min_hist:
                    days_ago = (cur_day - date_ns[hist_mask]).astype(np.float64)
                    # Keep last 4 years (~1460 days) for speed & relevance
                    recent_mask = hist_mask.copy()
                    recent_mask[hist_mask] = days_ago <= 1460.0
                    if int(recent_mask.sum()) >= min_hist:
                        hist_mask = recent_mask
                        days_ago = (cur_day - date_ns[hist_mask]).astype(np.float64)

                    dc_goal = DixonColesModel(xi=xi, l2_reg=l2_reg).fit(
                        homes[hist_mask],
                        aways[hist_mask],
                        hg[hist_mask],
                        ag[hist_mask],
                        days_ago,
                        use_rho=True,
                    )
                    dc_xg = DixonColesModel(xi=xi, l2_reg=l2_reg).fit(
                        homes[hist_mask],
                        aways[hist_mask],
                        h_sxg[hist_mask],
                        a_sxg[hist_mask],
                        days_ago,
                        use_rho=False,
                    )
                    last_fit_day = cur_day

            if dc_goal is not None and dc_xg is not None:
                gh, gd, ga, glam, gmu = dc_goal.predict_match(homes[i], aways[i])
                xh, xd, xa, xlam, xmu = dc_xg.predict_match(homes[i], aways[i])

                out["dc_goal_p_h"][i] = gh
                out["dc_goal_p_d"][i] = gd
                out["dc_goal_p_a"][i] = ga
                out["dc_goal_exp_gd"][i] = glam - gmu

                out["dc_xg_p_h"][i] = xh
                out["dc_xg_p_d"][i] = xd
                out["dc_xg_p_a"][i] = xa
                out["dc_xg_exp_gd"][i] = xlam - xmu

                # 50/50 blend of Goal-DC and Synthetic-xG-DC
                out["dc_combo_p_h"][i] = 0.5 * (gh + xh)
                out["dc_combo_p_d"][i] = 0.5 * (gd + xd)
                out["dc_combo_p_a"][i] = 0.5 * (ga + xa)
                out["ref_dc_lam"][i] = 0.5 * (glam + xlam)
                out["ref_dc_mu"][i] = 0.5 * (gmu + xmu)

        result_df = pd.DataFrame(out, index=df.index)
        result_df["ref_dc_combo_h"] = result_df["dc_combo_p_h"]
        result_df["ref_dc_combo_d"] = result_df["dc_combo_p_d"]
        result_df["ref_dc_combo_a"] = result_df["dc_combo_p_a"]
        return result_df
