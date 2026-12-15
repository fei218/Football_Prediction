"""Live upcoming fixture and odds fetchers (The Odds API, football-data.co.uk, local CSV)."""

from __future__ import annotations

import io
import os
from pathlib import Path

import numpy as np
import pandas as pd
import requests

FOOTBALL_DATA_FIXTURES_URL = "https://www.football-data.co.uk/fixtures.csv"
THE_ODDS_API_URL = "https://api.the-odds-api.com/v4/sports/soccer_epl/odds"

# Map common external API team names to football-data.co.uk canonical names
TEAM_NAME_MAP = {
    "Manchester City": "Man City",
    "Manchester United": "Man United",
    "Nottingham Forest": "Nott'm Forest",
    "Tottenham Hotspur": "Tottenham",
    "Newcastle United": "Newcastle",
    "West Ham United": "West Ham",
    "Wolverhampton Wanderers": "Wolves",
    "Brighton and Hove Albion": "Brighton",
    "Brighton & Hove Albion": "Brighton",
    "AFC Bournemouth": "Bournemouth",
    "Ipswich Town": "Ipswich",
    "Leicester City": "Leicester",
    "Leeds United": "Leeds",
    "Coventry City": "Coventry",
    "Hull City": "Hull",
    "Sheffield United": "Sheffield United",
    "Luton Town": "Luton",
    "Norwich City": "Norwich",
}


def canonical_team_name(name: str) -> str:
    clean = str(name).strip()
    return TEAM_NAME_MAP.get(clean, clean)


def _pick_col(df: pd.DataFrame, candidates: list[str]) -> pd.Series:
    for col in candidates:
        if col in df.columns:
            return pd.to_numeric(df[col], errors="coerce")
    return pd.Series(np.nan, index=df.index, dtype="float64")


def fetch_from_the_odds_api(
    api_key: str,
    season: str = "2627",
    timeout: int = 20,
) -> pd.DataFrame:
    """Fetch upcoming EPL fixtures and 1X2 odds from The Odds API (requires ODDS_API_KEY)."""
    params = {
        "apiKey": api_key,
        "regions": "eu,uk",
        "markets": "h2h",
        "oddsFormat": "decimal",
    }
    resp = requests.get(THE_ODDS_API_URL, params=params, timeout=timeout)
    resp.raise_for_status()
    events = resp.json()

    rows = []
    for ev in events:
        home = canonical_team_name(ev["home_team"])
        away = canonical_team_name(ev["away_team"])
        commence = pd.to_datetime(ev["commence_time"], utc=True).strftime("%Y-%m-%d")

        ps_h = ps_d = ps_a = np.nan
        h_list, d_list, a_list = [], [], []
        for bm in ev.get("bookmakers", []):
            key = bm.get("key", "")
            for mkt in bm.get("markets", []):
                if mkt.get("key") != "h2h":
                    continue
                prices = {canonical_team_name(o["name"]): float(o["price"]) for o in mkt.get("outcomes", [])}
                oh = prices.get(home, np.nan)
                od = prices.get("Draw", np.nan)
                oa = prices.get(away, np.nan)
                if np.isfinite(oh) and np.isfinite(od) and np.isfinite(oa):
                    h_list.append(oh)
                    d_list.append(od)
                    a_list.append(oa)
                    if key == "pinnacle":
                        ps_h, ps_d, ps_a = oh, od, oa

        if not h_list:
            continue

        avg_h, avg_d, avg_a = float(np.mean(h_list)), float(np.mean(d_list)), float(np.mean(a_list))
        rows.append(
            {
                "season": season,
                "date": commence,
                "home_team": home,
                "away_team": away,
                "ps_h": ps_h if np.isfinite(ps_h) else avg_h,
                "ps_d": ps_d if np.isfinite(ps_d) else avg_d,
                "ps_a": ps_a if np.isfinite(ps_a) else avg_a,
                "avg_h": avg_h,
                "avg_d": avg_d,
                "avg_a": avg_a,
                "max_h": float(np.max(h_list)),
                "max_d": float(np.max(d_list)),
                "max_a": float(np.max(a_list)),
                "avg_over25": np.nan,
                "avg_under25": np.nan,
                "ah_line": np.nan,
                "ah_h": np.nan,
                "ah_a": np.nan,
            }
        )

    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows).sort_values(["date", "home_team"]).reset_index(drop=True)


