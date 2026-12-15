"""Leak-free match context, schedule fatigue, venue-specific form, and motivation features."""

from __future__ import annotations

from collections import defaultdict, deque

import numpy as np
import pandas as pd

from src.features.base import BaseFeatureBuilder


class ContextFatigueFeatureBuilder(BaseFeatureBuilder):
    """Computes strictly pre-match schedule congestion, European fatigue proxy,
    venue-specific home/away form, streaks, promoted-club flags, and late-season motivation.
    """

    name = "context_fatigue"

    _FEATURE_COLS = [
        "games_14d_diff",
        "games_28d_diff",
        "short_turnaround_diff",
        "euro_fatigue_diff",
        "venue_ppg_diff_8",
        "venue_gd_diff_8",
        "win_streak_diff",
        "loss_streak_diff",
        "rank_diff",
        "motivation_diff",
        "promoted_early_diff",
        "season_progress",
    ]

    @property
    def feature_columns(self) -> list[str]:
        return list(self._FEATURE_COLS)

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        n = len(df)
        out = {col: np.zeros(n, dtype=np.float64) for col in self._FEATURE_COLS}

        seasons = df["season"].astype(str).to_numpy()
        dates = pd.to_datetime(df["date"], errors="coerce")
        homes = df["home_team"].astype(str).to_numpy()
        aways = df["away_team"].astype(str).to_numpy()
        hg = pd.to_numeric(df.get("home_goals"), errors="coerce").to_numpy(dtype=np.float64)
        ag = pd.to_numeric(df.get("away_goals"), errors="coerce").to_numpy(dtype=np.float64)
        results = df["result"].astype(str).to_numpy() if "result" in df.columns else [None] * n

        # Per-team match date history (for 14d / 28d congestion and <=3d short turnaround)
        match_dates: dict[str, list[pd.Timestamp]] = defaultdict(list)

        # Venue-specific rolling histories (last 8 home games / last 8 away games)
        home_venue_hist: dict[str, deque[tuple[float, float]]] = defaultdict(lambda: deque(maxlen=8))
        away_venue_hist: dict[str, deque[tuple[float, float]]] = defaultdict(lambda: deque(maxlen=8))

        # Streaks
        win_streak: dict[str, int] = defaultdict(int)
        loss_streak: dict[str, int] = defaultdict(int)

        # Current season league table: team -> [pts, gd, mp]
        table: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0])
        prev_season: str | None = None
        prev_season_teams: set[str] = set()
        euro_teams: set[str] = set()  # Top 7 from previous season (UEFA competition proxy)
        promoted_teams: set[str] = set()

        def _venue_avg(q: deque, default_ppg: float) -> tuple[float, float]:
            if not q:
                return default_ppg, 0.0
            m = len(q)
            return sum(x[0] for x in q) / m, sum(x[1] for x in q) / m

        def _compute_ranks() -> tuple[dict[str, int], dict[str, float]]:
            # Sort teams by (pts, gd) descending
            ordered = sorted(table.items(), key=lambda kv: (kv[1][0], kv[1][1]), reverse=True)
            ranks = {team: idx + 1 for idx, (team, _) in enumerate(ordered)}
            pts_map = {team: vals[0] for team, vals in ordered}
            return ranks, pts_map

        def _motivation_score(team: str, ranks: dict[str, int], pts_map: dict[str, float]) -> float:
            mp = table[team][2]
            if mp < 26 or len(ranks) < 18:
                return 0.0
            ordered_pts = sorted(pts_map.values(), reverse=True)
            p_1st = ordered_pts[0]
            p_4th = ordered_pts[3]
            p_6th = ordered_pts[5]
            p_18th = ordered_pts[17]
            p_team = pts_map.get(team, 0.0)
            rank = ranks.get(team, 10)

            # High motivation: fighting for title, top-4, or avoiding relegation
            if (p_1st - p_team) <= 6 or abs(p_team - p_4th) <= 5 or abs(p_team - p_18th) <= 6 or rank >= 17:
                return 1.0
            # "On the beach": safe mid-table late in season with nothing to play for
            if mp >= 28 and 9 <= rank <= 14 and (p_team - p_18th) >= 9 and (p_6th - p_team) >= 8:
                return -1.0
            return 0.0

        for i in range(n):
            season = seasons[i]
            dt = dates.iloc[i]
            ht, at = homes[i], aways[i]

            if prev_season is not None and season != prev_season:
                # Determine Top 7 (European qualifiers) & team set from finished season
                ordered_prev = sorted(table.items(), key=lambda kv: (kv[1][0], kv[1][1]), reverse=True)
                euro_teams = {t for t, _ in ordered_prev[:7]}
                prev_season_teams = {t for t, _ in ordered_prev}
                promoted_teams = set()
                table = defaultdict(lambda: [0.0, 0.0, 0.0])
            prev_season = season

            if prev_season_teams:
                if ht not in prev_season_teams:
                    promoted_teams.add(ht)
                if at not in prev_season_teams:
                    promoted_teams.add(at)

            # 1. Schedule congestion & short turnaround (<= 3 days)
            if pd.notna(dt):
                h_14 = sum(1 for d in match_dates[ht][-8:] if 0 < (dt - d).days <= 14)
                a_14 = sum(1 for d in match_dates[at][-8:] if 0 < (dt - d).days <= 14)
                h_28 = sum(1 for d in match_dates[ht][-12:] if 0 < (dt - d).days <= 28)
                a_28 = sum(1 for d in match_dates[at][-12:] if 0 < (dt - d).days <= 28)
                h_short = 1.0 if (match_dates[ht] and 0 < (dt - match_dates[ht][-1]).days <= 3) else 0.0
                a_short = 1.0 if (match_dates[at] and 0 < (dt - match_dates[at][-1]).days <= 3) else 0.0

                # European calendar fatigue proxy (Sep-Nov & Feb-Apr midweek UEFA rounds)
                in_uefa_month = dt.month in (9, 10, 11, 2, 3, 4)
                h_euro = 1.0 if (in_uefa_month and ht in euro_teams) else 0.0
                a_euro = 1.0 if (in_uefa_month and at in euro_teams) else 0.0
            else:
                h_14 = a_14 = h_28 = a_28 = 0
                h_short = a_short = h_euro = a_euro = 0.0

            out["games_14d_diff"][i] = float(h_14 - a_14)
            out["games_28d_diff"][i] = float(h_28 - a_28)
            out["short_turnaround_diff"][i] = h_short - a_short
            out["euro_fatigue_diff"][i] = h_euro - a_euro

            # 2. Venue-specific Home/Away form
            h_vppg, h_vgd = _venue_avg(home_venue_hist[ht], default_ppg=1.55)
            a_vppg, a_vgd = _venue_avg(away_venue_hist[at], default_ppg=1.15)
            out["venue_ppg_diff_8"][i] = h_vppg - a_vppg
            out["venue_gd_diff_8"][i] = h_vgd - a_vgd

            # 3. Streaks
            out["win_streak_diff"][i] = float(min(win_streak[ht], 6) - min(win_streak[at], 6))
            out["loss_streak_diff"][i] = float(min(loss_streak[ht], 6) - min(loss_streak[at], 6))

            # 4. League table rank & late-season motivation
            ranks, pts_map = _compute_ranks()
            h_rank = ranks.get(ht, 10)
            a_rank = ranks.get(at, 10)
            out["rank_diff"][i] = float(a_rank - h_rank)
            out["motivation_diff"][i] = _motivation_score(ht, ranks, pts_map) - _motivation_score(at, ranks, pts_map)

            mp_avg = 0.5 * (table[ht][2] + table[at][2])
            out["season_progress"][i] = min(mp_avg / 38.0, 1.0)

            # 5. Promoted team early-season indicator (first 10 matches)
            h_prom = 1.0 if (ht in promoted_teams and table[ht][2] < 10) else 0.0
            a_prom = 1.0 if (at in promoted_teams and table[at][2] < 10) else 0.0
            out["promoted_early_diff"][i] = h_prom - a_prom

            # --- Post-match updates ---
            res = results[i]
            if res in ("H", "D", "A"):
                h_pts = 3.0 if res == "H" else (1.0 if res == "D" else 0.0)
                a_pts = 3.0 if res == "A" else (1.0 if res == "D" else 0.0)
                gd_h = float(hg[i] - ag[i]) if (np.isfinite(hg[i]) and np.isfinite(ag[i])) else 0.0

                table[ht][0] += h_pts
                table[ht][1] += gd_h
                table[ht][2] += 1.0
                table[at][0] += a_pts
                table[at][1] -= gd_h
                table[at][2] += 1.0

                home_venue_hist[ht].append((h_pts, gd_h))
                away_venue_hist[at].append((a_pts, -gd_h))

                if res == "H":
                    win_streak[ht] += 1
                    loss_streak[ht] = 0
                    win_streak[at] = 0
                    loss_streak[at] += 1
                elif res == "A":
                    win_streak[at] += 1
                    loss_streak[at] = 0
                    win_streak[ht] = 0
                    loss_streak[ht] += 1
                else:
                    win_streak[ht] = 0
                    loss_streak[ht] = 0
                    win_streak[at] = 0
                    loss_streak[at] = 0

                if pd.notna(dt):
                    match_dates[ht].append(dt)
                    match_dates[at].append(dt)

        return pd.DataFrame(out, index=df.index)
