"""Leak-free rolling team form, shot dominance (xG proxy), and rest-days features."""

from __future__ import annotations

from collections import defaultdict, deque

import numpy as np
import pandas as pd

from src.features.base import BaseFeatureBuilder


class TeamFormFeatureBuilder(BaseFeatureBuilder):
    """Computes strictly pre-match rolling performance and fixture-rest features."""

    name = "form"

    _FEATURE_COLS = [
        "form_pts_diff_5",
        "form_pts_diff_15",
        "form_gd_diff_5",
        "form_gd_diff_15",
        "form_sot_diff_5",
        "form_sot_diff_15",
        "form_shot_share_diff_15",
        "form_conversion_diff_15",
        "home_rest_days",
        "away_rest_days",
        "rest_days_diff",
    ]

    @property
    def feature_columns(self) -> list[str]:
        return list(self._FEATURE_COLS)

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        short_w = int(self.config.get("short_window", 5))
        long_w = int(self.config.get("long_window", 15))
        max_rest = float(self.config.get("max_rest_days", 14.0))

        # Per-team rolling history of dicts: pts, gd, sot_diff, shots_for, shots_against, gf, sot_for
        history: dict[str, deque[tuple[float, float, float, float, float, float, float]]] = defaultdict(
            lambda: deque(maxlen=long_w)
        )
        last_date: dict[str, pd.Timestamp] = {}

        n = len(df)
        out_cols = {col: np.zeros(n, dtype=np.float64) for col in self._FEATURE_COLS}

        dates = pd.to_datetime(df["date"], errors="coerce") if "date" in df.columns else pd.Series([pd.NaT] * n)
        homes = df["home_team"].astype(str).to_numpy()
        aways = df["away_team"].astype(str).to_numpy()
        h_goals = pd.to_numeric(df.get("home_goals"), errors="coerce").to_numpy(dtype=np.float64)
        a_goals = pd.to_numeric(df.get("away_goals"), errors="coerce").to_numpy(dtype=np.float64)
        h_shots = pd.to_numeric(df.get("home_shots"), errors="coerce").to_numpy(dtype=np.float64)
        a_shots = pd.to_numeric(df.get("away_shots"), errors="coerce").to_numpy(dtype=np.float64)
        h_sot = pd.to_numeric(df.get("home_sot"), errors="coerce").to_numpy(dtype=np.float64)
        a_sot = pd.to_numeric(df.get("away_sot"), errors="coerce").to_numpy(dtype=np.float64)
        results = df["result"].astype(str).to_numpy() if "result" in df.columns else [None] * n

        def _agg(hist: deque, window: int) -> tuple[float, float, float, float, float]:
            if not hist:
                return 1.35, 0.0, 0.0, 0.5, 0.30
            items = list(hist)[-window:]
            m = len(items)
            pts = sum(x[0] for x in items) / m
            gd = sum(x[1] for x in items) / m
            sot_d = sum(x[2] for x in items) / m
            sf = sum(x[3] for x in items)
            sa = sum(x[4] for x in items)
            shot_share = sf / (sf + sa) if (sf + sa) > 0 else 0.5
            gf = sum(x[5] for x in items)
            sotf = sum(x[6] for x in items)
            conv = gf / sotf if sotf > 0 else 0.30
            return pts, gd, sot_d, shot_share, conv

        for i in range(n):
            h_team = homes[i]
            a_team = aways[i]
            dt = dates.iloc[i]

            # 1. Pre-match rolling stats
            h_pts5, h_gd5, h_sot5, _, _ = _agg(history[h_team], short_w)
            a_pts5, a_gd5, a_sot5, _, _ = _agg(history[a_team], short_w)

            h_pts15, h_gd15, h_sot15, h_sh15, h_conv15 = _agg(history[h_team], long_w)
            a_pts15, a_gd15, a_sot15, a_sh15, a_conv15 = _agg(history[a_team], long_w)

            out_cols["form_pts_diff_5"][i] = h_pts5 - a_pts5
            out_cols["form_pts_diff_15"][i] = h_pts15 - a_pts15
            out_cols["form_gd_diff_5"][i] = h_gd5 - a_gd5
            out_cols["form_gd_diff_15"][i] = h_gd15 - a_gd15
            out_cols["form_sot_diff_5"][i] = h_sot5 - a_sot5
            out_cols["form_sot_diff_15"][i] = h_sot15 - a_sot15
            out_cols["form_shot_share_diff_15"][i] = h_sh15 - a_sh15
            out_cols["form_conversion_diff_15"][i] = h_conv15 - a_conv15

            # Rest days since last EPL match (capped at max_rest)
            h_rest = (
                min(max((dt - last_date[h_team]).days, 1), max_rest)
                if pd.notna(dt) and h_team in last_date
                else 7.0
            )
            a_rest = (
                min(max((dt - last_date[a_team]).days, 1), max_rest)
                if pd.notna(dt) and a_team in last_date
                else 7.0
            )
            out_cols["home_rest_days"][i] = h_rest
            out_cols["away_rest_days"][i] = a_rest
            out_cols["rest_days_diff"][i] = h_rest - a_rest

            # 2. Post-match update
            res = results[i]
            if res in ("H", "D", "A"):
                h_pts = 3.0 if res == "H" else (1.0 if res == "D" else 0.0)
                a_pts = 3.0 if res == "A" else (1.0 if res == "D" else 0.0)
                hg = h_goals[i] if np.isfinite(h_goals[i]) else 0.0
                ag = a_goals[i] if np.isfinite(a_goals[i]) else 0.0
                hs = h_shots[i] if np.isfinite(h_shots[i]) else 12.0
                as_ = a_shots[i] if np.isfinite(a_shots[i]) else 12.0
                hst = h_sot[i] if np.isfinite(h_sot[i]) else 4.0
                ast = a_sot[i] if np.isfinite(a_sot[i]) else 4.0

                history[h_team].append((h_pts, hg - ag, hst - ast, hs, as_, hg, hst))
                history[a_team].append((a_pts, ag - hg, ast - hst, as_, hs, ag, ast))
                if pd.notna(dt):
                    last_date[h_team] = dt
                    last_date[a_team] = dt

        return pd.DataFrame(out_cols, index=df.index)
