"""Schedule-driven Smart Dispatcher for EPL Weekly/Midweek Preview & Post-Match Review.

Checks the live FPL schedule, football-data.co.uk results/fixtures, and the local
forward-tracking ledger to automatically decide whether to run:
  1. Post-match review (when ungraded ledger matches now have official final scores)
  2. Pre-match preview (when an upcoming unpredicted EPL round kicks off within 48h
     and pre-match odds are available)
  3. Static GitHub Pages export (only when review or preview actually produced updates)

On quiet days / international breaks, exits cleanly in a few seconds with no changes.
"""

from __future__ import annotations

import argparse
import io
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import load_config, resolve_path
from src.data.football_data import BASE_URL as FOOTBALL_DATA_URL
from src.data.live_fixtures import canonical_team_name, load_upcoming_fixtures
from src.tracking.ledger import load_ledger

FPL_BOOTSTRAP_URL = "https://fantasy.premierleague.com/api/bootstrap-static/"


def _fetch_latest_results_light(season: str, league: str = "E0") -> pd.DataFrame:
    """Download only the latest season CSV from football-data.co.uk to check newly finished matches."""
    url = FOOTBALL_DATA_URL.format(season=season, league=league)
    resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
    resp.raise_for_status()
    raw = pd.read_csv(io.BytesIO(resp.content), encoding="utf-8-sig")
    if "Date" not in raw.columns or "FTR" not in raw.columns:
        return pd.DataFrame()

    dt = pd.to_datetime(raw["Date"], format="%d/%m/%Y", errors="coerce")
    miss = dt.isna()
    if miss.any():
        dt.loc[miss] = pd.to_datetime(raw.loc[miss, "Date"], dayfirst=True, errors="coerce")

    out = pd.DataFrame(
        {
            "date": dt.dt.strftime("%Y-%m-%d"),
            "home_team": raw["HomeTeam"].map(canonical_team_name),
            "away_team": raw["AwayTeam"].map(canonical_team_name),
            "result": raw["FTR"].astype(str).str.strip(),
        }
    )
    return out[out["result"].isin(["H", "D", "A"])].dropna(subset=["date"]).reset_index(drop=True)


def _check_review_needed(ledger: pd.DataFrame, latest_results: pd.DataFrame) -> tuple[bool, int, str]:
    """Return (should_review, newly_gradable_count, reason)."""
    if ledger.empty:
        return False, 0, "Ledger is empty."

    ungraded = ledger[~ledger["actual_result"].isin(["H", "D", "A"])].copy()
    if ungraded.empty:
        return False, 0, "No ungraded predictions in ledger."

    if latest_results.empty:
        return False, 0, "Could not fetch latest official results."

    res_dt = pd.to_datetime(latest_results["date"], errors="coerce")
    gradable = 0
    for _, row in ungraded.iterrows():
        pred_dt = pd.to_datetime(row["match_date"], errors="coerce")
        if pd.isna(pred_dt):
            continue
        matched = latest_results[
            (latest_results["home_team"] == row["home_team"])
            & (latest_results["away_team"] == row["away_team"])
            & ((res_dt - pred_dt).abs().dt.days <= 4)
        ]
        if not matched.empty:
            gradable += 1

    if gradable > 0:
        return True, gradable, f"{gradable}/{len(ungraded)} ungraded ledger matches now have final scores."
    return False, 0, f"{len(ungraded)} ungraded matches still awaiting final scores on football-data.co.uk."


