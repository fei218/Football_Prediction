"""Weekly post-match review, scoring, minute-by-minute timeline, and position-tailored MVP engine."""

from __future__ import annotations

import json
import re
from typing import Any

import numpy as np
import pandas as pd
import requests

from src.config import resolve_path
from src.data.fpl_data import normalize_fpl_team
from src.evaluation.metrics import CLASS_TO_IDX, rps_score
from src.tracking.ledger import load_ledger

FPL_BOOTSTRAP_URL = "https://fantasy.premierleague.com/api/bootstrap-static/"
FPL_FIXTURES_GW_URL = "https://fantasy.premierleague.com/api/fixtures/?event={gw}"
FPL_EVENT_LIVE_URL = "https://fantasy.premierleague.com/api/event/{gw}/live/"
ESPN_SCOREBOARD_URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard?dates={ymd}"
POS_MAP = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}

ESPN_TEAM_MAP = {
    "AFC Bournemouth": "Bournemouth",
    "Bournemouth": "Bournemouth",
    "Brighton & Hove Albion": "Brighton",
    "Brighton": "Brighton",
    "Coventry City": "Coventry",
    "Coventry": "Coventry",
    "C Palace": "Crystal Palace",
    "Crystal Palace": "Crystal Palace",
    "Hull City": "Hull",
    "Hull": "Hull",
    "Ipswich Town": "Ipswich",
    "Ipswich": "Ipswich",
    "Leeds United": "Leeds",
    "Leeds": "Leeds",
    "Manchester City": "Man City",
    "Man City": "Man City",
    "Manchester United": "Man United",
    "Man Utd": "Man United",
    "Man United": "Man United",
    "Newcastle United": "Newcastle",
    "Newcastle": "Newcastle",
    "Nottingham Forest": "Nott'm Forest",
    "Nottm Forest": "Nott'm Forest",
    "Tottenham Hotspur": "Tottenham",
    "Tottenham": "Tottenham",
    "Spurs": "Tottenham",
    "West Ham United": "West Ham",
    "Wolverhampton Wanderers": "Wolves",
}


def _norm_espn_team(name: str) -> str:
    clean = str(name).strip()
    return ESPN_TEAM_MAP.get(clean, normalize_fpl_team(clean))


def _grade_round(log_loss: float, beat_market: bool, acc: float) -> tuple[str, int, str]:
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


