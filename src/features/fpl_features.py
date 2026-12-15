"""Leak-free rolling FPL player-aggregated real xG, xA, ICT, and BPS feature builder (V5)."""

from __future__ import annotations

from collections import defaultdict, deque

import numpy as np
import pandas as pd

from src.features.base import BaseFeatureBuilder


class FplFeatureBuilder(BaseFeatureBuilder):
    """Computes strictly pre-match rolling real-xG, finishing luck, ICT, and BPS differentials."""

    name = "fpl"

    _FEATURE_COLS = [
        "fpl_xg_diff_5",
        "fpl_xg_diff_15",
        "fpl_xa_diff_15",
        "fpl_luck_diff_15",
        "fpl_ict_diff_5",
        "fpl_ict_diff_15",
        "fpl_bps_diff_15",
    ]

    @property
    def feature_columns(self) -> list[str]:
        return list(self._FEATURE_COLS)

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        short_w = int(self.config.get("short_window", 5))
        long_w = int(self.config.get("long_window", 15))

        # Per-team deque of (xg_diff, xa_diff, luck_diff, ict_diff, bps_diff)
        history: dict[str, deque[tuple[float, float, float, float, float]]] = defaultdict(
            lambda: deque(maxlen=long_w)
        )

        n = len(df)
        out = {col: np.zeros(n, dtype=np.float64) for col in self._FEATURE_COLS}

        homes = df["home_team"].astype(str).to_numpy()
        aways = df["away_team"].astype(str).to_numpy()
        results = df["result"].astype(str).to_numpy() if "result" in df.columns else [None] * n

        hg = pd.to_numeric(df.get("home_goals"), errors="coerce").to_numpy(dtype=np.float64)
        ag = pd.to_numeric(df.get("away_goals"), errors="coerce").to_numpy(dtype=np.float64)
        hst = pd.to_numeric(df.get("home_sot"), errors="coerce").to_numpy(dtype=np.float64)
        ast = pd.to_numeric(df.get("away_sot"), errors="coerce").to_numpy(dtype=np.float64)

        h_xg = pd.to_numeric(df.get("home_fpl_xg"), errors="coerce").to_numpy(dtype=np.float64)
        a_xg = pd.to_numeric(df.get("away_fpl_xg"), errors="coerce").to_numpy(dtype=np.float64)
        h_xa = pd.to_numeric(df.get("home_fpl_xa"), errors="coerce").to_numpy(dtype=np.float64)
        a_xa = pd.to_numeric(df.get("away_fpl_xa"), errors="coerce").to_numpy(dtype=np.float64)
        h_ict = pd.to_numeric(df.get("home_fpl_ict"), errors="coerce").to_numpy(dtype=np.float64)
        a_ict = pd.to_numeric(df.get("away_fpl_ict"), errors="coerce").to_numpy(dtype=np.float64)
        h_bps = pd.to_numeric(df.get("home_fpl_bps"), errors="coerce").to_numpy(dtype=np.float64)
        a_bps = pd.to_numeric(df.get("away_fpl_bps"), errors="coerce").to_numpy(dtype=np.float64)

        def _agg(hist: deque, w: int) -> tuple[float, float, float, float, float]:
            if not hist:
                return 0.0, 0.0, 0.0, 0.0, 0.0
            items = list(hist)[-w:]
            m = len(items)
            return (
                sum(x[0] for x in items) / m,
                sum(x[1] for x in items) / m,
                sum(x[2] for x in items) / m,
                sum(x[3] for x in items) / m,
                sum(x[4] for x in items) / m,
            )

        for i in range(n):
            h_team = homes[i]
            a_team = aways[i]

            h_xg5, _, _, h_ict5, _ = _agg(history[h_team], short_w)
            a_xg5, _, _, a_ict5, _ = _agg(history[a_team], short_w)
            h_xg15, h_xa15, h_lk15, h_ict15, h_bps15 = _agg(history[h_team], long_w)
            a_xg15, a_xa15, a_lk15, a_ict15, a_bps15 = _agg(history[a_team], long_w)

            out["fpl_xg_diff_5"][i] = h_xg5 - a_xg5
            out["fpl_xg_diff_15"][i] = h_xg15 - a_xg15
            out["fpl_xa_diff_15"][i] = h_xa15 - a_xa15
            out["fpl_luck_diff_15"][i] = h_lk15 - a_lk15
            out["fpl_ict_diff_5"][i] = h_ict5 - a_ict5
            out["fpl_ict_diff_15"][i] = h_ict15 - a_ict15
            out["fpl_bps_diff_15"][i] = h_bps15 - a_bps15

            # Post-match update
            if results[i] in ("H", "D", "A"):
                # Use real FPL xG when present, graceful fallback to SOT-based proxy for pre-22/23
                xg_h = h_xg[i] if np.isfinite(h_xg[i]) else (0.30 * hst[i] if np.isfinite(hst[i]) else 1.35)
                xg_a = a_xg[i] if np.isfinite(a_xg[i]) else (0.30 * ast[i] if np.isfinite(ast[i]) else 1.15)
                xa_h = h_xa[i] if np.isfinite(h_xa[i]) else 0.7 * xg_h
                xa_a = a_xa[i] if np.isfinite(a_xa[i]) else 0.7 * xg_a

                g_h = hg[i] if np.isfinite(hg[i]) else xg_h
                g_a = ag[i] if np.isfinite(ag[i]) else xg_a
                # Net finishing luck = (goals_diff - xG_diff)
                luck_h = (g_h - g_a) - (xg_h - xg_a)
                luck_a = -luck_h

                ict_d_h = (h_ict[i] - a_ict[i]) if (np.isfinite(h_ict[i]) and np.isfinite(a_ict[i])) else 0.0
                bps_d_h = (h_bps[i] - a_bps[i]) if (np.isfinite(h_bps[i]) and np.isfinite(a_bps[i])) else 0.0

                history[h_team].append((xg_h - xg_a, xa_h - xa_a, luck_h, ict_d_h, bps_d_h))
                history[a_team].append((xg_a - xg_h, xa_a - xa_h, luck_a, -ict_d_h, -bps_d_h))

        return pd.DataFrame(out, index=df.index)
