"""Weekly post-match review, scoring, and data-driven success/failure attribution engine."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from src.config import resolve_path
from src.evaluation.metrics import CLASS_TO_IDX, rps_score
from src.tracking.ledger import load_ledger


def _grade_round(log_loss: float, beat_market: bool, acc: float) -> tuple[str, int, str]:
    """Convert round Log-Loss & market comparison into an intuitive letter grade + 0..100 score."""
    # Baseline EPL average Log-Loss is ~0.972; lower is better
    raw_score = 78.0 + (0.972 - log_loss) * 110.0 + (4.0 if beat_market else -2.0) + (acc - 0.54) * 15.0
    score = int(np.clip(round(raw_score), 45, 99))
    if score >= 92:
        return "A+", score, "顶级表现 · 全面跑赢市场"
    if score >= 85:
        return "A", score, "优秀表现 · 跑赢市场基准" if beat_market else "优秀表现 · 精度显著优于均值"
    if score >= 78:
        return "B+", score, "稳健达标 · 符合预期区间"
    if score >= 70:
        return "B", score, "中规中矩 · 正常波动范围"
    return "C", score, "冷门偏多 · 本轮波动较大"


def _analyze_match_reason(
    r: pd.Series,
    stats: dict[str, Any] | None,
    hit: bool,
) -> tuple[str, str]:
    """Generate a concise, fact-grounded Chinese reason tag & 1-sentence explanation."""
    ht, at = str(r["home_team"]), str(r["away_team"])
    actual = str(r["actual_result"])
    p_h = float(r["v3_blend_H"])
    p_d = float(r["v3_blend_D"])
    p_a = float(r["v3_blend_A"])
    p_fnd_h = float(r["v3_fund_H"])
    p_mkt_h = float(r["mkt_H"])
    diff_h = p_fnd_h - p_mkt_h
    score_str = f"{int(r['actual_home_goals'])}-{int(r['actual_away_goals'])}"
    top_scores = str(r.get("top_scores", ""))
    exact_hit = score_str in top_scores

    stat_note = ""
    if stats:
        hs, as_ = stats.get("home_shots"), stats.get("away_shots")
        hst, ast = stats.get("home_sot"), stats.get("away_sot")
        if hs is not None and as_ is not None:
            stat_note = f"（实赛射门 {hs}-{as_}，射正 {hst}-{ast}）"

    if hit:
        if exact_hit:
            return (
                "精准命中比分",
                f"不仅命中方向，且实赛比分 {score_str} 落入模型 Top 2 预测区间{stat_note}，模型对攻防节奏判断高度贴合。",
            )
        if p_h >= 0.65 and diff_h <= -0.06:
            return (
                "强弱兑现 · 预警准确",
                f"{ht} 实力占优顺利拿下三分{stat_note}；赛前纯足球提前提示 {at} 韧性强，比赛过程果然胶着。",
            )
        if p_h >= 0.65:
            return (
                "高信心稳健兑现",
                f"市场与基本面高度一致看好主队，{ht} 按预期掌控局势拿下比赛{stat_note}。",
            )
        if diff_h >= 0.05:
            return (
                "低估价值命中",
                f"赛前 V5 纯足球比市场更看好 {ht}（+{diff_h*100:.1f}%），主队成功兑现基本面优势{stat_note}。",
            )
        return (
            "稳健基线命中",
            f"赛前主胜概率达 {p_h*100:.1f}%，{ht} 凭借主场与整体实力优势顺利取胜{stat_note}。",
        )

    # Miss attribution
    if p_h >= 0.65:
        if stats and stats.get("home_shots", 0) >= stats.get("away_shots", 0) + 4:
            return (
                "得势不得分冷门",
                f"赛前高把握主胜（{p_h*100:.0f}%），{ht} 场面明显占优{stat_note}却未能转化为三分，属典型单场随机冷门。",
            )
        return (
            "高概率冷门失手",
            f"市场与基本面均极度看好 {ht}（{p_h*100:.0f}%），但 {at} 顽强阻击制造本轮最大意外{stat_note}。",
        )
    if p_h < 0.50 and diff_h <= -0.05:
        return (
            "胶着翻车 · 赛前已预警",
            f"主胜本就未过 50% 稳健线，且 V5 纯足球赛前已发出 {diff_h*100:.1f}% 防冷信号，{at} 客场拿分符合基本面预警{stat_note}。",
        )
    if actual == "D" and p_h < 0.50:
        return (
            "胶着带平局",
            f"赛前主胜仅 {p_h*100:.1f}%（落入 35%–50% 高平局区间），双方势均力敌打平{stat_note}，属合理波动。",
        )
    return (
        "均势局客队爆发",
        f"赛前主胜刚踩 50% 边缘（{p_h*100:.1f}%），{at} 临场效率爆发反客为主{stat_note}。",
    )


class WeeklyReviewEngine:
    """Builds structured weekly post-match review payloads from the forward-tracking ledger."""

    def __init__(self, hist_df: pd.DataFrame) -> None:
        self.hist_df = hist_df.copy()
        self.hist_df["dt"] = pd.to_datetime(self.hist_df["date"], errors="coerce")

    def _lookup_match_stats(self, match_date: str, home: str, away: str) -> dict[str, Any] | None:
        pred_dt = pd.to_datetime(match_date, errors="coerce")
        if pd.isna(pred_dt):
            return None
        cand = self.hist_df[
            (self.hist_df["home_team"] == home)
            & (self.hist_df["away_team"] == away)
            & ((self.hist_df["dt"] - pred_dt).abs().dt.days <= 4)
        ]
        if cand.empty:
            return None
        m = cand.iloc[0]
        return {
            "home_shots": int(m["home_shots"]) if pd.notna(m.get("home_shots")) else None,
            "away_shots": int(m["away_shots"]) if pd.notna(m.get("away_shots")) else None,
            "home_sot": int(m["home_sot"]) if pd.notna(m.get("home_sot")) else None,
            "away_sot": int(m["away_sot"]) if pd.notna(m.get("away_sot")) else None,
            "ht_score": (
                f"{int(m['ht_home_goals'])}-{int(m['ht_away_goals'])}"
                if pd.notna(m.get("ht_home_goals")) and pd.notna(m.get("ht_away_goals"))
                else None
            ),
        }

    def build_payload(self, club_meta: dict[str, tuple[str, str]]) -> dict[str, Any]:
        ledger = load_ledger(resolve_path("artifacts/v4_automation/predictions_ledger.csv"))
        graded = ledger[ledger["actual_result"].isin(["H", "D", "A"])].copy()
        if graded.empty:
            return {"rounds": []}

        graded["dt"] = pd.to_datetime(graded["match_date"], errors="coerce")
        graded = graded.sort_values("dt").reset_index(drop=True)

        # Group matches within 5-day windows into distinct matchweeks
        round_ids: list[int] = []
        cur_round = 1
        prev_dt = graded.at[0, "dt"]
        for dt in graded["dt"]:
            if pd.notna(dt) and pd.notna(prev_dt) and (dt - prev_dt).days > 4:
                cur_round += 1
            round_ids.append(cur_round)
            prev_dt = dt
        graded["round_seq"] = round_ids

        rounds_payload: list[dict[str, Any]] = []
        # Map earliest graded round to GW16 (first tracked round in 26/27)
        base_gw = 16
        for r_seq, grp in graded.groupby("round_seq"):
            gw_num = base_gw + int(r_seq) - 1
            date_start = str(grp["match_date"].min())[:10]
            date_end = str(grp["match_date"].max())[:10]

            y_true = np.array([CLASS_TO_IDX[str(x)] for x in grp["actual_result"]], dtype=np.int64)
            p_hyb = grp[["v3_blend_H", "v3_blend_D", "v3_blend_A"]].to_numpy(dtype=np.float64)
            p_mkt = grp[["mkt_H", "mkt_D", "mkt_A"]].to_numpy(dtype=np.float64)
            p_fnd = grp[["v3_fund_H", "v3_fund_D", "v3_fund_A"]].to_numpy(dtype=np.float64)

            ll_hyb = float(grp["logloss_blend"].mean())
            ll_mkt = float(grp["logloss_mkt"].mean())
            ll_fnd = float(grp["logloss_fund"].mean())
            acc_hyb = float(grp["hit_blend"].mean())
            acc_mkt = float(grp["hit_mkt"].mean())
            acc_fnd = float(grp["hit_fund"].mean())
            rps_hyb = rps_score(y_true, p_hyb)
            rps_mkt = rps_score(y_true, p_mkt)
            rps_fnd = rps_score(y_true, p_fnd)

            beat_mkt = ll_hyb < ll_mkt
            grade_letter, grade_score, grade_label = _grade_round(ll_hyb, beat_mkt, acc_hyb)

            matches_out = []
            o25_hits = 0
            btts_hits = 0
            ge50_tot = ge50_hit = 0
            mid_tot = mid_hit = 0
            for _, row in grp.iterrows():
                ht, at = str(row["home_team"]), str(row["away_team"])
                hc, hcol = club_meta.get(ht, (ht[:3].upper(), "#10b981"))
                ac, acol = club_meta.get(at, (at[:3].upper(), "#38bdf8"))
                hg, ag = int(row["actual_home_goals"]), int(row["actual_away_goals"])
                hit = bool(int(row["hit_blend"]) == 1)

                actual_o25 = (hg + ag) >= 3
                o25_ok = (float(row["p_over25_dc"]) >= 0.5) == actual_o25
                actual_btts = (hg >= 1) and (ag >= 1)
                btts_ok = (float(row["p_btts_dc"]) >= 0.5) == actual_btts
                o25_hits += int(o25_ok)
                btts_hits += int(btts_ok)

                ph = float(row["v3_blend_H"])
                if ph >= 0.50:
                    ge50_tot += 1
                    ge50_hit += int(hit)
                elif ph >= 0.35:
                    mid_tot += 1
                    mid_hit += int(hit)

                stats = self._lookup_match_stats(str(row["match_date"]), ht, at)
                reason_tag, reason_text = _analyze_match_reason(row, stats, hit)

                matches_out.append(
                    {
                        "date": str(row["match_date"])[:10],
                        "home": {"name": ht, "code": hc, "color": hcol},
                        "away": {"name": at, "code": ac, "color": acol},
                        "score": f"{hg}-{ag}",
                        "actual": str(row["actual_result"]),
                        "hybrid": {
                            "H": round(float(row["v3_blend_H"]), 4),
                            "D": round(float(row["v3_blend_D"]), 4),
                            "A": round(float(row["v3_blend_A"]), 4),
                        },
                        "mkt": {
                            "H": round(float(row["mkt_H"]), 4),
                            "D": round(float(row["mkt_D"]), 4),
                            "A": round(float(row["mkt_A"]), 4),
                        },
                        "fundamental": {
                            "H": round(float(row["v3_fund_H"]), 4),
                            "D": round(float(row["v3_fund_D"]), 4),
                            "A": round(float(row["v3_fund_A"]), 4),
                        },
                        "top_pick": str(row["top_pick"]),
                        "confidence": round(float(row["confidence"]), 4),
                        "hit": hit,
                        "log_loss": round(float(row["logloss_blend"]), 3),
                        "o25_hit": o25_ok,
                        "btts_hit": btts_ok,
                        "stats": stats,
                        "reason_tag": reason_tag,
                        "reason_text": reason_text,
                    }
                )

            takeaways = [
                f"主胜 ≥50% 稳健基线场次命中 {ge50_hit}/{ge50_tot} 场（{ge50_hit/max(ge50_tot,1)*100:.0f}%）。",
                f"35%–50% 胶着带场次共 {mid_tot} 场，命中 {mid_hit} 场（印证胶着带平局与冷门风险偏高）。",
                f"本轮 V5 融合 Log-Loss 为 {ll_hyb:.4f}，{'优于' if beat_mkt else '略逊于'}市场基准（{ll_mkt:.4f}），副盘 BTTS 命中 {btts_hits}/{len(grp)} 场。",
            ]

            rounds_payload.append(
                {
                    "id": f"gw{gw_num}",
                    "title": f"第 {gw_num} 周复盘",
                    "date_range": f"{date_start} ~ {date_end}",
                    "n_matches": int(len(grp)),
                    "grade": grade_letter,
                    "score": grade_score,
                    "grade_label": grade_label,
                    "beat_market": beat_mkt,
                    "models": [
                        {"name": "V5 融合 (默认)", "hits": int(grp["hit_blend"].sum()), "acc": round(acc_hyb, 4), "log_loss": round(ll_hyb, 4), "rps": round(rps_hyb, 4)},
                        {"name": "市场去水基准", "hits": int(grp["hit_mkt"].sum()), "acc": round(acc_mkt, 4), "log_loss": round(ll_mkt, 4), "rps": round(rps_mkt, 4)},
                        {"name": "V5 纯足球 (0赔率)", "hits": int(grp["hit_fund"].sum()), "acc": round(acc_fnd, 4), "log_loss": round(ll_fnd, 4), "rps": round(rps_fnd, 4)},
                    ],
                    "submarkets": {
                        "btts_hits": btts_hits,
                        "o25_hits": o25_hits,
                        "total": int(len(grp)),
                    },
                    "takeaways": takeaways,
                    "matches": matches_out,
                }
            )

        # Latest round first
        rounds_payload.reverse()
        return {"rounds": rounds_payload}