def _check_preview_needed(
    ledger: pd.DataFrame,
    latest_results: pd.DataFrame,
    season: str,
    window_hours: int = 60,
) -> tuple[bool, int, str]:
    """Return (should_preview, new_fixture_count, reason)."""
    try:
        fix_df, source_name = load_upcoming_fixtures(latest_results, season=season)
    except Exception as exc:
        return False, 0, f"Upcoming fixture check failed ({exc})."

    if fix_df.empty:
        return False, 0, f"No upcoming unplayed fixtures found from {source_name}."

    existing_keys = set()
    if not ledger.empty:
        existing_keys = set(
            ledger["match_date"].astype(str).str[:10]
            + "|"
            + ledger["home_team"].astype(str)
            + "|"
            + ledger["away_team"].astype(str)
        )

    fix_keys = (
        fix_df["date"].astype(str).str[:10]
        + "|"
        + fix_df["home_team"].astype(str)
        + "|"
        + fix_df["away_team"].astype(str)
    )
    new_fix = fix_df.loc[~fix_keys.isin(existing_keys)].copy()
    if new_fix.empty:
        return False, 0, f"All {len(fix_df)} upcoming fixtures from {source_name} are already in ledger."

    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    earliest_dt = pd.to_datetime(new_fix["date"], errors="coerce").min()
    if pd.isna(earliest_dt):
        return False, 0, "Invalid fixture dates."

    # Treat fixture date as 23:59 UTC on that day so same-day matches still qualify
    hours_until = ((earliest_dt + pd.Timedelta(hours=20)) - now_utc).total_seconds() / 3600.0
    if hours_until <= window_hours:
        return (
            True,
            int(len(new_fix)),
            f"{len(new_fix)} new fixtures from {source_name} starting {str(earliest_dt)[:10]} (within {window_hours}h window).",
        )
    return (
        False,
        int(len(new_fix)),
        f"{len(new_fix)} new fixtures start {str(earliest_dt)[:10]} ({hours_until:.0f}h away > {window_hours}h window).",
    )


def _run_cmd(cmd: list[str]) -> None:
    print(f"\n>>> Running: {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, cwd=PROJECT_ROOT, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Schedule-driven EPL Smart Dispatcher.")
    parser.add_argument("--config", default="configs/v5_fpl_xg.yaml")
    parser.add_argument("--window-hours", type=int, default=60, help="Trigger preview when next round is within N hours.")
    parser.add_argument("--dry-run", action="store_true", help="Only print decisions without running pipelines.")
    args = parser.parse_args()

    cfg = load_config(args.config)
    season = str(cfg["data"]["seasons"][-1])
    league = str(cfg["data"].get("league", "E0"))
    ledger_path = resolve_path("artifacts/v4_automation/predictions_ledger.csv")
    ledger = load_ledger(ledger_path)

    print(f"[SmartScheduler] UTC now: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} | Season: {season}")
    try:
        latest_results = _fetch_latest_results_light(season=season, league=league)
        print(f"[SmartScheduler] Latest season completed matches on football-data.co.uk: {len(latest_results)}")
    except Exception as exc:
        print(f"[SmartScheduler] Warning: could not fetch latest season CSV ({exc}).")
        latest_results = pd.DataFrame()

    do_review, n_gradable, rev_reason = _check_review_needed(ledger, latest_results)
    do_preview, n_new_fix, prev_reason = _check_preview_needed(
        ledger, latest_results, season=season, window_hours=args.window_hours
    )

    print(f"[Decision] REVIEW : {do_review} — {rev_reason}")
    print(f"[Decision] PREVIEW: {do_preview} — {prev_reason}")

    if args.dry_run:
        return

    if not do_review and not do_preview:
        print("[SmartScheduler] Nothing to update right now. Exiting cleanly.")
        return

    py = sys.executable
    if do_review:
        _run_cmd([py, "scripts/v4_pipeline.py", "review", "--refresh-data"])
    if do_preview:
        prev_cmd = [py, "scripts/v4_pipeline.py", "preview", "--retrain"]
        if not do_review:
            prev_cmd.append("--refresh-data")
        _run_cmd(prev_cmd)

    _run_cmd([py, "scripts/export_static_site.py", "--refresh-squads"])
    print("\n[SmartScheduler] Pipeline & static site export completed successfully.")


if __name__ == "__main__":
    main()
