"""Live EPL Squad, Player Stats, Injury Status, and Tactical Pitch Board engine (V7.2)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import requests

from src.config import resolve_path
from src.data.fpl_data import normalize_fpl_team

FPL_BOOTSTRAP_URL = "https://fantasy.premierleague.com/api/bootstrap-static/"
POS_MAP = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}
STATUS_LABELS = {
    "a": ("可出战", "ok"),
    "d": ("存疑", "warn"),
    "i": ("伤缺", "out"),
    "s": ("停赛", "out"),
    "u": ("不可用", "out"),
    "n": ("外租/离队", "out"),
}


def _fetch_bootstrap(cache_path: Path, force: bool = False) -> dict[str, Any]:
    if not force and cache_path.exists():
        # Reuse cache if present (v4_pipeline / export can pass force=True on weekly refresh)
        try:
            return json.loads(cache_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    resp = requests.get(
        FPL_BOOTSTRAP_URL,
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=20,
    )
    resp.raise_for_status()
    data = resp.json()
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def _select_starting_xi(players: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str]:
    """Select the club's most-used Starting XI by minutes and infer formation string (e.g. '4-3-3')."""
    gks = sorted([p for p in players if p["pos"] == "GK"], key=lambda x: x["minutes"], reverse=True)
    defs = sorted([p for p in players if p["pos"] == "DEF"], key=lambda x: x["minutes"], reverse=True)
    mids = sorted([p for p in players if p["pos"] == "MID"], key=lambda x: x["minutes"], reverse=True)
    fwds = sorted([p for p in players if p["pos"] == "FWD"], key=lambda x: x["minutes"], reverse=True)

    xi_gk = gks[:1]
    # Guarantee minimum realistic tactical core: 3 DEF, 2 MID, 1 FWD
    xi_def = defs[:3]
    xi_mid = mids[:2]
    xi_fwd = fwds[:1]

    # Fill remaining 4 outfield slots by highest minutes played, respecting max (5 DEF, 5 MID, 3 FWD)
    rem_pool = (
        [(p, "DEF") for p in defs[3:5]]
        + [(p, "MID") for p in mids[2:5]]
        + [(p, "FWD") for p in fwds[1:3]]
    )
    rem_pool.sort(key=lambda pair: pair[0]["minutes"], reverse=True)

    for p, pos in rem_pool:
        if len(xi_def) + len(xi_mid) + len(xi_fwd) >= 10:
            break
        if pos == "DEF" and len(xi_def) < 5:
            xi_def.append(p)
        elif pos == "MID" and len(xi_mid) < 5:
            xi_mid.append(p)
        elif pos == "FWD" and len(xi_fwd) < 3:
            xi_fwd.append(p)

    # Sort each line cleanly (e.g. highest influence/creativity in middle)
    starters = xi_gk + xi_def + xi_mid + xi_fwd
    starter_ids = {p["id"] for p in starters}
    bench = sorted(
        [p for p in players if p["id"] not in starter_ids and (p["minutes"] > 0 or p["status"] != "a")],
        key=lambda x: (x["minutes"], x["ict"]),
        reverse=True,
    )[:10]

    formation = f"{len(xi_def)}-{len(xi_mid)}-{len(xi_fwd)}"
    return starters, bench, formation


