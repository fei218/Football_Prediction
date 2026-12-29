"""V10 Opta-Style Season Supercomputer: 10,000x Vectorized Monte Carlo EPL Table Simulator."""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd

from src.config import resolve_path
from src.models.dixon_coles import DixonColesModel


class SeasonSupercomputer:
    """Simulates the remainder of the current EPL season 10,000 times using Dual Dixon-Coles."""

    def __init__(
        self,
        hist_df: pd.DataFrame,
        dc_goal: DixonColesModel | None = None,
        n_sims: int = 10000,
        seed: int = 2026,
    ) -> None:
        self.hist_df = hist_df.copy()
        self.n_sims = int(n_sims)
        self.seed = int(seed)
        self.dc_goal = dc_goal

    def _fit_dual_dc(self) -> tuple[DixonColesModel, DixonColesModel]:
        dates = pd.to_datetime(self.hist_df["date"])
        ref_day = dates.max()
        days_ago = (ref_day - dates).dt.days.to_numpy(dtype=np.float64)
        recent = days_ago <= 1460.0
        sub = self.hist_df.loc[recent]
        d_sub = days_ago[recent]

        dc_g = self.dc_goal
        if dc_g is None:
            dc_g = DixonColesModel(xi=0.0018, l2_reg=0.015).fit(
                sub["home_team"].to_numpy(),
                sub["away_team"].to_numpy(),
                sub["home_goals"].to_numpy(),
                sub["away_goals"].to_numpy(),
                d_sub,
                use_rho=True,
            )

        # Build Real-xG / Synthetic-xG targets identically to V5 feature pipeline
        hs = pd.to_numeric(sub.get("home_shots"), errors="coerce").to_numpy(dtype=np.float64)
        as_ = pd.to_numeric(sub.get("away_shots"), errors="coerce").to_numpy(dtype=np.float64)
        hst = pd.to_numeric(sub.get("home_sot"), errors="coerce").to_numpy(dtype=np.float64)
        ast = pd.to_numeric(sub.get("away_sot"), errors="coerce").to_numpy(dtype=np.float64)
        hc = pd.to_numeric(sub.get("home_corners"), errors="coerce").to_numpy(dtype=np.float64)
        ac = pd.to_numeric(sub.get("away_corners"), errors="coerce").to_numpy(dtype=np.float64)
        hg = pd.to_numeric(sub["home_goals"], errors="coerce").to_numpy(dtype=np.float64)
        ag = pd.to_numeric(sub["away_goals"], errors="coerce").to_numpy(dtype=np.float64)

        h_xg = np.where(
            np.isfinite(hst) & np.isfinite(hs),
            0.27 * hst + 0.035 * np.maximum(hs - hst, 0.0) + 0.02 * np.nan_to_num(hc, nan=5.0),
            np.nan_to_num(hg, nan=1.35),
        )
        a_xg = np.where(
            np.isfinite(ast) & np.isfinite(as_),
            0.27 * ast + 0.035 * np.maximum(as_ - ast, 0.0) + 0.02 * np.nan_to_num(ac, nan=4.5),
            np.nan_to_num(ag, nan=1.15),
        )
        if "home_fpl_xg" in sub.columns:
            h_real = pd.to_numeric(sub["home_fpl_xg"], errors="coerce").to_numpy(dtype=np.float64)
            a_real = pd.to_numeric(sub["away_fpl_xg"], errors="coerce").to_numpy(dtype=np.float64)
            h_xg = np.where(np.isfinite(h_real), h_real, h_xg)
            a_xg = np.where(np.isfinite(a_real), a_real, a_xg)

        dc_x = DixonColesModel(xi=0.0018, l2_reg=0.015).fit(
            sub["home_team"].to_numpy(),
            sub["away_team"].to_numpy(),
            h_xg,
            a_xg,
            d_sub,
            use_rho=False,
        )
        return dc_g, dc_x

    def simulate(
        self,
        club_meta: dict[str, tuple[str, str]],
        latest_elo: dict[str, float],
        history_path: str = "artifacts/v10_supercomputer/history.json",
    ) -> dict[str, Any]:
        latest_season = str(self.hist_df["season"].max())
        s_df = self.hist_df[self.hist_df["season"].astype(str) == latest_season].copy()
        teams = sorted(set(s_df["home_team"].astype(str)).union(set(s_df["away_team"].astype(str))))
        n_teams = len(teams)
        t2i = {t: idx for idx, t in enumerate(teams)}

        # 1. Exact current league table from played matches
        played_cnt = np.zeros(n_teams, dtype=np.int32)
        wins = np.zeros(n_teams, dtype=np.int32)
        draws = np.zeros(n_teams, dtype=np.int32)
        losses = np.zeros(n_teams, dtype=np.int32)
        gf = np.zeros(n_teams, dtype=np.int32)
        ga = np.zeros(n_teams, dtype=np.int32)
        pts = np.zeros(n_teams, dtype=np.int32)
        played_pairs: set[tuple[str, str]] = set()

        for _, r in s_df.iterrows():
            ht, at = str(r["home_team"]), str(r["away_team"])
            hi, ai = t2i[ht], t2i[at]
            hg, ag = int(r["home_goals"]), int(r["away_goals"])
            played_pairs.add((ht, at))
            played_cnt[hi] += 1
            played_cnt[ai] += 1
            gf[hi] += hg
            ga[hi] += ag
            gf[ai] += ag
            ga[ai] += hg
            if hg > ag:
                wins[hi] += 1
                losses[ai] += 1
                pts[hi] += 3
            elif hg < ag:
                wins[ai] += 1
                losses[hi] += 1
                pts[ai] += 3
            else:
                draws[hi] += 1
                draws[ai] += 1
                pts[hi] += 1
                pts[ai] += 1

        gd = gf - ga
        cur_order = np.argsort(-(pts * 1_000_000 + gd * 1_000 + gf))
        cur_rank_map = {int(ti): rank + 1 for rank, ti in enumerate(cur_order)}

        # 2. Exact remaining double round-robin fixtures (380 - played)
        rem_fixtures = [(h, a) for h in teams for a in teams if h != a and (h, a) not in played_pairs]
        n_rem = len(rem_fixtures)

        # Remaining opponent Elo difficulty per club
        rem_opp_elos: list[list[float]] = [[] for _ in range(n_teams)]
        for h, a in rem_fixtures:
            rem_opp_elos[t2i[h]].append(float(latest_elo.get(a, 1500.0)))
            rem_opp_elos[t2i[a]].append(float(latest_elo.get(h, 1500.0)))

        # 3. Dual Dixon-Coles expected goals for every remaining fixture
        dc_goal, dc_xg = self._fit_dual_dc()
        lams = np.zeros(n_rem, dtype=np.float64)
        mus = np.zeros(n_rem, dtype=np.float64)
        h_idx = np.zeros(n_rem, dtype=np.int32)
        a_idx = np.zeros(n_rem, dtype=np.int32)

        for k, (h, a) in enumerate(rem_fixtures):
            h_idx[k] = t2i[h]
            a_idx[k] = t2i[a]
            _, _, _, glam, gmu = dc_goal.predict_match(h, a)
            _, _, _, xlam, xmu = dc_xg.predict_match(h, a)
            lams[k] = max(0.15, 0.5 * (glam + xlam))
            mus[k] = max(0.15, 0.5 * (gmu + xmu))

        # 4. Vectorized 10,000x Monte Carlo season simulation
        rng = np.random.default_rng(self.seed)
        sim_pts = np.broadcast_to(pts, (self.n_sims, n_teams)).astype(np.int32).copy()
        sim_gf = np.broadcast_to(gf, (self.n_sims, n_teams)).astype(np.int32).copy()
        sim_ga = np.broadcast_to(ga, (self.n_sims, n_teams)).astype(np.int32).copy()

        if n_rem > 0:
            sim_hg = rng.poisson(lams, size=(self.n_sims, n_rem)).astype(np.int32)
            sim_ag = rng.poisson(mus, size=(self.n_sims, n_rem)).astype(np.int32)

            h_win = (sim_hg > sim_ag).astype(np.int32)
            a_win = (sim_ag > sim_hg).astype(np.int32)
            draw = (sim_hg == sim_ag).astype(np.int32)

            h_pts = 3 * h_win + draw
            a_pts = 3 * a_win + draw

            # Fast team aggregation via sparse indicator matrix (n_rem x n_teams)
            M_h = np.zeros((n_rem, n_teams), dtype=np.int32)
            M_a = np.zeros((n_rem, n_teams), dtype=np.int32)
            M_h[np.arange(n_rem), h_idx] = 1
            M_a[np.arange(n_rem), a_idx] = 1

            sim_pts += h_pts @ M_h + a_pts @ M_a
            sim_gf += sim_hg @ M_h + sim_ag @ M_a
            sim_ga += sim_ag @ M_h + sim_hg @ M_a

        sim_gd = sim_gf - sim_ga
        # Official EPL tiebreakers: Pts -> GD -> GF (+ tiny random tie-break for exact ties)
        tie_noise = rng.uniform(0.0, 0.01, size=(self.n_sims, n_teams))
        sort_key = sim_pts * 1_000_000.0 + sim_gd * 1_000.0 + sim_gf + tie_noise
        # order[s, rank] = team_idx finishing at `rank` (0 = 1st) in simulation `s`
        order = np.argsort(-sort_key, axis=1)

        pos_counts = np.zeros((n_teams, n_teams), dtype=np.int32)
        for pos in range(n_teams):
            np.add.at(pos_counts[:, pos], order[:, pos], 1)
        pos_probs = pos_counts / float(self.n_sims)

        xpts_mean = sim_pts.mean(axis=0)
        xpts_p10 = np.percentile(sim_pts, 10, axis=0)
        xpts_p90 = np.percentile(sim_pts, 90, axis=0)
        xgd_mean = sim_gd.mean(axis=0)

        rows = []
        for ti, name in enumerate(teams):
            code, color = club_meta.get(name, (name[:3].upper(), "#2e5cff"))
            pp = pos_probs[ti]
            rem_cnt = len(rem_opp_elos[ti])
            run_in = float(np.mean(rem_opp_elos[ti])) if rem_cnt > 0 else 1500.0
            rows.append(
                {
                    "name": name,
                    "code": code,
                    "color": color,
                    "current_rank": cur_rank_map[ti],
                    "played": int(played_cnt[ti]),
                    "w": int(wins[ti]),
                    "d": int(draws[ti]),
                    "l": int(losses[ti]),
                    "gf": int(gf[ti]),
                    "ga": int(ga[ti]),
                    "gd": int(gd[ti]),
                    "pts": int(pts[ti]),
                    "remaining": rem_cnt,
                    "run_in_elo": round(run_in, 1),
                    "xpts": round(float(xpts_mean[ti]), 1),
                    "xpts_p10": round(float(xpts_p10[ti]), 0),
                    "xpts_p90": round(float(xpts_p90[ti]), 0),
                    "xgd": round(float(xgd_mean[ti]), 1),
                    "p_title": round(float(pp[0]) * 100.0, 2),
                    "p_top4": round(float(pp[:4].sum()) * 100.0, 2),
                    "p_top5": round(float(pp[:5].sum()) * 100.0, 2),
                    "p_top7": round(float(pp[:7].sum()) * 100.0, 2),
                    "p_relegation": round(float(pp[-3:].sum()) * 100.0, 2),
                    "pos_probs": [round(float(x) * 100.0, 2) for x in pp],
                }
            )

        # Sort Supercomputer table by expected final points (xPts), then title%, then current pts
        rows.sort(key=lambda r: (-r["xpts"], -r["p_title"], -r["pts"]))
        for idx, r in enumerate(rows):
            r["sim_rank"] = idx + 1

        # Compute run-in difficulty rank (1 = hardest remaining schedule, 20 = easiest)
        diff_sorted = sorted(rows, key=lambda r: -r["run_in_elo"])
        for rank_i, r in enumerate(diff_sorted):
            r["run_in_rank"] = rank_i + 1

        mw_played = int(played_cnt.max()) if n_teams else 0
        season_label = f"20{latest_season[:2]}/{latest_season[2:]}"

        # Persist round-by-round snapshot for GW evolution tracking
        hist_file = resolve_path(history_path)
        history: list[dict[str, Any]] = []
        if hist_file.exists():
            try:
                history = json.loads(hist_file.read_text(encoding="utf-8"))
            except Exception:
                history = []

        snap = {
            "mw": mw_played,
            "date": str(pd.to_datetime(s_df["date"]).max())[:10],
            "title": {r["code"]: r["p_title"] for r in rows if r["p_title"] >= 1.0},
            "top4": {r["code"]: r["p_top4"] for r in rows[:8]},
            "relegation": {r["code"]: r["p_relegation"] for r in rows[-6:]},
        }
        history = [h for h in history if int(h.get("mw", -1)) != mw_played]
        history.append(snap)
        history.sort(key=lambda x: int(x["mw"]))
        try:
            hist_file.parent.mkdir(parents=True, exist_ok=True)
            hist_file.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

        # Auto-generate crisp headline takeaway
        fav = rows[0]
        runner = rows[1]
        releg_top = max(rows, key=lambda r: r["p_relegation"])
        summary = (
            f"基于 V5 双轨 Dixon-Coles 10,000 次蒙特卡洛推演（剩余 {n_rem} 场）："
            f"{fav['name']} 是当前最大夺冠热门（预期 {fav['xpts']} 分，夺冠 {fav['p_title']:.1f}%），"
            f"紧随其后的是 {runner['name']}（预期 {runner['xpts']} 分，夺冠 {runner['p_title']:.1f}%）；"
            f"保级区方面 {releg_top['name']} 降级风险最高（{releg_top['p_relegation']:.1f}%）。"
        )

        return {
            "season": season_label,
            "matchweek_played": mw_played,
            "matches_played": len(played_pairs),
            "matches_remaining": n_rem,
            "n_sims": self.n_sims,
            "summary": summary,
            "table": rows,
            "history": history,
        }