def _load_fpl_maps() -> tuple[dict[int, str], dict[int, dict[str, Any]], list[tuple[int, pd.Timestamp]]]:
    cache = resolve_path("data/raw/fpl/bootstrap_live.json")
    raw = None
    if cache.exists():
        try:
            raw = json.loads(cache.read_text(encoding="utf-8"))
        except Exception:
            raw = None
    if raw is None:
        try:
            resp = requests.get(FPL_BOOTSTRAP_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
            resp.raise_for_status()
            raw = resp.json()
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        except Exception:
            return {}, {}, []
    try:
        tmap = {int(t["id"]): normalize_fpl_team(t["name"]) for t in raw.get("teams", [])}
        pmap = {
            int(e["id"]): {
                "name": str(e.get("web_name") or e.get("second_name")),
                "pos": POS_MAP.get(int(e.get("element_type", 3)), "MID"),
            }
            for e in raw.get("elements", [])
        }
        events = []
        for ev in raw.get("events", []):
            dl = pd.to_datetime(ev.get("deadline_time"), errors="coerce", utc=True)
            if pd.notna(dl):
                events.append((int(ev["id"]), dl.tz_localize(None).normalize()))
        events.sort(key=lambda x: x[1])
        return tmap, pmap, events
    except Exception:
        return {}, {}, []


def _fetch_fpl_live_player_stats(gw: int, force_refresh: bool = False) -> dict[int, dict[str, Any]]:
    cache_path = resolve_path(f"data/raw/fpl/event_{gw}_live.json")
    data = None
    if not force_refresh and cache_path.exists():
        try:
            data = json.loads(cache_path.read_text(encoding="utf-8"))
        except Exception:
            data = None
    if data is None:
        try:
            resp = requests.get(
                FPL_EVENT_LIVE_URL.format(gw=gw),
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=15,
            )
            resp.raise_for_status()
            data = resp.json()
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        except Exception:
            if cache_path.exists():
                try:
                    data = json.loads(cache_path.read_text(encoding="utf-8"))
                except Exception:
                    return {}
            else:
                return {}

    return {int(el["id"]): el.get("stats", {}) for el in data.get("elements", [])}


def _build_mvp_highlights(pos: str, st: dict[str, Any]) -> list[str]:
    """Select the 3-4 most impressive position-specific single-match stats explaining WHY they won MVP."""
    chips: list[str] = []
    goals = int(st.get("goals_scored") or 0)
    assists = int(st.get("assists") or 0)
    xg = float(st.get("expected_goals") or 0.0)
    xa = float(st.get("expected_assists") or 0.0)
    cre = float(st.get("creativity") or 0.0)
    thr = float(st.get("threat") or 0.0)
    cs = int(st.get("clean_sheets") or 0)
    saves = int(st.get("saves") or 0)
    cbi = int(st.get("clearances_blocks_interceptions") or 0)
    tackles = int(st.get("tackles") or 0)
    rec = int(st.get("recoveries") or 0)
    def_c = int(st.get("defensive_contribution") or 0)

    if goals > 0:
        chips.append(f"{goals} 进球")
    if assists > 0:
        chips.append(f"{assists} 助攻")

    if pos == "GK":
        if saves > 0:
            chips.append(f"{saves} 次扑救")
        if cs > 0:
            chips.append("零封对手")
        if rec > 0:
            chips.append(f"{rec} 球权夺回")
    elif pos == "DEF":
        if cs > 0:
            chips.append("零封")
        if cbi > 0:
            chips.append(f"解围拦截 {cbi}")
        if tackles > 0:
            chips.append(f"抢断 {tackles}")
        if def_c > 0 and len(chips) < 4:
            chips.append(f"防守贡献 {def_c}")
        if xa >= 0.15 and len(chips) < 4:
            chips.append(f"xA {xa:.2f}")
    elif pos == "MID":
        if xg >= 0.25:
            chips.append(f"xG {xg:.2f}")
        if xa >= 0.20:
            chips.append(f"xA {xa:.2f}")
        if cre >= 20:
            chips.append(f"创造力 {cre:.0f}")
        if tackles >= 2 and len(chips) < 4:
            chips.append(f"抢断 {tackles}")
        if rec >= 5 and len(chips) < 4:
            chips.append(f"夺回球权 {rec}")
    else:  # FWD
        if xg >= 0.15:
            chips.append(f"xG {xg:.2f}")
        if xa >= 0.15:
            chips.append(f"xA {xa:.2f}")
        if thr >= 25:
            chips.append(f"进攻威胁 {thr:.0f}")
        if cre >= 18 and len(chips) < 4:
            chips.append(f"创造力 {cre:.0f}")

    if not chips:
        chips.append(f"影响力 {float(st.get('influence') or 0):.0f}")
    return chips[:4]


def _clock_to_sort_key(clock: str) -> tuple[int, int]:
    """Parse '45+2'' or '78'' into sortable (minute, added_time)."""
    nums = [int(x) for x in re.findall(r"\d+", str(clock))]
    if not nums:
        return (0, 0)
    if len(nums) == 1:
        return (nums[0], 0)
    return (nums[0], nums[1])


def _translate_espn_event(d: dict[str, Any]) -> tuple[str, str]:
    """Classify an ESPN match detail using both structured boolean flags and event text."""
    t = str(d.get("type", {}).get("text", "") or "").lower()
    is_scoring = bool(d.get("scoringPlay"))
    is_pen = bool(d.get("penaltyKick")) or ("penalty" in t)
    is_og = bool(d.get("ownGoal")) or ("own goal" in t)
    is_red = bool(d.get("redCard")) or ("red card" in t) or ("second yellow" in t)
    is_yellow = bool(d.get("yellowCard")) or ("yellow card" in t)

    if is_og:
        return "own_goal", "乌龙球"
    if is_pen and is_scoring:
        return "goal", "点球破门"
    if is_pen and "miss" in t:
        return "pen_missed", "点球罚丢"
    if is_pen and "save" in t:
        return "pen_saved", "扑出点球"
    if is_pen and ("scored" in t or "goal" in t):
        return "goal", "点球破门"
    if is_scoring or "goal" in t:
        if "free-kick" in t or "free kick" in t:
            return "goal", "任意球破门"
        if "header" in t:
            return "goal", "头球破门"
        return "goal", "进球"
    if is_red:
        return "red", "两黄变一红" if "second yellow" in t else "红牌罚下"
    if is_yellow:
        return "yellow", "黄牌"
    return "other", str(d.get("type", {}).get("text", ""))


def _fetch_espn_timelines(dates: list[str], force_refresh: bool = False) -> dict[tuple[str, str], list[dict[str, Any]]]:
    """Fetch & cache minute-by-minute match timelines from ESPN public scoreboard API."""
    timelines: dict[tuple[str, str], list[dict[str, Any]]] = {}
    unique_ymds = sorted({str(d)[:10].replace("-", "") for d in dates if d})

    for ymd in unique_ymds:
        cache_path = resolve_path(f"data/raw/espn/scoreboard_{ymd}.json")
        raw = None
        if not force_refresh and cache_path.exists():
            try:
                raw = json.loads(cache_path.read_text(encoding="utf-8"))
            except Exception:
                raw = None
        if raw is None:
            try:
                resp = requests.get(
                    ESPN_SCOREBOARD_URL.format(ymd=ymd),
                    headers={"User-Agent": "Mozilla/5.0"},
                    timeout=12,
                )
                resp.raise_for_status()
                raw = resp.json()
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                cache_path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            except Exception:
                if cache_path.exists():
                    try:
                        raw = json.loads(cache_path.read_text(encoding="utf-8"))
                    except Exception:
                        continue
                else:
                    continue

        for ev in raw.get("events", []):
            comps = ev.get("competitions", [])
            if not comps:
                continue
            comp = comps[0]
            h_id = a_id = None
            h_name = a_name = None
            for c in comp.get("competitors", []):
                tname = _norm_espn_team(c.get("team", {}).get("shortDisplayName") or c.get("team", {}).get("displayName", ""))
                tid = str(c.get("team", {}).get("id", ""))
                if c.get("homeAway") == "home":
                    h_id, h_name = tid, tname
                else:
                    a_id, a_name = tid, tname
            if not h_name or not a_name:
                continue

            items: list[dict[str, Any]] = []
            for d in comp.get("details", []):
                clock = str(d.get("clock", {}).get("displayValue", "")).strip()
                kind, label = _translate_espn_event(d)
                if kind == "other":
                    continue
                tid = str(d.get("team", {}).get("id", ""))
                side = "H" if tid == h_id else "A"
                athletes = d.get("athletesInvolved", [])
                player = str(athletes[0].get("displayName") or athletes[0].get("shortName", "")) if athletes else ""
                m_num, add_num = _clock_to_sort_key(clock)
                items.append(
                    {
                        "clock": clock,
                        "minute": m_num,
                        "added": add_num,
                        "kind": kind,
                        "label": label,
                        "player": player,
                        "side": side,
                    }
                )
            items.sort(key=lambda x: (x["minute"], x["added"]))
            timelines[(h_name, a_name)] = items
    return timelines


def _fetch_fpl_gw_events(
    gw: int,
    tmap: dict[int, str],
    pmap: dict[int, dict[str, Any]],
    force_refresh: bool = False,
) -> dict[tuple[str, str], dict[str, Any]]:
    if not tmap or not pmap:
        return {}
    cache_path = resolve_path(f"data/raw/fpl/fixtures_gw{gw}.json")
    fixtures = None
    if not force_refresh and cache_path.exists():
        try:
            fixtures = json.loads(cache_path.read_text(encoding="utf-8"))
        except Exception:
            fixtures = None

    if fixtures is None:
        try:
            resp = requests.get(
                FPL_FIXTURES_GW_URL.format(gw=gw),
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=15,
            )
            resp.raise_for_status()
            fixtures = resp.json()
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(fixtures, ensure_ascii=False), encoding="utf-8")
        except Exception:
            if cache_path.exists():
                try:
                    fixtures = json.loads(cache_path.read_text(encoding="utf-8"))
                except Exception:
                    return {}
            else:
                return {}

    live_stats = _fetch_fpl_live_player_stats(gw, force_refresh=force_refresh)

    out: dict[tuple[str, str], dict[str, Any]] = {}
    for f in fixtures:
        ht = tmap.get(int(f.get("team_h", -1)))
        at = tmap.get(int(f.get("team_a", -1)))
        if not ht or not at:
            continue

        stat_by_id = {s["identifier"]: s for s in f.get("stats", [])}

        def _fmt_list(ident: str, side: str) -> list[dict[str, Any]]:
            items = stat_by_id.get(ident, {}).get(side, [])
            return [
                {"name": pmap.get(int(x["element"]), {}).get("name", f"#{x['element']}"), "val": int(x["value"])}
                for x in items
                if int(x.get("value", 0)) > 0
            ]

        saves_h = sum(x["val"] for x in _fmt_list("saves", "h"))
        saves_a = sum(x["val"] for x in _fmt_list("saves", "a"))

        bonus_map: dict[int, int] = {}
        for side in ("h", "a"):
            for x in stat_by_id.get("bonus", {}).get(side, []):
                bonus_map[int(x["element"])] = int(x["value"])

        bps_all = []
        for side, team_name in (("h", ht), ("a", at)):
            for x in stat_by_id.get("bps", {}).get(side, []):
                eid = int(x["element"])
                pinfo = pmap.get(eid, {"name": f"#{eid}", "pos": "MID"})
                p_st = live_stats.get(eid, {})
                bps_all.append(
                    {
                        "name": pinfo["name"],
                        "pos": pinfo["pos"],
                        "team": team_name,
                        "side": "H" if side == "h" else "A",
                        "bps": int(x["value"]),
                        "bonus": bonus_map.get(eid, 0),
                        "minutes": int(p_st.get("minutes") or 90),
                        "highlights": _build_mvp_highlights(pinfo["pos"], p_st),
                    }
                )
        bps_all.sort(key=lambda x: (x["bonus"], x["bps"]), reverse=True)

        out[(ht, at)] = {
            "red_h": _fmt_list("red_cards", "h"),
            "red_a": _fmt_list("red_cards", "a"),
            "saves_h": saves_h,
            "saves_a": saves_a,
            "mvp_top3": bps_all[:3],
        }
    return out


