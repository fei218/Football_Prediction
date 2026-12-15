"""Downloader and match-level aggregator for vaastav/Fantasy-Premier-League player data."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
import requests

FPL_GW_URL = (
    "https://raw.githubusercontent.com/vaastav/Fantasy-Premier-League/master/data/{fpl_season}/gws/merged_gw.csv"
)

# Map FPL season strings to football-data.co.uk 4-digit season codes
SEASON_TO_FPL = {
    "2021": "2020-21",
    "2122": "2021-22",
    "2223": "2022-23",
    "2324": "2023-24",
    "2425": "2024-25",
    "2526": "2025-26",
    "2627": "2026-27",
}

FPL_TEAM_NAME_MAP = {
    "Spurs": "Tottenham",
    "Man Utd": "Man United",
    "Sheffield Utd": "Sheffield United",
    "Nott'm Forest": "Nott'm Forest",
    "Nottingham Forest": "Nott'm Forest",
    "Manchester City": "Man City",
    "Manchester United": "Man United",
    "Newcastle United": "Newcastle",
    "West Ham United": "West Ham",
    "Wolverhampton Wanderers": "Wolves",
    "Brighton & Hove Albion": "Brighton",
    "Brighton and Hove Albion": "Brighton",
    "AFC Bournemouth": "Bournemouth",
    "Leeds United": "Leeds",
    "Leicester City": "Leicester",
    "Ipswich Town": "Ipswich",
    "Coventry City": "Coventry",
    "Hull City": "Hull",
    "Luton Town": "Luton",
    "Norwich City": "Norwich",
}


def normalize_fpl_team(name: str) -> str:
    clean = str(name).strip()
    return FPL_TEAM_NAME_MAP.get(clean, clean)


def download_fpl_season(
    season_code: str,
    raw_dir: Path,
    force: bool = False,
    timeout: int = 45,
    retries: int = 4,
) -> Path:
    import time

    fpl_season = SEASON_TO_FPL[str(season_code)]
    raw_dir.mkdir(parents=True, exist_ok=True)
    out_path = raw_dir / f"fpl_merged_gw_{season_code}.csv"
    if out_path.exists() and not force:
        return out_path

    url = FPL_GW_URL.format(fpl_season=fpl_season)
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=timeout)
            resp.raise_for_status()
            out_path.write_bytes(resp.content)
            return out_path
        except requests.RequestException as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(2 * attempt)
    assert last_err is not None
    raise last_err


def aggregate_fpl_season_to_matches(csv_path: Path, season_code: str) -> pd.DataFrame:
    """Aggregate player-level FPL rows into 1 row per EPL match with Home & Away team metrics."""
    df = pd.read_csv(csv_path, low_memory=False)
    if "team" not in df.columns or "fixture" not in df.columns:
        return pd.DataFrame()

    df = df[pd.to_numeric(df["minutes"], errors="coerce").fillna(0) > 0].copy()
    df["team_norm"] = df["team"].map(normalize_fpl_team)
    df["was_home"] = df["was_home"].astype(str).str.lower().isin(["true", "1"])
    df["date"] = pd.to_datetime(df["kickoff_time"], errors="coerce", utc=True).dt.strftime("%Y-%m-%d")

    has_xg = "expected_goals" in df.columns
    for col in ["expected_goals", "expected_assists", "expected_goals_conceded", "ict_index", "threat", "creativity", "bps", "minutes"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    rows: list[dict] = []
    for fixture_id, grp in df.groupby("fixture"):
        home_g = grp[grp["was_home"]]
        away_g = grp[~grp["was_home"]]
        if home_g.empty or away_g.empty:
            continue

        h_team = str(home_g["team_norm"].mode().iloc[0])
        a_team = str(away_g["team_norm"].mode().iloc[0])
        m_date = str(grp["date"].dropna().iloc[0]) if grp["date"].notna().any() else ""

        def _team_stats(g: pd.DataFrame) -> dict[str, float]:
            if has_xg:
                xg = float(g["expected_goals"].sum(min_count=1))
                xa = float(g["expected_assists"].sum(min_count=1))
                full_min = g[g["minutes"] >= 80]
                xgc = float(full_min["expected_goals_conceded"].max()) if not full_min.empty else float(g["expected_goals_conceded"].max())
            else:
                xg = xa = xgc = np.nan

            return {
                "fpl_xg": xg,
                "fpl_xa": xa,
                "fpl_xgc": xgc,
                "fpl_ict": float(g["ict_index"].sum()),
                "fpl_threat": float(g["threat"].sum()),
                "fpl_creativity": float(g["creativity"].sum()),
                "fpl_bps": float(g["bps"].sum()),
            }

        hs = _team_stats(home_g)
        as_ = _team_stats(away_g)
        rows.append(
            {
                "season": str(season_code),
                "fpl_date": m_date,
                "home_team": h_team,
                "away_team": a_team,
                "home_fpl_xg": hs["fpl_xg"],
                "away_fpl_xg": as_["fpl_xg"],
                "home_fpl_xa": hs["fpl_xa"],
                "away_fpl_xa": as_["fpl_xa"],
                "home_fpl_xgc": hs["fpl_xgc"],
                "away_fpl_xgc": as_["fpl_xgc"],
                "home_fpl_ict": hs["fpl_ict"],
                "away_fpl_ict": as_["fpl_ict"],
                "home_fpl_threat": hs["fpl_threat"],
                "away_fpl_threat": as_["fpl_threat"],
                "home_fpl_creativity": hs["fpl_creativity"],
                "away_fpl_creativity": as_["fpl_creativity"],
                "home_fpl_bps": hs["fpl_bps"],
                "away_fpl_bps": as_["fpl_bps"],
            }
        )

    return pd.DataFrame(rows)


def merge_fpl_onto_matches(
    base_matches_path: Path,
    fpl_raw_dir: Path,
    out_path: Path,
    fpl_seasons: Iterable[str] = ("2021", "2122", "2223", "2324", "2425", "2526", "2627"),
    force_download: bool = False,
) -> pd.DataFrame:
    """Download FPL seasons, aggregate to match level, and left-join onto base EPL dataset."""
    base = pd.read_csv(base_matches_path, dtype={"season": str})

    fpl_frames = []
    for s in fpl_seasons:
        s_str = str(s)
        if s_str not in SEASON_TO_FPL:
            continue
        csv_path = download_fpl_season(s_str, fpl_raw_dir, force=force_download)
        agg_df = aggregate_fpl_season_to_matches(csv_path, s_str)
        if not agg_df.empty:
            fpl_frames.append(agg_df)

    if not fpl_frames:
        raise RuntimeError("No FPL match data aggregated.")

    fpl_all = pd.concat(fpl_frames, ignore_index=True)
    # Deduplicate by (season, home_team, away_team) keeping first
    fpl_all = fpl_all.drop_duplicates(subset=["season", "home_team", "away_team"])

    merged = base.merge(
        fpl_all.drop(columns=["fpl_date"]),
        on=["season", "home_team", "away_team"],
        how="left",
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    merged.to_csv(out_path, index=False)
    return merged
