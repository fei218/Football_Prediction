"""FM-inspired Single-Club Tactical Data Hub engine (20+ rich metrics & percentiles per EPL club)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def _pct_ranks(series: pd.Series, ascending: bool = True) -> dict[str, int]:
    """Convert team metric series to 5..99 league percentile integers."""
    ranks = series.rank(pct=True, ascending=ascending, method="average")
    return {team: int(round(5 + 94 * float(val))) for team, val in ranks.items()}


def _league_ranks(series: pd.Series, higher_is_better: bool = True) -> dict[str, int]:
    """Convert team metric series to 1..20 league rank integers (#1 = best)."""
    ranks = series.rank(ascending=not higher_is_better, method="min")
    return {team: int(val) for team, val in ranks.items()}


def _classify_fm_archetype(p: dict[str, int]) -> dict[str, Any]:
    att, fin, cre, dfn, ctl, prs = (
        p["attack"],
        p["finishing"],
        p["creation"],
        p["defense"],
        p["control"],
        p["pressing"],
    )

    if ctl >= 70 and cre >= 68 and dfn >= 58 and prs < 65:
        style, en = "控球压制", "Control Possession"
    elif att >= 65 and ctl >= 65 and prs >= 62:
        style, en = "高位逼抢", "Gegenpress"
    elif fin >= 65 and dfn >= 55 and ctl <= 55:
        style, en = "高效防反", "Fluid Counter-Attack"
    elif ctl >= 65 and att >= 60 and cre < 68:
        style, en = "边路强攻", "Wing Play"
    elif att >= 62 and dfn <= 42:
        style, en = "纵深对攻", "Vertical Attack"
    elif dfn >= 62 and ctl <= 45:
        style, en = "铁桶防反", "Low Block"
    elif prs >= 72 and att < 55:
        style, en = "硬朗绞杀", "Direct Physical"
    else:
        style, en = "均衡务实", "Balanced Pragmatic"

    if att >= 75 and ctl >= 70:
        mentality = "进攻型 (Attacking)"
    elif (att + ctl) / 2 >= 60:
        mentality = "积极型 (Positive)"
    elif dfn >= 60 and ctl <= 45:
        mentality = "谨慎型 (Cautious)"
    else:
        mentality = "均衡型 (Balanced)"

    axis_labels = {
        "attack": "进攻火力",
        "finishing": "终结效率",
        "creation": "组织创造",
        "defense": "防守稳固",
        "control": "边路压制",
        "pressing": "逼抢对抗",
    }
    ordered = sorted(p.items(), key=lambda kv: kv[1], reverse=True)
    strengths = [f"{axis_labels[k]} {v}%" for k, v in ordered[:2]]
    weakness = f"{axis_labels[ordered[-1][0]]} {ordered[-1][1]}%"

    return {
        "style": style,
        "style_en": en,
        "mentality": mentality,
        "strengths": strengths,
        "weakness": weakness,
    }


class FMTacticalAnalyzer:
    """Computes rich single-club FM Data Hub metrics across all 20 current EPL teams."""

    AXES = [
        {"key": "attack", "label": "进攻火力"},
        {"key": "finishing", "label": "终结效率"},
        {"key": "creation", "label": "组织创造"},
        {"key": "defense", "label": "防守稳固"},
        {"key": "control", "label": "边路压制"},
        {"key": "pressing", "label": "逼抢对抗"},
    ]

    def __init__(self, hist_df: pd.DataFrame) -> None:
        latest_season = str(hist_df["season"].max())
        self.season = latest_season
        s_df = hist_df[hist_df["season"].astype(str) == latest_season].copy()
        self.profiles: dict[str, dict[str, Any]] = self._compute_team_profiles(s_df)

    def _compute_team_profiles(self, df: pd.DataFrame) -> dict[str, dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for _, r in df.iterrows():
            hg = float(r["home_goals"]) if pd.notna(r["home_goals"]) else 0.0
            ag = float(r["away_goals"]) if pd.notna(r["away_goals"]) else 0.0
            ht_hg = float(r["ht_home_goals"]) if pd.notna(r.get("ht_home_goals")) else 0.45 * hg
            ht_ag = float(r["ht_away_goals"]) if pd.notna(r.get("ht_away_goals")) else 0.45 * ag
            hs = float(r["home_shots"]) if pd.notna(r.get("home_shots")) else 12.0
            as_ = float(r["away_shots"]) if pd.notna(r.get("away_shots")) else 11.0
            hst = float(r["home_sot"]) if pd.notna(r.get("home_sot")) else 4.0
            ast = float(r["away_sot"]) if pd.notna(r.get("away_sot")) else 3.5
            hc = float(r["home_corners"]) if pd.notna(r.get("home_corners")) else 5.0
            ac = float(r["away_corners"]) if pd.notna(r.get("away_corners")) else 4.5
            hf = float(r["home_fouls"]) if pd.notna(r.get("home_fouls")) else 10.5
            af = float(r["away_fouls"]) if pd.notna(r.get("away_fouls")) else 10.5
            hy = float(r["home_yellow"]) if pd.notna(r.get("home_yellow")) else 1.8
            ay = float(r["away_yellow"]) if pd.notna(r.get("away_yellow")) else 1.8

            h_xg = float(r["home_fpl_xg"]) if pd.notna(r.get("home_fpl_xg")) else (0.27 * hst + 0.035 * max(hs - hst, 0.0))
            a_xg = float(r["away_fpl_xg"]) if pd.notna(r.get("away_fpl_xg")) else (0.27 * ast + 0.035 * max(as_ - ast, 0.0))
            h_xa = float(r["home_fpl_xa"]) if pd.notna(r.get("home_fpl_xa")) else 0.7 * h_xg
            a_xa = float(r["away_fpl_xa"]) if pd.notna(r.get("away_fpl_xa")) else 0.7 * a_xg
            h_cre = float(r["home_fpl_creativity"]) if pd.notna(r.get("home_fpl_creativity")) else (hs * 12.0)
            a_cre = float(r["away_fpl_creativity"]) if pd.notna(r.get("away_fpl_creativity")) else (as_ * 12.0)
            h_thr = float(r["home_fpl_threat"]) if pd.notna(r.get("home_fpl_threat")) else (hst * 32.0)
            a_thr = float(r["away_fpl_threat"]) if pd.notna(r.get("away_fpl_threat")) else (ast * 32.0)

            res = str(r["result"])
            h_pts = 3.0 if res == "H" else (1.0 if res == "D" else 0.0)
            a_pts = 3.0 if res == "A" else (1.0 if res == "D" else 0.0)
            tot_shots = max(hs + as_, 1.0)
            tot_corners = max(hc + ac, 1.0)

            rows.append(
                {
                    "team": str(r["home_team"]),
                    "venue": "H",
                    "pts": h_pts,
                    "win": 1.0 if res == "H" else 0.0,
                    "draw": 1.0 if res == "D" else 0.0,
                    "loss": 1.0 if res == "A" else 0.0,
                    "gf": hg,
                    "ga": ag,
                    "ht_gf": ht_hg,
                    "clean_sheet": 1.0 if ag == 0 else 0.0,
                    "xg_for": h_xg,
                    "xg_against": a_xg,
                    "xa_for": h_xa,
                    "creativity": h_cre,
                    "threat": h_thr,
                    "shots_for": hs,
                    "shots_against": as_,
                    "sot_for": hst,
                    "sot_against": ast,
                    "shot_share": hs / tot_shots,
                    "corners_for": hc,
                    "corner_share": hc / tot_corners,
                    "fouls_for": hf,
                    "yellow_for": hy,
                    "total_goals": hg + ag,
                }
            )
            rows.append(
                {
                    "team": str(r["away_team"]),
                    "venue": "A",
                    "pts": a_pts,
                    "win": 1.0 if res == "A" else 0.0,
                    "draw": 1.0 if res == "D" else 0.0,
                    "loss": 1.0 if res == "H" else 0.0,
                    "gf": ag,
                    "ga": hg,
                    "ht_gf": ht_ag,
                    "clean_sheet": 1.0 if hg == 0 else 0.0,
                    "xg_for": a_xg,
                    "xg_against": h_xg,
                    "xa_for": a_xa,
                    "creativity": a_cre,
                    "threat": a_thr,
                    "shots_for": as_,
                    "shots_against": hs,
                    "sot_for": ast,
                    "sot_against": hst,
                    "shot_share": as_ / tot_shots,
                    "corners_for": ac,
                    "corner_share": ac / tot_corners,
                    "fouls_for": af,
                    "yellow_for": ay,
                    "total_goals": hg + ag,
                }
            )

        raw = pd.DataFrame(rows)
        tdf = raw.groupby("team").mean(numeric_only=True)
        counts = raw.groupby("team")[["win", "draw", "loss", "pts"]].sum()
        home_df = raw[raw["venue"] == "H"].groupby("team").mean(numeric_only=True)
        away_df = raw[raw["venue"] == "A"].groupby("team").mean(numeric_only=True)

        tdf["finishing_delta"] = tdf["gf"] - tdf["xg_for"]
        tdf["conv_rate"] = tdf["gf"] / tdf["shots_for"].clip(lower=1.0)
        tdf["sot_acc"] = tdf["sot_for"] / tdf["shots_for"].clip(lower=1.0)
        tdf["ht_goal_share"] = tdf["ht_gf"] / tdf["gf"].clip(lower=0.1)

        def _z(s: pd.Series) -> pd.Series:
            std = float(s.std())
            return (s - s.mean()) / (std if std > 1e-6 else 1.0)

        # 6-Axis Radar Composite Percentiles
        radar_pcts = {
            "attack": _pct_ranks(0.65 * _z(tdf["xg_for"]) + 0.35 * _z(tdf["sot_for"]), True),
            "finishing": _pct_ranks(0.60 * _z(tdf["finishing_delta"]) + 0.40 * _z(tdf["conv_rate"]), True),
            "creation": _pct_ranks(0.55 * _z(tdf["creativity"]) + 0.45 * _z(tdf["xa_for"]), True),
            "defense": _pct_ranks(-(0.65 * _z(tdf["xg_against"]) + 0.35 * _z(tdf["sot_against"])), True),
            "control": _pct_ranks(0.60 * _z(tdf["shot_share"]) + 0.40 * _z(tdf["corners_for"]), True),
            "pressing": _pct_ranks(0.65 * _z(tdf["fouls_for"]) + 0.35 * _z(tdf["yellow_for"]), True),
        }

        # Individual metric percentiles & exact 1..20 league ranks for FM Data Hub bars
        metric_specs = {
            "gf": True,
            "xg_for": True,
            "finishing_delta": True,
            "shots_for": True,
            "sot_for": True,
            "sot_acc": True,
            "conv_rate": True,
            "shot_share": True,
            "xa_for": True,
            "creativity": True,
            "threat": True,
            "corners_for": True,
            "corner_share": True,
            "ga": False,  # lower is better (#1 = fewest conceded)
            "xg_against": False,
            "sot_against": False,
            "clean_sheet": True,
            "total_goals": True,
            "ht_goal_share": True,
            "fouls_for": True,
            "yellow_for": True,
        }
        m_pct = {k: _pct_ranks(tdf[k], ascending=hib) for k, hib in metric_specs.items()}
        m_rank = {k: _league_ranks(tdf[k], higher_is_better=hib) for k, hib in metric_specs.items()}

        profiles: dict[str, dict[str, Any]] = {}
        for team, row in tdf.iterrows():
            p_vec = {k: radar_pcts[k][team] for k in radar_pcts}
            c = counts.loc[team]
            h_row = home_df.loc[team] if team in home_df.index else row
            a_row = away_df.loc[team] if team in away_df.index else row

            profiles[team] = {
                "record": {
                    "w": int(c["win"]),
                    "d": int(c["draw"]),
                    "l": int(c["loss"]),
                    "pts": int(c["pts"]),
                    "ppg": round(float(row["pts"]), 2),
                },
                "percentiles": p_vec,
                "archetype": _classify_fm_archetype(p_vec),
                "splits": {
                    "home": {
                        "ppg": round(float(h_row["pts"]), 2),
                        "xg_for": round(float(h_row["xg_for"]), 2),
                        "xg_against": round(float(h_row["xg_against"]), 2),
                        "gf": round(float(h_row["gf"]), 2),
                    },
                    "away": {
                        "ppg": round(float(a_row["pts"]), 2),
                        "xg_for": round(float(a_row["xg_for"]), 2),
                        "xg_against": round(float(a_row["xg_against"]), 2),
                        "gf": round(float(a_row["gf"]), 2),
                    },
                },
                "groups": [
                    {
                        "title": "进攻与射门效率 (Attacking)",
                        "metrics": [
                            {"label": "场均进球", "val": f"{row['gf']:.2f}", "pct": m_pct["gf"][team], "rank": m_rank["gf"][team]},
                            {"label": "场均真实 xG", "val": f"{row['xg_for']:.2f}", "pct": m_pct["xg_for"][team], "rank": m_rank["xg_for"][team]},
                            {"label": "终结转化差 (G - xG)", "val": f"{row['finishing_delta']:+.2f}", "pct": m_pct["finishing_delta"][team], "rank": m_rank["finishing_delta"][team]},
                            {"label": "场均射门", "val": f"{row['shots_for']:.1f}", "pct": m_pct["shots_for"][team], "rank": m_rank["shots_for"][team]},
                            {"label": "场均射正", "val": f"{row['sot_for']:.1f}", "pct": m_pct["sot_for"][team], "rank": m_rank["sot_for"][team]},
                            {"label": "射正率", "val": f"{row['sot_acc']*100:.1f}%", "pct": m_pct["sot_acc"][team], "rank": m_rank["sot_acc"][team]},
                            {"label": "射门转化率", "val": f"{row['conv_rate']*100:.1f}%", "pct": m_pct["conv_rate"][team], "rank": m_rank["conv_rate"][team]},
                        ],
                    },
                    {
                        "title": "控场、边路与创造 (Possession & Creation)",
                        "metrics": [
                            {"label": "射门占比", "val": f"{row['shot_share']*100:.1f}%", "pct": m_pct["shot_share"][team], "rank": m_rank["shot_share"][team]},
                            {"label": "场均预期助攻 xA", "val": f"{row['xa_for']:.2f}", "pct": m_pct["xa_for"][team], "rank": m_rank["xa_for"][team]},
                            {"label": "创造力指数 (Creativity)", "val": f"{row['creativity']:.0f}", "pct": m_pct["creativity"][team], "rank": m_rank["creativity"][team]},
                            {"label": "进攻威胁指数 (Threat)", "val": f"{row['threat']:.0f}", "pct": m_pct["threat"][team], "rank": m_rank["threat"][team]},
                            {"label": "场均角球", "val": f"{row['corners_for']:.1f}", "pct": m_pct["corners_for"][team], "rank": m_rank["corners_for"][team]},
                            {"label": "角球占比", "val": f"{row['corner_share']*100:.1f}%", "pct": m_pct["corner_share"][team], "rank": m_rank["corner_share"][team]},
                        ],
                    },
                    {
                        "title": "防守、节奏与对抗 (Defense & Discipline)",
                        "metrics": [
                            {"label": "场均失球 (越低越好)", "val": f"{row['ga']:.2f}", "pct": m_pct["ga"][team], "rank": m_rank["ga"][team]},
                            {"label": "场均预期失球 xGA", "val": f"{row['xg_against']:.2f}", "pct": m_pct["xg_against"][team], "rank": m_rank["xg_against"][team]},
                            {"label": "场均被射正", "val": f"{row['sot_against']:.1f}", "pct": m_pct["sot_against"][team], "rank": m_rank["sot_against"][team]},
                            {"label": "零封率", "val": f"{row['clean_sheet']*100:.0f}%", "pct": m_pct["clean_sheet"][team], "rank": m_rank["clean_sheet"][team]},
                            {"label": "比赛开放度 (场均总球)", "val": f"{row['total_goals']:.2f}", "pct": m_pct["total_goals"][team], "rank": m_rank["total_goals"][team]},
                            {"label": "上半场进球占比", "val": f"{row['ht_goal_share']*100:.0f}%", "pct": m_pct["ht_goal_share"][team], "rank": m_rank["ht_goal_share"][team]},
                            {"label": "场均犯规 (对抗强度)", "val": f"{row['fouls_for']:.1f}", "pct": m_pct["fouls_for"][team], "rank": m_rank["fouls_for"][team]},
                            {"label": "场均黄牌", "val": f"{row['yellow_for']:.2f}", "pct": m_pct["yellow_for"][team], "rank": m_rank["yellow_for"][team]},
                        ],
                    },
                ],
            }
        return profiles

    def get_all_clubs_payload(
        self,
        club_meta: dict[str, tuple[str, str]],
        elo_hist: dict[str, list[float]],
        form_5: dict[str, list[dict[str, Any]]],
        latest_elo: dict[str, float],
    ) -> dict[str, Any]:
        clubs = []
        for team, prof in self.profiles.items():
            code, color = club_meta.get(team, (team[:3].upper(), "#2e5cff"))
            clubs.append(
                {
                    "name": team,
                    "code": code,
                    "color": color,
                    "elo": round(latest_elo.get(team, 1500.0), 0),
                    "elo_series": [round(x, 1) for x in elo_hist.get(team, [])],
                    "form": form_5.get(team, []),
                    **prof,
                }
            )
        clubs.sort(key=lambda x: (x["record"]["pts"], x["elo"]), reverse=True)
        return {"axes": self.AXES, "list": clubs}
