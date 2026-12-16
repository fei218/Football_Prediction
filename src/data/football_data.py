"""Downloader and schema normalizer for football-data.co.uk EPL CSV files."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
import requests

BASE_URL = "https://www.football-data.co.uk/mmz4281/{season}/{league}.csv"

# Standardized output schema so downstream feature builders never depend on raw CSV quirks.
STANDARD_COLUMNS = [
    "match_id",
    "season",
    "date",
    "home_team",
    "away_team",
    "home_goals",
    "away_goals",
    "result",  # H, D, A
    # Pre-match 1X2 odds: Pinnacle (sharpest), Bet365 (popular), Market Avg, Market Max
    "ps_h",
    "ps_d",
    "ps_a",
    "b365_h",
    "b365_d",
    "b365_a",
    "avg_h",
    "avg_d",
    "avg_a",
    "max_h",
    "max_d",
    "max_a",
    # Pre-match Over/Under 2.5 goals market average odds
    "avg_over25",
    "avg_under25",
    # Pre-match Asian Handicap (line & odds)
    "ah_line",
    "ah_h",
    "ah_a",
    # Pinnacle Closing 1X2 odds (for Track B closing/line-movement analysis)
    "psc_h",
    "psc_d",
    "psc_a",
    # Post-match box-score stats (ONLY used to compute strictly historical rolling features!)
    "ht_home_goals",
    "ht_away_goals",
    "home_shots",
    "away_shots",
    "home_sot",
    "away_sot",
    "home_corners",
    "away_corners",
    "home_fouls",
    "away_fouls",
    "home_yellow",
    "away_yellow",
    "home_red",
    "away_red",
]


def _pick_first_col(df: pd.DataFrame, candidates: list[str]) -> pd.Series:
    """Return the first matching numeric column from candidates, or NaN series."""
    for col in candidates:
        if col in df.columns:
            return pd.to_numeric(df[col], errors="coerce")
    return pd.Series(np.nan, index=df.index, dtype="float64")


def _parse_dates(series: pd.Series) -> pd.Series:
    """Parse football-data.co.uk mixed date formats (dd/mm/yy and dd/mm/yyyy)."""
    parsed = pd.to_datetime(series, format="%d/%m/%Y", errors="coerce")
    missing = parsed.isna()
    if missing.any():
        parsed_short = pd.to_datetime(series[missing], format="%d/%m/%y", errors="coerce")
        parsed.loc[missing] = parsed_short
    still_missing = parsed.isna()
    if still_missing.any():
        parsed.loc[still_missing] = pd.to_datetime(
            series[still_missing], dayfirst=True, errors="coerce"
        )
    return parsed


def download_season_csv(
    season: str,
    raw_dir: Path,
    league: str = "E0",
    force: bool = False,
    timeout: int = 20,
) -> Path:
    """Download a single season CSV from football-data.co.uk."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    out_path = raw_dir / f"{league}_{season}.csv"
    if out_path.exists() and not force:
        return out_path

    url = BASE_URL.format(season=season, league=league)
    resp = requests.get(url, timeout=timeout, headers={"User-Agent": "Mozilla/5.0"})
    resp.raise_for_status()
    out_path.write_bytes(resp.content)
    return out_path


