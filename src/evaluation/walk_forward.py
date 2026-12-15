"""Strict chronological season-by-season walk-forward evaluator."""

from __future__ import annotations

from typing import Callable

import numpy as np
import pandas as pd

from src.evaluation.metrics import encode_targets, evaluate_predictions
from src.models.base import BaseMatchModel


def run_walk_forward(
    df: pd.DataFrame,
    features_df: pd.DataFrame,
    feature_columns: list[str],
    model_factories: dict[str, Callable[[], BaseMatchModel]],
    min_train_seasons: int = 4,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Evaluate models chronologically season-by-season (no future data leakage).

    Returns:
        summary_df: Overall out-of-sample metrics pooled across all test seasons.
        per_season_df: Per-season breakdown of metrics for each model.
    """
    seasons = sorted(df["season"].astype(str).unique().tolist())
    if len(seasons) <= min_train_seasons:
        raise ValueError(
            f"Need more than {min_train_seasons} seasons for walk-forward, found {len(seasons)}"
        )

    y_all = encode_targets(df["result"].to_numpy())
    per_season_rows: list[dict] = []
    pooled_preds: dict[str, list[np.ndarray]] = {name: [] for name in model_factories}
    pooled_y: list[np.ndarray] = []

    for split_idx in range(min_train_seasons, len(seasons)):
        train_seasons = set(seasons[:split_idx])
        test_season = seasons[split_idx]

        train_mask = df["season"].astype(str).isin(train_seasons).to_numpy()
        test_mask = (df["season"].astype(str) == test_season).to_numpy()

        X_train = features_df.loc[train_mask].reset_index(drop=True)
        y_train = y_all[train_mask]
        X_test = features_df.loc[test_mask].reset_index(drop=True)
        y_test = y_all[test_mask]

        pooled_y.append(y_test)

        for name, factory in model_factories.items():
            model = factory()
            model.fit(X_train, y_train, feature_columns=feature_columns)
            probs = model.predict_proba(X_test)
            pooled_preds[name].append(probs)

            metrics = evaluate_predictions(y_test, probs)
            per_season_rows.append(
                {
                    "season": test_season,
                    "n_matches": int(len(y_test)),
                    "model": name,
                    **metrics,
                }
            )

    y_pooled = np.concatenate(pooled_y, axis=0)
    summary_rows: list[dict] = []
    for name in model_factories:
        probs_pooled = np.concatenate(pooled_preds[name], axis=0)
        metrics = evaluate_predictions(y_pooled, probs_pooled)
        summary_rows.append(
            {
                "model": name,
                "n_matches": int(len(y_pooled)),
                **metrics,
            }
        )

    summary_df = pd.DataFrame(summary_rows).sort_values("log_loss").reset_index(drop=True)
    per_season_df = pd.DataFrame(per_season_rows)
    return summary_df, per_season_df
