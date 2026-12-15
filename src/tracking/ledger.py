"""Persistent forward-tracking prediction ledger and automated post-match grading."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from src.evaluation.metrics import CLASS_TO_IDX, evaluate_predictions

LEDGER_COLUMNS = [
    "match_key",
    "predicted_at",
    "source",
    "match_date",
    "home_team",
    "away_team",
    "odds_h",
    "odds_d",
    "odds_a",
    "mkt_H",
    "mkt_D",
    "mkt_A",
    "v3_blend_H",
    "v3_blend_D",
    "v3_blend_A",
    "v3_fund_H",
    "v3_fund_D",
    "v3_fund_A",
    "top_pick",
    "confidence",
    "exp_goals",
    "p_over25_dc",
    "p_btts_dc",
    "top_scores",
    "max_fund_vs_mkt",
    "abs_div",
    # Post-match grading fields
    "actual_home_goals",
    "actual_away_goals",
    "actual_result",
    "hit_blend",
    "hit_mkt",
    "hit_fund",
    "logloss_blend",
    "logloss_mkt",
    "logloss_fund",
    "graded_at",
]


def load_ledger(ledger_path: Path) -> pd.DataFrame:
    if ledger_path.exists():
        df = pd.read_csv(ledger_path, dtype={"match_key": str, "match_date": str, "actual_result": str})
        for col in LEDGER_COLUMNS:
            if col not in df.columns:
                df[col] = np.nan
        return df[LEDGER_COLUMNS]
    return pd.DataFrame(columns=LEDGER_COLUMNS)


def upsert_predictions(ledger_path: Path, new_preds: pd.DataFrame) -> pd.DataFrame:
    """Insert new predictions or refresh ungraded rows; never overwrite graded matches."""
    ledger = load_ledger(ledger_path)
    existing_map = {k: i for i, k in enumerate(ledger["match_key"].astype(str))}

    rows_to_append: list[dict] = []
    for _, row in new_preds.iterrows():
        key = str(row["match_key"])
        if key in existing_map:
            idx = existing_map[key]
            # Only update if not yet graded
            if pd.isna(ledger.at[idx, "actual_result"]) or str(ledger.at[idx, "actual_result"]) not in ("H", "D", "A"):
                for col in new_preds.columns:
                    if col in ledger.columns:
                        ledger.at[idx, col] = row[col]
        else:
            rec = {col: np.nan for col in LEDGER_COLUMNS}
            for col in new_preds.columns:
                if col in rec:
                    rec[col] = row[col]
            rows_to_append.append(rec)

    if rows_to_append:
        new_df = pd.DataFrame(rows_to_append, columns=LEDGER_COLUMNS)
        ledger = new_df if ledger.empty else pd.concat([ledger, new_df], ignore_index=True)

    ledger = ledger.sort_values(["match_date", "home_team"]).reset_index(drop=True)
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    ledger.to_csv(ledger_path, index=False)
    return ledger


def grade_ledger(ledger_path: Path, hist_df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Match ungraded ledger predictions against completed matches in hist_df and compute metrics."""
    ledger = load_ledger(ledger_path)
    if ledger.empty:
        return ledger, 0

    hist = hist_df.copy()
    hist["dt"] = pd.to_datetime(hist["date"], errors="coerce")
    hist = hist[hist["result"].isin(["H", "D", "A"]) & hist["dt"].notna()].copy()

    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    newly_graded = 0

    for idx, row in ledger.iterrows():
        if pd.notna(row["actual_result"]) and str(row["actual_result"]) in ("H", "D", "A"):
            continue

        pred_dt = pd.to_datetime(row["match_date"], errors="coerce")
        if pd.isna(pred_dt):
            continue

        cand = hist[
            (hist["home_team"] == row["home_team"])
            & (hist["away_team"] == row["away_team"])
            & ((hist["dt"] - pred_dt).abs().dt.days <= 4)
        ]
        if cand.empty:
            continue

        m = cand.iloc[0]
        res = str(m["result"])
        res_idx = CLASS_TO_IDX[res]

        p_blend = np.clip([row["v3_blend_H"], row["v3_blend_D"], row["v3_blend_A"]], 1e-6, 1.0)
        p_mkt = np.clip([row["mkt_H"], row["mkt_D"], row["mkt_A"]], 1e-6, 1.0)
        p_fund = np.clip([row["v3_fund_H"], row["v3_fund_D"], row["v3_fund_A"]], 1e-6, 1.0)

        ledger.at[idx, "actual_home_goals"] = int(m["home_goals"])
        ledger.at[idx, "actual_away_goals"] = int(m["away_goals"])
        ledger.at[idx, "actual_result"] = res
        ledger.at[idx, "hit_blend"] = int(int(np.argmax(p_blend)) == res_idx)
        ledger.at[idx, "hit_mkt"] = int(int(np.argmax(p_mkt)) == res_idx)
        ledger.at[idx, "hit_fund"] = int(int(np.argmax(p_fund)) == res_idx)
        ledger.at[idx, "logloss_blend"] = float(-np.log(p_blend[res_idx]))
        ledger.at[idx, "logloss_mkt"] = float(-np.log(p_mkt[res_idx]))
        ledger.at[idx, "logloss_fund"] = float(-np.log(p_fund[res_idx]))
        ledger.at[idx, "graded_at"] = now_str
        newly_graded += 1

    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    ledger.to_csv(ledger_path, index=False)
    return ledger, newly_graded


def summarize_graded_ledger(ledger: pd.DataFrame) -> pd.DataFrame:
    """Compute cumulative out-of-sample metrics across all graded ledger rows."""
    graded = ledger[ledger["actual_result"].isin(["H", "D", "A"])].copy()
    if graded.empty:
        return pd.DataFrame()

    y_true = np.array([CLASS_TO_IDX[r] for r in graded["actual_result"]], dtype=np.int64)
    summary_rows = []
    for name, cols in [
        ("v3_hybrid", ["v3_blend_H", "v3_blend_D", "v3_blend_A"]),
        ("market", ["mkt_H", "mkt_D", "mkt_A"]),
        ("v3_pure_football", ["v3_fund_H", "v3_fund_D", "v3_fund_A"]),
    ]:
        probs = graded[cols].to_numpy(dtype=np.float64)
        m = evaluate_predictions(y_true, probs)
        summary_rows.append({"model": name, "n_graded": len(graded), **m})
    return pd.DataFrame(summary_rows).sort_values("log_loss").reset_index(drop=True)