def _analyze_match_reason(
    r: pd.Series,
    stats: dict[str, Any] | None,
    events: dict[str, Any] | None,
    hit: bool,
) -> tuple[str, str]:
    ht, at = str(r["home_team"]), str(r["away_team"])
    actual = str(r["actual_result"])
    p_h = float(r["v3_blend_H"])
    p_a = float(r["v3_blend_A"])
    p_fnd_h = float(r["v3_fund_H"])
    p_fnd_a = float(r["v3_fund_A"])
    p_mkt_h = float(r["mkt_H"])
    p_mkt_a = float(r["mkt_A"])

    fav_side = "H" if p_h >= p_a else "A"
    fav_team = ht if fav_side == "H" else at
    dog_team = at if fav_side == "H" else ht
    fav_label = "主胜" if fav_side == "H" else "客胜"
    p_fav = p_h if fav_side == "H" else p_a
    diff_fav = (p_fnd_h - p_mkt_h) if fav_side == "H" else (p_fnd_a - p_mkt_a)

    score_str = f"{int(r['actual_home_goals'])}-{int(r['actual_away_goals'])}"
    top_scores = str(r.get("top_scores", ""))
    exact_hit = score_str in top_scores

    stat_note = ""
    fav_dominated = False
    if stats and stats.get("home_shots") is not None:
        hs, as_ = int(stats["home_shots"]), int(stats["away_shots"])
        hsot, asot = int(stats.get("home_sot") or 0), int(stats.get("away_sot") or 0)
        stat_note = f"（实赛射门 {hs}-{as_}，射正 {hsot}-{asot}）"
        fav_shots, dog_shots = (hs, as_) if fav_side == "H" else (as_, hs)
        fav_sot, dog_sot = (hsot, asot) if fav_side == "H" else (asot, hsot)
        fav_dominated = (fav_shots - dog_shots >= 4) or (fav_sot - dog_sot >= 3)

    extra_drama = ""
    if events:
        dog_saves = int(events.get("saves_a", 0) if fav_side == "H" else events.get("saves_h", 0))
        if events.get("red_h"):
            extra_drama = f"；{ht} 吃到红牌直接改变局势"
        elif events.get("red_a"):
            extra_drama = f"；{at} 吃到红牌少打一人"
        elif not hit and p_fav >= 0.55 and dog_saves >= 5:
            extra_drama = f"；{dog_team} 门将单场贡献 {dog_saves} 次扑救力保不败"

    if hit:
        if exact_hit:
            return (
                "精准命中比分",
                f"不仅命中方向，且实赛比分 {score_str} 落入模型 Top 2 预测区间{stat_note}{extra_drama}。",
            )
        if p_fav >= 0.65 and diff_fav <= -0.06:
            return (
                "强弱兑现 · 预警准确",
                f"{fav_team} 实力占优顺利拿下三分{stat_note}；赛前纯足球提前提示 {dog_team} 韧性强，比赛过程果然胶着{extra_drama}。",
            )
        if p_fav >= 0.65:
            return (
                "高信心稳健兑现",
                f"市场与基本面高度一致看好{fav_label}（{p_fav*100:.1f}%），{fav_team} 按预期掌控局势拿下比赛{stat_note}{extra_drama}。",
            )
        if diff_fav >= 0.05:
            return (
                "低估价值命中",
                f"赛前 V5 纯足球比市场更看好 {fav_team}（+{diff_fav*100:.1f}%），顺利兑现基本面优势{stat_note}{extra_drama}。",
            )
        return (
            "稳健基线命中",
            f"赛前{fav_label}概率达 {p_fav*100:.1f}%，{fav_team} 凭借整体实力优势顺利取胜{stat_note}{extra_drama}。",
        )

    if p_fav >= 0.55:
        if fav_dominated:
            return (
                "得势不得分爆冷",
                f"赛前高把握{fav_label}（{p_fav*100:.1f}%），{fav_team} 场面与射正明显占优{stat_note}却未能转化为三分{extra_drama}，属典型单场随机爆冷。",
            )
        if p_fav >= 0.65:
            return (
                "高概率爆冷失手",
                f"市场与基本面均极度看好{fav_label}（{p_fav*100:.1f}%），但 {dog_team} 顽强阻击制造本轮爆冷{stat_note}{extra_drama}。",
            )
        return (
            "热门未能兑现",
            f"赛前明显看好{fav_label}（{p_fav*100:.1f}%），但 {fav_team} 未能打出预期压制力，{dog_team} 顽强拿分{stat_note}{extra_drama}。",
        )
    if p_fav < 0.50 and diff_fav <= -0.05:
        return (
            "胶着翻车 · 赛前已预警",
            f"赛前双方均未过 50% 稳健线，且 V5 纯足球已发出 {diff_fav*100:.1f}% 防冷信号，{dog_team} 拿分符合基本面预警{stat_note}{extra_drama}。",
        )
    if actual == "D" and p_fav < 0.50:
        return (
            "胶着带平局",
            f"赛前双方均未过 50% 稳健线（{fav_label}最高仅 {p_fav*100:.1f}%），势均力敌打平{stat_note}{extra_drama}，属合理波动。",
        )
    return (
        "均势局冷门失手",
        f"赛前{fav_label}刚过 50% 边缘（{p_fav*100:.1f}%），{dog_team} 临场发挥更佳带走分数{stat_note}{extra_drama}。",
    )


