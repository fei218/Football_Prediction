"""Probabilistic evaluation metrics for 3-way football match prediction."""

from __future__ import annotations

import numpy as np

CLASSES = ("H", "D", "A")
CLASS_TO_IDX = {c: i for i, c in enumerate(CLASSES)}
EPS = 1e-12


def encode_targets(results: np.ndarray | list[str]) -> np.ndarray:
    """Map ['H', 'D', 'A'] labels to integer indices [0, 1, 2]."""
    return np.array([CLASS_TO_IDX[str(r)] for r in results], dtype=np.int64)


def _normalize_probs(probs: np.ndarray) -> np.ndarray:
    p = np.asarray(probs, dtype=np.float64)
    p = np.clip(p, EPS, 1.0 - EPS)
    return p / p.sum(axis=1, keepdims=True)


def log_loss_score(y_true: np.ndarray, probs: np.ndarray) -> float:
    p = _normalize_probs(probs)
    return float(-np.mean(np.log(p[np.arange(len(y_true)), y_true])))


def brier_score(y_true: np.ndarray, probs: np.ndarray) -> float:
    p = _normalize_probs(probs)
    one_hot = np.zeros_like(p)
    one_hot[np.arange(len(y_true)), y_true] = 1.0
    return float(np.mean(np.sum((p - one_hot) ** 2, axis=1)))


def rps_score(y_true: np.ndarray, probs: np.ndarray) -> float:
    """Ranked Probability Score for ordinal 3-way football outcomes (H=0, D=1, A=2)."""
    p = _normalize_probs(probs)
    cdf_pred = np.cumsum(p, axis=1)[:, :-1]  # shape (N, 2)
    one_hot = np.zeros_like(p)
    one_hot[np.arange(len(y_true)), y_true] = 1.0
    cdf_true = np.cumsum(one_hot, axis=1)[:, :-1]
    return float(np.mean(0.5 * np.sum((cdf_pred - cdf_true) ** 2, axis=1)))


def accuracy_score(y_true: np.ndarray, probs: np.ndarray) -> float:
    preds = np.argmax(probs, axis=1)
    return float(np.mean(preds == y_true))


def ece_score(y_true: np.ndarray, probs: np.ndarray, n_bins: int = 10) -> float:
    """Expected Calibration Error across all class probability predictions."""
    p = _normalize_probs(probs)
    one_hot = np.zeros_like(p)
    one_hot[np.arange(len(y_true)), y_true] = 1.0

    p_flat = p.ravel()
    y_flat = one_hot.ravel()
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n_total = len(p_flat)
    for i in range(n_bins):
        lo, hi = bins[i], bins[i + 1]
        mask = (p_flat >= lo) & (p_flat <= hi if i == n_bins - 1 else p_flat < hi)
        if np.any(mask):
            ece += (mask.sum() / n_total) * abs(p_flat[mask].mean() - y_flat[mask].mean())
    return float(ece)


def evaluate_predictions(y_true: np.ndarray, probs: np.ndarray) -> dict[str, float]:
    """Compute the full suite of football prediction metrics."""
    return {
        "log_loss": log_loss_score(y_true, probs),
        "rps": rps_score(y_true, probs),
        "brier": brier_score(y_true, probs),
        "accuracy": accuracy_score(y_true, probs),
        "ece": ece_score(y_true, probs),
    }
