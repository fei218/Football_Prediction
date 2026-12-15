"""Leak-free dynamic Elo rating feature builder for EPL teams."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from src.features.base import BaseFeatureBuilder


class EloFeatureBuilder(BaseFeatureBuilder):
    """Computes strictly pre-match Elo ratings with season mean-reversion and GD scaling."""

    name = "elo"

    _FEATURE_COLS = [
        "elo_home",
        "elo_away",
        "elo_diff",
        "elo_exp_home",
    ]

    @property
    def feature_columns(self) -> list[str]:
        return list(self._FEATURE_COLS)

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        base_rating = float(self.config.get("base_rating", 1500.0))
        promoted_rating = float(self.config.get("promoted_rating", 1420.0))
        k_factor = float(self.config.get("k_factor", 20.0))
        home_adv = float(self.config.get("home_advantage", 65.0))
        reversion = float(self.config.get("season_reversion", 0.25))

        ratings: dict[str, float] = {}
        prev_season: str | None = None

        n = len(df)
        elo_h_arr = np.empty(n, dtype=np.float64)
        elo_a_arr = np.empty(n, dtype=np.float64)
        elo_diff_arr = np.empty(n, dtype=np.float64)
        elo_exp_arr = np.empty(n, dtype=np.float64)

        seasons = df["season"].astype(str).to_numpy() if "season" in df.columns else [""] * n
        homes = df["home_team"].astype(str).to_numpy()
        aways = df["away_team"].astype(str).to_numpy()
        h_goals = pd.to_numeric(df.get("home_goals"), errors="coerce").to_numpy(dtype=np.float64)
        a_goals = pd.to_numeric(df.get("away_goals"), errors="coerce").to_numpy(dtype=np.float64)
        results = df["result"].astype(str).to_numpy() if "result" in df.columns else [None] * n

        for i in range(n):
            season = seasons[i]
            if prev_season is not None and season != prev_season:
                # Mean-revert all team ratings at the start of each new season
                for team in list(ratings.keys()):
                    ratings[team] = base_rating + (1.0 - reversion) * (ratings[team] - base_rating)
            prev_season = season

            h_team = homes[i]
            a_team = aways[i]
            # First season initializes everyone at base_rating; later new entrants start at promoted_rating
            init_r = base_rating if i < 20 else promoted_rating
            r_h = ratings.get(h_team, init_r)
            r_a = ratings.get(a_team, init_r)

            diff = (r_h + home_adv) - r_a
            exp_h = 1.0 / (1.0 + 10.0 ** (-diff / 400.0))

            # Record STRICTLY pre-match features
            elo_h_arr[i] = r_h
            elo_a_arr[i] = r_a
            elo_diff_arr[i] = diff
            elo_exp_arr[i] = exp_h

            # Post-match update (only when match has an observed result)
            res = results[i]
            if res in ("H", "D", "A"):
                actual_h = 1.0 if res == "H" else (0.5 if res == "D" else 0.0)
                gd = abs(h_goals[i] - a_goals[i]) if np.isfinite(h_goals[i]) and np.isfinite(a_goals[i]) else 1.0
                gd_mult = math.log(gd + 1.0) + 1.0
                delta = k_factor * gd_mult * (actual_h - exp_h)
                ratings[h_team] = r_h + delta
                ratings[a_team] = r_a - delta

        return pd.DataFrame(
            {
                "elo_home": elo_h_arr,
                "elo_away": elo_a_arr,
                "elo_diff": elo_diff_arr,
                "elo_exp_home": elo_exp_arr,
            },
            index=df.index,
        )
