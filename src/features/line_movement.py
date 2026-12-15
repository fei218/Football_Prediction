"""Opening-to-closing odds line movement (steam) feature builder for Track B (closing time)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.features.base import BaseFeatureBuilder
from src.features.market import devig_power


class LineMovementFeatureBuilder(BaseFeatureBuilder):
    """Computes opening-to-closing implied probability shifts (sharp late money signal)."""

    name = "line_movement"

    _FEATURE_COLS = [
        "steam_h",
        "steam_d",
        "steam_a",
        "steam_abs_max",
    ]

    @property
    def feature_columns(self) -> list[str]:
        return list(self._FEATURE_COLS)

    def _get_odds(self, df: pd.DataFrame, cols: list[str]) -> np.ndarray:
        arr = np.full((len(df), len(cols)), np.nan, dtype=np.float64)
        for j, c in enumerate(cols):
            if c in df.columns:
                arr[:, j] = pd.to_numeric(df[c], errors="coerce").to_numpy(dtype=np.float64)
        return arr

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        open_odds = self._get_odds(df, ["ps_h", "ps_d", "ps_a"])
        avg_odds = self._get_odds(df, ["avg_h", "avg_d", "avg_a"])
        close_odds = self._get_odds(df, ["psc_h", "psc_d", "psc_a"])

        p_open = devig_power(open_odds)
        p_avg = devig_power(avg_odds)
        p_open_eff = np.where(np.isfinite(p_open), p_open, p_avg)
        p_close = devig_power(close_odds)

        both_ok = np.all(np.isfinite(p_open_eff), axis=1) & np.all(np.isfinite(p_close), axis=1)
        steam = np.where(both_ok[:, None], p_close - p_open_eff, 0.0)
        steam_abs = np.max(np.abs(steam), axis=1)

        # Fallback closing ref: Pinnacle Closing -> Pinnacle Opening -> Market Avg
        p_close_ref = np.where(np.isfinite(p_close), p_close, p_open_eff)

        return pd.DataFrame(
            {
                "steam_h": steam[:, 0],
                "steam_d": steam[:, 1],
                "steam_a": steam[:, 2],
                "steam_abs_max": steam_abs,
                "ref_closing_power_h": p_close_ref[:, 0],
                "ref_closing_power_d": p_close_ref[:, 1],
                "ref_closing_power_a": p_close_ref[:, 2],
            },
            index=df.index,
        )