def normalize_season_df(raw_df: pd.DataFrame, season: str) -> pd.DataFrame:
    """Standardize column names across older (BbAv*) and newer (Avg*) CSV schemas."""
    df = raw_df.copy()

    # Drop empty trailing rows that football-data.co.uk sometimes includes
    required_raw = ["Date", "HomeTeam", "AwayTeam", "FTR"]
    for col in required_raw:
        if col not in df.columns:
            raise ValueError(f"Season {season} CSV missing required column '{col}'")
    df = df.dropna(subset=required_raw).copy()
    df = df[df["FTR"].isin(["H", "D", "A"])].copy()

    out = pd.DataFrame(index=df.index)
    out["season"] = str(season)
    out["date"] = _parse_dates(df["Date"])
    out["home_team"] = df["HomeTeam"].astype(str).str.strip()
    out["away_team"] = df["AwayTeam"].astype(str).str.strip()
    out["home_goals"] = pd.to_numeric(df.get("FTHG"), errors="coerce")
    out["away_goals"] = pd.to_numeric(df.get("FTAG"), errors="coerce")
    out["result"] = df["FTR"].astype(str).str.strip()

    # 1X2 odds (handles both pre-19/20 BbAv/BbMx and 19/20+ Avg/Max naming)
    out["ps_h"] = _pick_first_col(df, ["PSH", "PSCH"])
    out["ps_d"] = _pick_first_col(df, ["PSD", "PSCD"])
    out["ps_a"] = _pick_first_col(df, ["PSA", "PSCA"])

    out["b365_h"] = _pick_first_col(df, ["B365H"])
    out["b365_d"] = _pick_first_col(df, ["B365D"])
    out["b365_a"] = _pick_first_col(df, ["B365A"])

    out["avg_h"] = _pick_first_col(df, ["AvgH", "BbAvH"])
    out["avg_d"] = _pick_first_col(df, ["AvgD", "BbAvD"])
    out["avg_a"] = _pick_first_col(df, ["AvgA", "BbAvA"])

    out["max_h"] = _pick_first_col(df, ["MaxH", "BbMxH"])
    out["max_d"] = _pick_first_col(df, ["MaxD", "BbMxD"])
    out["max_a"] = _pick_first_col(df, ["MaxA", "BbMxA"])

    # Over/Under 2.5 goals
    out["avg_over25"] = _pick_first_col(df, ["Avg>2.5", "BbAv>2.5", "B365>2.5"])
    out["avg_under25"] = _pick_first_col(df, ["Avg<2.5", "BbAv<2.5", "B365<2.5"])

    # Pre-match Asian Handicap (Home line and Home/Away odds)
    out["ah_line"] = _pick_first_col(df, ["AHh", "BbAHh"])
    out["ah_h"] = _pick_first_col(df, ["PAHH", "AvgAHH", "BbAvAHH", "B365AHH"])
    out["ah_a"] = _pick_first_col(df, ["PAHA", "AvgAHA", "BbAvAHA", "B365AHA"])

    # Pinnacle Closing 1X2 odds
    out["psc_h"] = _pick_first_col(df, ["PSCH", "AvgCH"])
    out["psc_d"] = _pick_first_col(df, ["PSCD", "AvgCD"])
    out["psc_a"] = _pick_first_col(df, ["PSCA", "AvgCA"])

    # Box-score stats (strictly lagged in feature builders to prevent leakage)
    out["ht_home_goals"] = _pick_first_col(df, ["HTHG"])
    out["ht_away_goals"] = _pick_first_col(df, ["HTAG"])
    out["home_shots"] = _pick_first_col(df, ["HS"])
    out["away_shots"] = _pick_first_col(df, ["AS"])
    out["home_sot"] = _pick_first_col(df, ["HST"])
    out["away_sot"] = _pick_first_col(df, ["AST"])
    out["home_corners"] = _pick_first_col(df, ["HC"])
    out["away_corners"] = _pick_first_col(df, ["AC"])
    out["home_fouls"] = _pick_first_col(df, ["HF"])
    out["away_fouls"] = _pick_first_col(df, ["AF"])
    out["home_yellow"] = _pick_first_col(df, ["HY"])
    out["away_yellow"] = _pick_first_col(df, ["AY"])
    out["home_red"] = _pick_first_col(df, ["HR"])
    out["away_red"] = _pick_first_col(df, ["AR"])

    # Drop matches without valid dates or missing all core 1X2 odds
    out = out.dropna(subset=["date"]).copy()
    has_pinnacle = out[["ps_h", "ps_d", "ps_a"]].notna().all(axis=1)
    has_avg = out[["avg_h", "avg_d", "avg_a"]].notna().all(axis=1)
    out = out[has_pinnacle | has_avg].copy()

    # Sort chronologically and build deterministic match_id
    out = out.sort_values(["date", "home_team", "away_team"]).reset_index(drop=True)
    out["match_id"] = (
        out["season"]
        + "_"
        + out["date"].dt.strftime("%Y%m%d")
        + "_"
        + out["home_team"].str.replace(r"[^A-Za-z0-9]+", "", regex=True)
        + "_vs_"
        + out["away_team"].str.replace(r"[^A-Za-z0-9]+", "", regex=True)
    )
    return out[STANDARD_COLUMNS]


def build_dataset(
    seasons: Iterable[str],
    raw_dir: Path,
    processed_path: Path,
    league: str = "E0",
    force_download: bool = False,
) -> pd.DataFrame:
    """Download all requested seasons and save a single cleaned chronological CSV."""
    frames: list[pd.DataFrame] = []
    for season in seasons:
        csv_path = download_season_csv(
            season=str(season),
            raw_dir=raw_dir,
            league=league,
            force=force_download,
        )
        # football-data.co.uk CSVs occasionally contain BOM or latin-1 characters
        raw_df = pd.read_csv(csv_path, encoding="utf-8-sig", on_bad_lines="skip")
        clean_df = normalize_season_df(raw_df, season=str(season))
        frames.append(clean_df)

    full_df = pd.concat(frames, ignore_index=True)
    full_df = full_df.drop_duplicates(subset=["match_id"]).sort_values(
        ["date", "match_id"]
    ).reset_index(drop=True)

    processed_path.parent.mkdir(parents=True, exist_ok=True)
    full_df.to_csv(processed_path, index=False)
    return full_df