def fetch_from_football_data_fixtures(
    season: str = "2627",
    league: str = "E0",
    timeout: int = 20,
) -> pd.DataFrame:
    """Fetch upcoming EPL fixtures and pre-match odds from football-data.co.uk/fixtures.csv."""
    resp = requests.get(
        FOOTBALL_DATA_FIXTURES_URL,
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=timeout,
    )
    resp.raise_for_status()
    raw = pd.read_csv(io.BytesIO(resp.content), encoding="utf-8-sig")
    if "Div" not in raw.columns:
        return pd.DataFrame()

    df = raw[raw["Div"] == league].copy()
    if df.empty:
        return pd.DataFrame()

    parsed_dates = pd.to_datetime(df["Date"], format="%d/%m/%Y", errors="coerce")
    missing = parsed_dates.isna()
    if missing.any():
        parsed_dates.loc[missing] = pd.to_datetime(df.loc[missing, "Date"], dayfirst=True, errors="coerce")

    out = pd.DataFrame(index=df.index)
    out["season"] = str(season)
    out["date"] = parsed_dates.dt.strftime("%Y-%m-%d")
    out["home_team"] = df["HomeTeam"].map(canonical_team_name)
    out["away_team"] = df["AwayTeam"].map(canonical_team_name)

    out["avg_h"] = _pick_col(df, ["AvgH", "B365H"])
    out["avg_d"] = _pick_col(df, ["AvgD", "B365D"])
    out["avg_a"] = _pick_col(df, ["AvgA", "B365A"])
    out["ps_h"] = _pick_col(df, ["PSH", "AvgH", "B365H"])
    out["ps_d"] = _pick_col(df, ["PSD", "AvgD", "B365D"])
    out["ps_a"] = _pick_col(df, ["PSA", "AvgA", "B365A"])
    out["max_h"] = _pick_col(df, ["MaxH", "AvgH"])
    out["max_d"] = _pick_col(df, ["MaxD", "AvgD"])
    out["max_a"] = _pick_col(df, ["MaxA", "AvgA"])
    out["avg_over25"] = _pick_col(df, ["Avg>2.5", "B365>2.5"])
    out["avg_under25"] = _pick_col(df, ["Avg<2.5", "B365<2.5"])
    out["ah_line"] = _pick_col(df, ["AHh"])
    out["ah_h"] = _pick_col(df, ["PAHH", "AvgAHH", "B365AHH"])
    out["ah_a"] = _pick_col(df, ["PAHA", "AvgAHA", "B365AHA"])

    out = out.dropna(subset=["date", "home_team", "away_team", "avg_h", "avg_d", "avg_a"])
    return out.sort_values(["date", "home_team"]).reset_index(drop=True)


def load_upcoming_fixtures(
    hist_df: pd.DataFrame,
    fixtures_csv: Path | None = None,
    season: str = "2627",
) -> tuple[pd.DataFrame, str]:
    """Load upcoming unplayed EPL fixtures with automatic source fallback.

    Priority:
      1. Explicit local CSV (--fixtures)
      2. The Odds API (when ODDS_API_KEY env var is set)
      3. football-data.co.uk/fixtures.csv (filtered to matches not yet in hist_df)
    """
    if fixtures_csv is not None:
        df = pd.read_csv(fixtures_csv, dtype={"season": str})
        df["home_team"] = df["home_team"].map(canonical_team_name)
        df["away_team"] = df["away_team"].map(canonical_team_name)
        return df, f"local_csv:{fixtures_csv.name}"

    api_key = os.environ.get("ODDS_API_KEY", "").strip()
    if api_key:
        df = fetch_from_the_odds_api(api_key=api_key, season=season)
        if not df.empty:
            return df, "the_odds_api"

    df = fetch_from_football_data_fixtures(season=season)
    if not df.empty and not hist_df.empty:
        # Filter out fixtures already completed in hist_df
        played_keys = set(
            hist_df["date"].astype(str).str[:10]
            + "|"
            + hist_df["home_team"].astype(str)
            + "|"
            + hist_df["away_team"].astype(str)
        )
        cand_keys = (
            df["date"].astype(str).str[:10]
            + "|"
            + df["home_team"].astype(str)
            + "|"
            + df["away_team"].astype(str)
        )
        df = df.loc[~cand_keys.isin(played_keys)].reset_index(drop=True)

    return df, "football_data_fixtures"
