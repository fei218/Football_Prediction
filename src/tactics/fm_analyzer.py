"""FM-inspired 6-dimension Tactical DNA, Archetype Classifier, and Matchup Clash Engine."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def _pct_ranks(series: pd.Series, ascending: bool = True) -> dict[str, int]:
    """Convert team metric series to 5..99 league percentile integers."""
    ranks = series.rank(pct=True, ascending=ascending, method="average")
    return {team: int(round(5 + 94 * float(val))) for team, val in ranks.items()}


def _classify_fm_archetype(p: dict[str, int]) -> dict[str, Any]:
    """Classify a team's 6-axis league percentiles into an authentic FM tactical archetype."""
    att, fin, cre, dfn, ctl, prs = (
        p["attack"],
        p["finishing"],
        p["creation"],
        p["defense"],
        p["control"],
        p["pressing"],
    )

    if ctl >= 70 and cre >= 68 and dfn >= 58 and prs < 65:
        style, en, desc = "控球压制", "Control Possession", "强调中场主导与阵地渗透，靠持续控球压缩对手反击空间"
    elif att >= 65 and ctl >= 65 and prs >= 62:
        style, en, desc = "高位逼抢", "Gegenpress", "前场高强度反抢与快节奏压迫，力图在对手半场直接夺回球权"
    elif fin >= 65 and dfn >= 55 and ctl <= 55:
        style, en, desc = "高效防反", "Fluid Counter-Attack", "主动让出部分控球权，依靠稳健阵型与犀利反击一剑封喉"
    elif ctl >= 65 and att >= 60 and cre < 68:
        style, en, desc = "边路强攻", "Wing Play", "高频利用边路推进与角球/传中持续向禁区施压"
    elif att >= 62 and dfn <= 42:
        style, en, desc = "纵深对攻", "Vertical Attack", "进攻投入大、比赛节奏开放，但防线身后容易留出反击空当"
    elif dfn >= 62 and ctl <= 45:
        style, en, desc = "铁桶防反", "Low Block", "低位密集防守与硬朗身体对抗，专注打断对手节奏并寻觅定位球"
    elif prs >= 72 and att < 55:
        style, en, desc = "硬朗绞杀", "Direct Physical", "高对抗、多犯规切碎比赛节奏，擅长拖入肉搏消耗战"
    else:
        style, en, desc = "均衡务实", "Balanced Pragmatic", "攻守两端结构均衡，根据对手强弱灵活切换阵型与节奏"

    # FM Mentality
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
    strengths = [f"{axis_labels[k]} ({v}%)" for k, v in ordered[:2]]
    weakness = f"{axis_labels[ordered[-1][0]]} ({ordered[-1][1]}%)"

    return {
        "style": style,
        "style_en": en,
        "desc": desc,
        "mentality": mentality,
        "strengths": strengths,
        "weakness": weakness,
    }