class WeeklyReviewEngine:
    """Builds structured weekly post-match review payloads with ESPN timelines & position-specific MVPs."""

    def __init__(self, hist_df: pd.DataFrame, force_refresh_latest: bool = False) -> None:
        self.hist_df = hist_df.copy()
        self.hist_df["dt"] = pd.to_datetime(self.hist_df["date"], errors="coerce")
        self.tmap, self.pmap, self.fpl_events = _load_fpl_maps()
        self.force_refresh_latest = force_refresh_latest

    def _infer_gw_from_date(self, dt: pd.Timestamp) -> int | None:
        if pd.isna(dt) or not self.fpl_events:
            return None
        day = dt.normalize()
        matched = None
        for gw_id, dl_day in self.fpl_events:
            if dl_day <= day + pd.Timedelta(days=1):
                matched = gw_id
            else:
                break
        return matched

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

        def _int_or_none(col: str) -> int | None:
            v = m.get(col)
            return int(v) if pd.notna(v) else None

        ht_h, ht_a = _int_or_none("ht_home_goals"), _int_or_none("ht_away_goals")
        return {
            "ht_score": f"{ht_h}-{ht_a}" if (ht_h is not None and ht_a is not None) else None,
            "home_shots": _int_or_none("home_shots"),
            "away_shots": _int_or_none("away_shots"),
            "home_sot": _int_or_none("home_sot"),
            "away_sot": _int_or_none("away_sot"),
            "home_corners": _int_or_none("home_corners"),
            "away_corners": _int_or_none("away_corners"),
            "home_fouls": _int_or_none("home_fouls"),
            "away_fouls": _int_or_none("away_fouls"),
            "home_yellow": _int_or_none("home_yellow"),
            "away_yellow": _int_or_none("away_yellow"),
            "home_red": _int_or_none("home_red"),
            "away_red": _int_or_none("away_red"),
        }

    def build_payload(self, club_meta: dict[str, tuple[str, str]]) -> dict[str, Any]:
        ledger = load_ledger(resolve_path("artifacts/v4_automation/predictions_ledger.csv"))
        graded = ledger[ledger["actual_result"].isin(["H", "D", "A"])].copy()
        if graded.empty:
            return {"rounds": []}

        graded["dt"] = pd.to_datetime(graded["match_date"], errors="coerce")
        graded = graded.sort_values("dt").reset_index(drop=True)

        if self.fpl_events:
            graded["gw_num"] = [self._infer_gw_from_date(dt) for dt in graded["dt"]]
        else:
            graded["gw_num"] = None

        if graded["gw_num"].isna().any():
            round_ids: list[int] = []
            cur_round = 16
            prev_dt = graded.at[0, "dt"]
            for dt in graded["dt"]:
                if pd.notna(dt) and pd.notna(prev_dt) and (dt - prev_dt).days > 4:
                    cur_round += 1
                round_ids.append(cur_round)
                prev_dt = dt
            graded["gw_num"] = graded["gw_num"].fillna(pd.Series(round_ids)).astype(int)
        else:
            graded["gw_num"] = graded["gw_num"].astype(int)

        rounds_payload: list[dict[str, Any]] = []
        unique_gws = sorted(graded["gw_num"].unique().tolist())
        latest_gw = unique_gws[-1]
        for gw_num in unique_gws:
            grp = graded[graded["gw_num"] == gw_num]
            date_start = str(grp["match_date"].min())[:10]
            date_end = str(grp["match_date"].max())[:10]
            refresh_this = self.force_refresh_latest and (gw_num == latest_gw)

            gw_events = _fetch_fpl_gw_events(gw_num, self.tmap, self.pmap, force_refresh=refresh_this)
            espn_timelines = _fetch_espn_timelines(grp["match_date"].astype(str).tolist(), force_refresh=refresh_this)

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
                events = gw_events.get((ht, at))
                if stats is not None and events is not None:
                    stats["home_saves"] = events.get("saves_h", 0)
                    stats["away_saves"] = events.get("saves_a", 0)

                reason_tag, reason_text = _analyze_match_reason(row, stats, events, hit)

                matches_out.append(
                    {
                        "key": f"{str(row['match_date'])[:10]}_{hc}_{ac}",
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
                        "timeline": espn_timelines.get((ht, at), []),
                        "mvp_top3": events.get("mvp_top3", []) if events else [],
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

        rounds_payload.reverse()
        return {"rounds": rounds_payload}
