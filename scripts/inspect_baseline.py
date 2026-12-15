"""Export complete out-of-sample test predictions and print intuitive diagnostics for the baseline."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import load_config, resolve_path
from src.evaluation.metrics import CLASSES, encode_targets
from src.features import build_feature_pipeline
from src.models import create_model


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect out-of-sample test predictions.")
    parser.add_argument("--config", default="configs/v1_market.yaml")
    parser.add_argument("--model", default="baseline")
    args = parser.parse_args()

    cfg = load_config(args.config)
    df = pd.read_csv(resolve_path(cfg["data"]["processed_path"]), dtype={"season": str})
    pipeline = build_feature_pipeline(cfg["features"])
    feats = pipeline.transform(df)

    seasons = sorted(df["season"].unique().tolist())
    min_train = cfg["evaluation"].get("min_train_seasons", 4)
    y_all = encode_targets(df["result"].to_numpy())

    rows: list[pd.DataFrame] = []
    for idx in range(min_train, len(seasons)):
        train_seasons = set(seasons[:idx])
        test_season = seasons[idx]
        tr_mask = df["season"].isin(train_seasons).to_numpy()
        te_mask = (df["season"] == test_season).to_numpy()

        model = create_model(cfg["models"][args.model])
        model.fit(feats.loc[tr_mask].reset_index(drop=True), y_all[tr_mask], pipeline.feature_columns)
        probs = model.predict_proba(feats.loc[te_mask].reset_index(drop=True))

        sub = df.loc[
            te_mask,
            ["season", "date", "home_team", "away_team", "home_goals", "away_goals", "result", "ps_h", "ps_d", "ps_a"],
        ].copy()
        sub["prob_H"] = probs[:, 0]
        sub["prob_D"] = probs[:, 1]
        sub["prob_A"] = probs[:, 2]
        pred_idx = np.argmax(probs, axis=1)
        sub["pred_outcome"] = [CLASSES[i] for i in pred_idx]
        sub["pred_conf"] = probs[np.arange(len(probs)), pred_idx]
        sub["correct"] = (sub["pred_outcome"] == sub["result"]).astype(int)

        y_te = y_all[te_mask]
        p_true = np.clip(probs[np.arange(len(probs)), y_te], 1e-12, 1.0)
        sub["log_loss"] = -np.log(p_true)
        rows.append(sub)

    full_test = pd.concat(rows, ignore_index=True)
    out_path = resolve_path(cfg["artifacts"]["dir"]) / f"test_predictions_{args.model}.csv"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    full_test.to_csv(out_path, index=False)
    print(f"Exported {len(full_test)} out-of-sample test matches to: {out_path}\n")

    # 1. Per-season summary
    print("=== 1. Per-Season Performance ===")
    season_stats = full_test.groupby("season").agg(
        matches=("correct", "count"),
        accuracy=("correct", "mean"),
        log_loss=("log_loss", "mean"),
    )
    print(season_stats.to_string(float_format=lambda x: f"{x:.4f}"))

    # 2. Confusion matrix (Actual vs Predicted)
    print("\n=== 2. Confusion Matrix (Rows=Actual, Cols=Predicted) ===")
    cm = pd.crosstab(
        full_test["result"],
        full_test["pred_outcome"],
        margins=True,
    ).reindex(index=["H", "D", "A", "All"], columns=["H", "D", "A", "All"], fill_value=0)
    print(cm.to_string())

    # 3. Calibration buckets (predicted probability vs actual win rate across all 3 outcomes)
    print("\n=== 3. Probability Calibration (Predicted Prob Bucket vs Actual Frequency) ===")
    cal_p = np.concatenate([full_test["prob_H"], full_test["prob_D"], full_test["prob_A"]])
    cal_y = np.concatenate(
        [
            (full_test["result"] == "H").astype(int),
            (full_test["result"] == "D").astype(int),
            (full_test["result"] == "A").astype(int),
        ]
    )
    bins = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 1.0]
    cal_df = pd.DataFrame({"p": cal_p, "y": cal_y})
    cal_df["bucket"] = pd.cut(cal_df["p"], bins=bins, include_lowest=True)
    cal_summary = cal_df.groupby("bucket", observed=False).agg(
        count=("y", "count"),
        avg_pred_prob=("p", "mean"),
        actual_rate=("y", "mean"),
    )
    cal_summary["diff"] = cal_summary["actual_rate"] - cal_summary["avg_pred_prob"]
    print(cal_summary.to_string(float_format=lambda x: f"{x:.4f}"))

    # 4. Accuracy by Top-Pick Confidence bucket
    print("\n=== 4. Top-Pick Accuracy by Confidence Level ===")
    conf_bins = [0.33, 0.45, 0.55, 0.65, 0.75, 1.0]
    full_test["conf_bucket"] = pd.cut(full_test["pred_conf"], bins=conf_bins)
    conf_summary = full_test.groupby("conf_bucket", observed=False).agg(
        matches=("correct", "count"),
        avg_conf=("pred_conf", "mean"),
        actual_acc=("correct", "mean"),
    )
    print(conf_summary.to_string(float_format=lambda x: f"{x:.4f}"))

    # 5. Most recent 15 matches in test set
    print("\n=== 5. Latest 15 Matches in Test Set (2026/27) ===")
    recent = full_test.tail(15).copy()
    recent["score"] = recent["home_goals"].astype(int).astype(str) + "-" + recent["away_goals"].astype(int).astype(str)
    recent["P(H/D/A)"] = (
        (recent["prob_H"] * 100).round(1).astype(str)
        + "% / "
        + (recent["prob_D"] * 100).round(1).astype(str)
        + "% / "
        + (recent["prob_A"] * 100).round(1).astype(str)
        + "%"
    )
    recent["hit"] = np.where(recent["correct"] == 1, "OK", "MISS")
    print(
        recent[["date", "home_team", "away_team", "score", "result", "P(H/D/A)", "pred_outcome", "hit"]]
        .to_string(index=False)
    )


if __name__ == "__main__":
    main()
