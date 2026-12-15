"""Betting market feature engineering (de-vigged probabilities, dispersion, O/U 2.5)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.features.base import BaseFeatureBuilder

EPS = 1e-6


def devig_multiplicative(odds: np.ndarray) -> np.ndarray:
    """Convert decimal odds (N, K) to probabilities via simple multiplicative normalization."""
    odds = np.asarray(odds, dtype=np.float64)
    valid = np.all(np.isfinite(odds) & (odds > 1.0), axis=1)
    probs = np.full_like(odds, np.nan, dtype=np.float64)
    if not np.any(valid):
        return probs
    inv = 1.0 / odds[valid]
    probs[valid] = inv / inv.sum(axis=1, keepdims=True)
    return probs


def devig_power(odds: np.ndarray, n_iter: int = 40) -> np.ndarray:
    """Convert decimal odds (N, K) to probabilities via Power Method.

    Finds k >= 1 per row such that sum((1 / odds_i) ** k) == 1.
    Corrects favorite-longshot bias by shrinking longshot probabilities faster.
    """
    odds = np.asarray(odds, dtype=np.float64)
    valid = np.all(np.isfinite(odds) & (odds > 1.0), axis=1)
    probs = np.full_like(odds, np.nan, dtype=np.float64)
    if not np.any(valid):
        return probs

    inv = 1.0 / odds[valid]
    sums = inv.sum(axis=1)

    # If overround <= 0 (rare arbitrage row), fall back to multiplicative
    low = np.ones(inv.shape[0], dtype=np.float64)
    high = np.full(inv.shape[0], 5.0, dtype=np.float64)

    for _ in range(n_iter):
        mid = 0.5 * (low + high)
        val = np.power(inv, mid[:, None]).sum(axis=1)
        too_high = val > 1.0
        low = np.where(too_high, mid, low)
        high = np.where(too_high, high, mid)

    k = 0.5 * (low + high)
    powered = np.power(inv, k[:, None])
    # Re-normalize defensively for numerical precision or arb rows
    powered = np.where(
        (sums > 1.0)[:, None],
        powered / powered.sum(axis=1, keepdims=True),
        inv / sums[:, None],
    )
    probs[valid] = powered
    return probs


def _safe_logit(p: np.ndarray) -> np.ndarray:
    p_clip = np.clip(p, EPS, 1.0 - EPS)
    return np.log(p_clip / (1.0 - p_clip))


class MarketFeatureBuilder(BaseFeatureBuilder):
    """Builds pre-match features purely from betting market odds."""

    name = "market"

    _FEATURE_COLS = [
        "mkt_p_h",
        "mkt_p_d",
        "mkt_p_a",
        "mkt_logit_h",
        "mkt_logit_d",
        "mkt_logit_a",
        "avg_p_h",
        "avg_p_d",
        "avg_p_a",
        "sharp_minus_avg_h",
        "sharp_minus_avg_d",
        "sharp_minus_avg_a",
        "mkt_overround",
        "mkt_entropy",
        "mkt_fav_prob",
        "mkt_home_away_diff",
        "disp_h",
        "disp_d",
        "disp_a",
        "mkt_p_over25",
        "ah_line",
        "ah_p_home",
        "ah_implied_margin",
    ]

    @property
    def feature_columns(self) -> list[str]:
        return list(self._FEATURE_COLS)

    def _get_odds_matrix(self, df: pd.DataFrame, cols: list[str]) -> np.ndarray:
        arr = np.full((len(df), len(cols)), np.nan, dtype=np.float64)
        for j, col in enumerate(cols):
            if col in df.columns:
                arr[:, j] = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=np.float64)
        return arr

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        ps_odds = self._get_odds_matrix(df, ["ps_h", "ps_d", "ps_a"])
        avg_odds = self._get_odds_matrix(df, ["avg_h", "avg_d", "avg_a"])
        max_odds = self._get_odds_matrix(df, ["max_h", "max_d", "max_a"])
        ou_odds = self._get_odds_matrix(df, ["avg_over25", "avg_under25"])
        ah_odds = self._get_odds_matrix(df, ["ah_h", "ah_a"])
        ah_line_raw = (
            pd.to_numeric(df["ah_line"], errors="coerce").to_numpy(dtype=np.float64)
            if "ah_line" in df.columns
            else np.full(len(df), np.nan, dtype=np.float64)
        )

        # Reference de-vigged probabilities for baselines & features
        ps_pow = devig_power(ps_odds)
        ps_mult = devig_multiplicative(ps_odds)
        avg_pow = devig_power(avg_odds)
        avg_mult = devig_multiplicative(avg_odds)

        # Fallback logic: Pinnacle -> Market Avg (and vice versa)
        pinnacle_power = np.where(np.isfinite(ps_pow), ps_pow, avg_pow)
        pinnacle_mult = np.where(np.isfinite(ps_mult), ps_mult, avg_mult)
        market_avg_power = np.where(np.isfinite(avg_pow), avg_pow, ps_pow)

        primary_source = self.config.get("primary_bookmaker", "pinnacle")
        devig_method = self.config.get("devig_method", "power")
        if primary_source == "pinnacle":
            primary = pinnacle_power if devig_method == "power" else pinnacle_mult
        else:
            primary = market_avg_power if devig_method == "power" else np.where(
                np.isfinite(avg_mult), avg_mult, ps_mult
            )

        # Sharp vs consensus divergence (0 when either side missing)
        both_valid = np.all(np.isfinite(ps_pow), axis=1) & np.all(np.isfinite(avg_pow), axis=1)
        sharp_diff = np.where(both_valid[:, None], ps_pow - avg_pow, 0.0)

        # Market overround from avg_odds (fallback to ps_odds)
        eff_odds = np.where(np.isfinite(avg_odds), avg_odds, ps_odds)
        overround = np.where(
            np.all(np.isfinite(eff_odds) & (eff_odds > 1.0), axis=1),
            (1.0 / np.where(eff_odds > 1.0, eff_odds, np.nan)).sum(axis=1) - 1.0,
            0.05,
        )

        # Entropy & favorite strength
        p_clip = np.clip(primary, EPS, 1.0)
        entropy = -(p_clip * np.log(p_clip)).sum(axis=1)
        fav_prob = primary.max(axis=1)
        home_away_diff = primary[:, 0] - primary[:, 2]

        # Dispersion across bookmakers: (Max - Avg) / Avg
        disp_valid = np.isfinite(max_odds) & np.isfinite(avg_odds) & (avg_odds > 1.0)
        disp = np.where(disp_valid, (max_odds - avg_odds) / np.where(avg_odds > 1.0, avg_odds, 1.0), 0.0)
        disp = np.clip(disp, 0.0, 0.5)

        # Over 2.5 goals implied probability (fallback to league average ~0.52)
        ou_probs = devig_power(ou_odds)
        p_over25 = np.where(np.isfinite(ou_probs[:, 0]), ou_probs[:, 0], 0.52)

        # Asian Handicap pre-match features
        ah_probs = devig_power(ah_odds)
        ah_p_home = np.where(np.isfinite(ah_probs[:, 0]), ah_probs[:, 0], 0.5)
        ah_line = np.where(np.isfinite(ah_line_raw), ah_line_raw, 0.0)
        # Negative ah_line means Home is favored (e.g., -0.75 => Home expected to win by ~0.75 goals)
        ah_implied_margin = -ah_line + 0.5 * (ah_p_home - 0.5)

        logits = _safe_logit(primary)

        out = pd.DataFrame(
            {
                # Model features
                "mkt_p_h": primary[:, 0],
                "mkt_p_d": primary[:, 1],
                "mkt_p_a": primary[:, 2],
                "mkt_logit_h": logits[:, 0],
                "mkt_logit_d": logits[:, 1],
                "mkt_logit_a": logits[:, 2],
                "avg_p_h": market_avg_power[:, 0],
                "avg_p_d": market_avg_power[:, 1],
                "avg_p_a": market_avg_power[:, 2],
                "sharp_minus_avg_h": sharp_diff[:, 0],
                "sharp_minus_avg_d": sharp_diff[:, 1],
                "sharp_minus_avg_a": sharp_diff[:, 2],
                "mkt_overround": overround,
                "mkt_entropy": entropy,
                "mkt_fav_prob": fav_prob,
                "mkt_home_away_diff": home_away_diff,
                "disp_h": disp[:, 0],
                "disp_d": disp[:, 1],
                "disp_a": disp[:, 2],
                "mkt_p_over25": p_over25,
                "ah_line": ah_line,
                "ah_p_home": ah_p_home,
                "ah_implied_margin": ah_implied_margin,
                # Reference probabilities for MarketBaselineModel
                "ref_pinnacle_power_h": pinnacle_power[:, 0],
                "ref_pinnacle_power_d": pinnacle_power[:, 1],
                "ref_pinnacle_power_a": pinnacle_power[:, 2],
                "ref_pinnacle_mult_h": pinnacle_mult[:, 0],
                "ref_pinnacle_mult_d": pinnacle_mult[:, 1],
                "ref_pinnacle_mult_a": pinnacle_mult[:, 2],
                "ref_avg_power_h": market_avg_power[:, 0],
                "ref_avg_power_d": market_avg_power[:, 1],
                "ref_avg_power_a": market_avg_power[:, 2],
            },
            index=df.index,
        )
        return out