class FMTacticalAnalyzer:
    """Computes Football Manager-style 6-axis tactical profiles and matchup battles from real EPL stats."""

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

            tot_shots = max(hs + as_, 1.0)
            rows.append(
                {
                    "team": str(r["home_team"]),
                    "gf": hg,
                    "ga": ag,
                    "xg_for": h_xg,
                    "xg_against": a_xg,
                    "xa_for": h_xa,
                    "creativity": h_cre,
                    "sot_for": hst,
                    "sot_against": ast,
                    "shots_for": hs,
                    "shot_share": hs / tot_shots,
                    "corners_for": hc,
                    "fouls_for": hf,
                    "yellow_for": hy,
                    "total_goals": hg + ag,
                }
            )
            rows.append(
                {
                    "team": str(r["away_team"]),
                    "gf": ag,
                    "ga": hg,
                    "xg_for": a_xg,
                    "xg_against": h_xg,
                    "xa_for": a_xa,
                    "creativity": a_cre,
                    "sot_for": ast,
                    "sot_against": hst,
                    "shots_for": as_,
                    "shot_share": as_ / tot_shots,
                    "corners_for": ac,
                    "fouls_for": af,
                    "yellow_for": ay,
                    "total_goals": hg + ag,
                }
            )

        tdf = pd.DataFrame(rows).groupby("team").mean(numeric_only=True)
        tdf["finishing_delta"] = tdf["gf"] - tdf["xg_for"]
        tdf["conv_rate"] = tdf["gf"] / tdf["shots_for"].clip(lower=1.0)

        # Standardize helper for clean composite indices
        def _z(s: pd.Series) -> pd.Series:
            std = float(s.std())
            return (s - s.mean()) / (std if std > 1e-6 else 1.0)

        raw_attack = 0.65 * _z(tdf["xg_for"]) + 0.35 * _z(tdf["sot_for"])
        raw_finishing = 0.60 * _z(tdf["finishing_delta"]) + 0.40 * _z(tdf["conv_rate"])
        raw_creation = 0.55 * _z(tdf["creativity"]) + 0.45 * _z(tdf["xa_for"])
        raw_defense = -(0.65 * _z(tdf["xg_against"]) + 0.35 * _z(tdf["sot_against"]))
        raw_control = 0.60 * _z(tdf["shot_share"]) + 0.40 * _z(tdf["corners_for"])
        raw_pressing = 0.65 * _z(tdf["fouls_for"]) + 0.35 * _z(tdf["yellow_for"])

        pcts = {
            "attack": _pct_ranks(raw_attack, ascending=True),
            "finishing": _pct_ranks(raw_finishing, ascending=True),
            "creation": _pct_ranks(raw_creation, ascending=True),
            "defense": _pct_ranks(raw_defense, ascending=True),
            "control": _pct_ranks(raw_control, ascending=True),
            "pressing": _pct_ranks(raw_pressing, ascending=True),
        }

        profiles: dict[str, dict[str, Any]] = {}
        for team, row in tdf.iterrows():
            p_vec = {k: pcts[k][team] for k in pcts}
            archetype = _classify_fm_archetype(p_vec)
            profiles[team] = {
                "percentiles": p_vec,
                "archetype": archetype,
                "per90": {
                    "xg_for": round(float(row["xg_for"]), 2),
                    "xg_against": round(float(row["xg_against"]), 2),
                    "gf": round(float(row["gf"]), 2),
                    "ga": round(float(row["ga"]), 2),
                    "sot_for": round(float(row["sot_for"]), 1),
                    "shot_share": round(float(row["shot_share"] * 100), 1),
                    "corners": round(float(row["corners_for"]), 1),
                    "fouls": round(float(row["fouls_for"]), 1),
                    "yellow": round(float(row["yellow_for"]), 2),
                    "finishing_delta": round(float(row["finishing_delta"]), 2),
                },
            }
        return profiles

    def get_matchup(self, home_team: str, away_team: str) -> dict[str, Any]:
        default_prof = {
            "percentiles": {a["key"]: 50 for a in self.AXES},
            "archetype": _classify_fm_archetype({a["key"]: 50 for a in self.AXES}),
            "per90": {"xg_for": 1.3, "xg_against": 1.3, "gf": 1.3, "ga": 1.3, "sot_for": 4.0, "shot_share": 50.0, "corners": 5.0, "fouls": 10.5, "yellow": 1.8, "finishing_delta": 0.0},
        }
        hp = self.profiles.get(home_team, default_prof)
        ap = self.profiles.get(away_team, default_prof)
        h_pct, a_pct = hp["percentiles"], ap["percentiles"]

        # 4 Key Tactical Clash Bars (Home vs Away)
        clashes = [
            {
                "title": "主队之矛 vs 客队之盾",
                "left_label": f"{home_team} 进攻",
                "left_val": h_pct["attack"],
                "right_label": f"{away_team} 防守",
                "right_val": a_pct["defense"],
                "edge": f"{home_team} 占优" if h_pct["attack"] - a_pct["defense"] >= 12 else (
                    f"{away_team} 能扛住" if a_pct["defense"] - h_pct["attack"] >= 12 else "势均力敌"
                ),
            },
            {
                "title": "客队之矛 vs 主队之盾",
                "left_label": f"{home_team} 防守",
                "left_val": h_pct["defense"],
                "right_label": f"{away_team} 进攻",
                "right_val": a_pct["attack"],
                "edge": f"{home_team} 稳固" if h_pct["defense"] - a_pct["attack"] >= 12 else (
                    f"{away_team} 有威胁" if a_pct["attack"] - h_pct["defense"] >= 12 else "势均力敌"
                ),
            },
            {
                "title": "中场创造与场面压制",
                "left_label": f"{home_team} 压制",
                "left_val": int(round(0.5 * (h_pct["control"] + h_pct["creation"]))),
                "right_label": f"{away_team} 压制",
                "right_val": int(round(0.5 * (a_pct["control"] + a_pct["creation"]))),
                "edge": f"{home_team} 主导" if (h_pct["control"] + h_pct["creation"]) - (a_pct["control"] + a_pct["creation"]) >= 20 else (
                    f"{away_team} 主导" if (a_pct["control"] + a_pct["creation"]) - (h_pct["control"] + h_pct["creation"]) >= 20 else "场面焦灼"
                ),
            },
            {
                "title": "终结效率与反击兑现",
                "left_label": f"{home_team} 终结",
                "left_val": h_pct["finishing"],
                "right_label": f"{away_team} 终结",
                "right_val": a_pct["finishing"],
                "edge": f"{home_team} 更高效" if h_pct["finishing"] - a_pct["finishing"] >= 15 else (
                    f"{away_team} 更犀利" if a_pct["finishing"] - h_pct["finishing"] >= 15 else "转化接近"
                ),
            },
        ]

        # Auto-synthesize 3 crisp Chinese tactical talking points
        notes: list[str] = []
        notes.append(
            f"风格碰撞：{home_team} 主打「{hp['archetype']['style']}」（{hp['archetype']['mentality'].split(' ')[0]}），"
            f"迎战「{ap['archetype']['style']}」的 {away_team}。"
        )
        ctrl_gap = h_pct["control"] - a_pct["control"]
        if ctrl_gap >= 25:
            notes.append(
                f"场面走势：{home_team} 射门占比 {hp['per90']['shot_share']}% / 场均 {hp['per90']['corners']} 角球，"
                f"大概率形成半场围攻；{away_team} 需依靠转换效率（终结 {a_pct['finishing']}% 分位）寻找反击。"
            )
        elif ctrl_gap <= -25:
            notes.append(
                f"反客为主：{away_team} 场面压制力（{a_pct['control']}% 分位）明显高于主队，客场依然可能主动控球施压。"
            )
        else:
            notes.append(
                f"中场争夺：两队场面压制接近（射门占比 {hp['per90']['shot_share']}% vs {ap['per90']['shot_share']}%），"
                f"谁先打破僵局将直接左右节奏。"
            )

        if ap["per90"]["finishing_delta"] >= 0.25:
            notes.append(
                f"隐患提示：{away_team} 近期终结极热（场均进球高于 xG +{ap['per90']['finishing_delta']:.2f}），"
                f"即便场面落于下风也具备冷门破门能力。"
            )
        elif hp["per90"]["finishing_delta"] <= -0.20:
            notes.append(
                f"隐患提示：{home_team} 近期终结偏冷（场均进球低于 xG {hp['per90']['finishing_delta']:.2f}），"
                f"警惕得势不得分被拖入焦灼。"
            )
        elif max(h_pct["pressing"], a_pct["pressing"]) >= 75:
            notes.append(
                f"对抗强度：本场身体对抗与战术犯规偏高（场均犯规 {hp['per90']['fouls']} vs {ap['per90']['fouls']}），"
                f"定位球与红黄牌可能成为胜负手。"
            )
        else:
            notes.append(
                f"攻防质量：两队场均真实 xG 对比为 {hp['per90']['xg_for']} vs {ap['per90']['xg_for']}，"
                f"防守端限制对手 xGA 为 {hp['per90']['xg_against']} vs {ap['per90']['xg_against']}。"
            )

        return {
            "axes": self.AXES,
            "home": hp,
            "away": ap,
            "clashes": clashes,
            "notes": notes,
        }