class SquadBoardEngine:
    """Builds per-club Starting XI, Bench, Injury Watch, and Player FM profiles from live FPL API."""

    def __init__(self, force_refresh: bool = False) -> None:
        self.cache_path = resolve_path("data/raw/fpl/bootstrap_live.json")
        self.raw = _fetch_bootstrap(self.cache_path, force=force_refresh)

    def build_payload(self, club_meta: dict[str, tuple[str, str]]) -> dict[str, Any]:
        team_id_to_name = {
            int(t["id"]): normalize_fpl_team(t["name"])
            for t in self.raw.get("teams", [])
        }

        by_team: dict[str, list[dict[str, Any]]] = {name: [] for name in team_id_to_name.values()}

        # Compute league-wide maxima for clean 0..100 FM player bars
        elems = self.raw.get("elements", [])
        max_inf = max((float(e.get("influence") or 0) for e in elems), default=1.0) or 1.0
        max_cre = max((float(e.get("creativity") or 0) for e in elems), default=1.0) or 1.0
        max_thr = max((float(e.get("threat") or 0) for e in elems), default=1.0) or 1.0
        max_bps = max((float(e.get("bps") or 0) for e in elems), default=1.0) or 1.0

        for e in elems:
            t_name = team_id_to_name.get(int(e["team"]))
            if not t_name:
                continue
            status = str(e.get("status", "a"))
            if status == "n":
                continue  # skip loaned-out / departed players

            mins = int(e.get("minutes") or 0)
            goals = int(e.get("goals_scored") or 0)
            assists = int(e.get("assists") or 0)
            xg = float(e.get("expected_goals") or 0.0)
            xa = float(e.get("expected_assists") or 0.0)
            xgi = float(e.get("expected_goal_involvements") or (xg + xa))
            inf = float(e.get("influence") or 0.0)
            cre = float(e.get("creativity") or 0.0)
            thr = float(e.get("threat") or 0.0)
            ict = float(e.get("ict_index") or 0.0)
            bps = int(e.get("bps") or 0)
            chance = e.get("chance_of_playing_next_round")
            chance_val = 100 if (chance is None and status == "a") else int(chance or 0)
            st_label, st_tier = STATUS_LABELS.get(status, ("存疑", "warn"))
            if status == "a" and chance_val < 100:
                st_label, st_tier = f"{chance_val}% 出战", "warn"

            per90_factor = 90.0 / mins if mins >= 90 else 0.0
            by_team[t_name].append(
                {
                    "id": int(e["id"]),
                    "name": str(e.get("web_name") or e.get("second_name")),
                    "full_name": f"{e.get('first_name', '')} {e.get('second_name', '')}".strip(),
                    "pos": POS_MAP.get(int(e.get("element_type", 3)), "MID"),
                    "minutes": mins,
                    "starts": int(e.get("starts") or 0),
                    "goals": goals,
                    "assists": assists,
                    "xg": round(xg, 2),
                    "xa": round(xa, 2),
                    "xgi": round(xgi, 2),
                    "xgi_p90": round(xgi * per90_factor, 2),
                    "finishing_delta": round(goals - xg, 2),
                    "clean_sheets": int(e.get("clean_sheets") or 0),
                    "saves": int(e.get("saves") or 0),
                    "ict": round(ict, 1),
                    "bps": bps,
                    "bars": {
                        "influence": min(99, int(round(inf / max_inf * 100))),
                        "creativity": min(99, int(round(cre / max_cre * 100))),
                        "threat": min(99, int(round(thr / max_thr * 100))),
                        "bps": min(99, int(round(bps / max_bps * 100))),
                    },
                    "status": status,
                    "status_label": st_label,
                    "status_tier": st_tier,
                    "chance": chance_val,
                    "news": str(e.get("news") or "").strip(),
                }
            )

        squads: dict[str, dict[str, Any]] = {}
        for team, plist in by_team.items():
            total_xgi = sum(p["xgi"] for p in plist) or 1.0
            for p in plist:
                p["xgi_share"] = round(p["xgi"] / total_xgi * 100.0, 1)

            starters, bench, formation = _select_starting_xi(plist)
            injuries = sorted(
                [p for p in plist if p["status"] != "a" or p["chance"] < 100],
                key=lambda x: (x["minutes"], x["ict"]),
                reverse=True,
            )[:8]

            code, color = club_meta.get(team, (team[:3].upper(), "#2e5cff"))
            squads[team] = {
                "name": team,
                "code": code,
                "color": color,
                "formation": formation,
                "starters": starters,
                "bench": bench,
                "injuries": injuries,
                "key_absences": [p["name"] for p in injuries if p["minutes"] >= 350 and p["chance"] <= 50],
            }

        return squads
