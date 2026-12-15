"""Walk-forward backtest & simulated ROI evaluation for the EPL Over/Under 2.5 Goals submarket."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import resolve_path
from src.features.elo import EloFeatureBuilder
from src.features.market import MarketFeatureBuilder
from src.features.ou25_features import OU25FeatureBuilder

EPS = 1e-6


def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(z, -20.0, 20.0)))


def _logit(p: np.ndarray) -> np.ndarray:
    pc = np.clip(p, EPS, 1.0 - EPS)
    return np.log(pc / (1.0 - pc))


def _binary_ece(y: np.ndarray, p: np.ndarray, n_bins: int = 10) -> float:
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = len(y)
    for i in range(n_bins):
        lo, hi = bins[i], bins[i + 1]
        mask = (p >= lo) & (p <= hi if i == n_bins - 1 else p < hi)
        if np.any(mask):
            ece += (mask.sum() / n) * abs(p[mask].mean() - y[mask].mean())
    return float(ece)


def _eval_binary(y: np.ndarray, p: np.ndarray) -> dict[str, float]:
    pc = np.clip(p, EPS, 1.0 - EPS)
    return {
        "log_loss": float(log_loss(y, pc)),
        "brier": float(brier_score_loss(y, pc)),
        "auc": float(roc_auc_score(y, pc)),
        "accuracy": float(np.mean((pc >= 0.5) == y)),
        "ece": _binary_ece(y, pc),
    }


def _fit_binary_residual(
    p_prior_tr: np.ndarray,
    X_tr: np.ndarray,
    y_tr: np.ndarray,
    reg_grid: list[float] = (0.05, 0.15, 0.5, 1.5, 5.0, 15.0),
) -> tuple[SimpleImputer, StandardScaler, float, np.ndarray, float]:
    imp = SimpleImputer(strategy="median")
    sc = StandardScaler()

    def _solve(lp: np.ndarray, Xs: np.ndarray, y: np.ndarray, l2: float) -> tuple[float, np.ndarray, float]:
        n, d = Xs.shape

        def obj(theta: np.ndarray) -> tuple[float, np.ndarray]:
            tau, b, w = theta[0], theta[1], theta[2:]
            z = tau * lp + Xs @ w + b
            p = _sigmoid(z)
            nll = -np.mean(y * np.log(np.clip(p, 1e-12, 1.0)) + (1 - y) * np.log(np.clip(1 - p, 1e-12, 1.0)))
            loss = float(nll + 0.5 * l2 * np.sum(w * w) + 0.05 * b * b + 0.5 * (tau - 1.0) ** 2)
            diff = (p - y) / n
            g_tau = float(np.dot(diff, lp) + 1.0 * (tau - 1.0))
            g_b = float(np.sum(diff) + 0.1 * b)
            g_w = Xs.T @ diff + l2 * w
            return loss, np.concatenate([[g_tau, g_b], g_w])

        t0 = np.zeros(2 + d, dtype=np.float64)
        t0[0] = 1.0
        res = minimize(obj, t0, method="L-BFGS-B", jac=True)
        return float(res.x[0]), res.x[2:].copy(), float(res.x[1])

    lp_all = _logit(p_prior_tr)
    split = int(len(y_tr) * 0.8)
    imp_cv, sc_cv = SimpleImputer(strategy="median"), StandardScaler()
    Xs_tr = sc_cv.fit_transform(imp_cv.fit_transform(X_tr[:split]))
    Xs_va = sc_cv.transform(imp_cv.transform(X_tr[split:]))

    best_reg, best_loss = 1.0, float("inf")
    for reg in reg_grid:
        tau, w, b = _solve(lp_all[:split], Xs_tr, y_tr[:split], reg)
        p_va = _sigmoid(tau * lp_all[split:] + Xs_va @ w + b)
        val_loss = float(log_loss(y_tr[split:], np.clip(p_va, 1e-12, 1.0 - 1e-12)))
        if val_loss < best_loss:
            best_loss, best_reg = val_loss, float(reg)

    Xs_full = sc.fit_transform(imp.fit_transform(X_tr))
    tau, w, b = _solve(lp_all, Xs_full, y_tr, best_reg)
    return imp, sc, tau, w, b


def _eval_ou25_roi(
    y_true: np.ndarray,
    p_model: np.ndarray,
    p_mkt: np.ndarray,
    odds_over: np.ndarray,
    odds_under: np.ndarray,
    label: str,
) -> pd.DataFrame:
    rows = []
    for ev_t in [0.00, 0.02, 0.05, 0.08]:
        ev_o = p_model * odds_over - 1.0
        ev_u = (1.0 - p_model) * odds_under - 1.0
        pick_over = ev_o >= ev_u
        best_ev = np.where(pick_over, ev_o, ev_u)
        mask = best_ev > ev_t
        n_bets = int(mask.sum())
        if n_bets == 0:
            continue
        won = np.where(pick_over[mask], y_true[mask] == 1, y_true[mask] == 0).astype(np.float64)
        odds = np.where(pick_over[mask], odds_over[mask], odds_under[mask])
        mkt_p = np.where(pick_over[mask], p_mkt[mask], 1.0 - p_mkt[mask])
        roi = float(np.mean(won * odds - 1.0))
        rows.append(
            {
                "model": label,
                "ev_thresh": f">{ev_t*100:.0f}%",
                "n_bets": n_bets,
                "hit_rate": float(np.mean(won)),
                "mkt_prob": float(np.mean(mkt_p)),
                "roi_avg_odds": roi,
            }
        )
    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run EPL Over/Under 2.5 Goals walk-forward backtest.")
    parser.add_argument("--data", default="data/processed/epl_matches_v2.csv")
    parser.add_argument("--out-dir", default="artifacts/v5_ou25_submarket")
    parser.add_argument("--min-train-seasons", type=int, default=4)
    args = parser.parse_args()

    df = pd.read_csv(resolve_path(args.data), dtype={"season": str})
    df = df.dropna(subset=["avg_over25", "avg_under25", "home_goals", "away_goals"]).reset_index(drop=True)
    y_all = ((df["home_goals"] + df["away_goals"]) >= 3).astype(np.int64).to_numpy()

    # Build features
    mkt_feats = MarketFeatureBuilder().transform(df)
    elo_feats = EloFeatureBuilder().transform(df)
    ou_feats = OU25FeatureBuilder().transform(df)
    feats = pd.concat([mkt_feats, elo_feats, ou_feats], axis=1)
    feats["abs_elo_diff"] = feats["elo_diff"].abs()
    feats["abs_ah_line"] = feats["ah_line"].abs()

    fund_cols = [
        "dc_goal_p_o25",
        "dc_goal_exp_total",
        "dc_xg_p_o25",
        "dc_xg_exp_total",
        "tempo_total_goals_5",
        "tempo_total_goals_15",
        "tempo_o25_rate_15",
        "tempo_total_shots_15",
        "tempo_total_sot_15",
        "abs_elo_diff",
    ]
    res_cols = fund_cols + ["abs_ah_line", "mkt_entropy"]

    seasons = sorted(df["season"].unique().tolist())
    pooled_preds: dict[str, list[np.ndarray]] = {
        "ou25_market_baseline": [],
        "ou25_dc_only": [],
        "ou25_fundamental_only": [],
        "ou25_blend": [],
        "ou25_residual": [],
    }
    pooled_y, pooled_o_odds, pooled_u_odds = [], [], []
    per_season_rows = []

    for split_idx in range(args.min_train_seasons, len(seasons)):
        tr_seasons = set(seasons[:split_idx])
        te_season = seasons[split_idx]
        tr_mask = df["season"].isin(tr_seasons).to_numpy()
        te_mask = (df["season"] == te_season).to_numpy()

        X_tr, y_tr = feats.loc[tr_mask].reset_index(drop=True), y_all[tr_mask]
        X_te, y_te = feats.loc[te_mask].reset_index(drop=True), y_all[te_mask]

        p_mkt_tr = X_tr["mkt_p_over25"].to_numpy(dtype=np.float64)
        p_mkt_te = X_te["mkt_p_over25"].to_numpy(dtype=np.float64)
        p_dc_tr = X_tr["dc_combo_p_o25"].to_numpy(dtype=np.float64)
        p_dc_te = X_te["dc_combo_p_o25"].to_numpy(dtype=np.float64)

        # Fundamental-only binary logreg
        fund_pipe = Pipeline(
            [
                ("imp", SimpleImputer(strategy="median")),
                ("sc", StandardScaler()),
                ("clf", LogisticRegression(C=0.05, max_iter=1000, random_state=42)),
            ]
        )
        fund_pipe.fit(X_tr[fund_cols], y_tr)
        p_fund_te = fund_pipe.predict_proba(X_te[fund_cols])[:, 1]

        # Blend: tune weights chronologically on last 25% of train window
        sp = int(len(y_tr) * 0.75)
        f_cv = Pipeline(
            [
                ("imp", SimpleImputer(strategy="median")),
                ("sc", StandardScaler()),
                ("clf", LogisticRegression(C=0.05, max_iter=1000, random_state=42)),
            ]
        )
        f_cv.fit(X_tr[fund_cols].iloc[:sp], y_tr[:sp])
        pf_va = f_cv.predict_proba(X_tr[fund_cols].iloc[sp:])[:, 1]
        pm_va, pdc_va, y_va = p_mkt_tr[sp:], p_dc_tr[sp:], y_tr[sp:]

        def blend_loss(rw: np.ndarray) -> float:
            w = np.exp(rw - np.max(rw))
            w /= w.sum()
            p_mix = np.clip(w[0] * pm_va + w[1] * pdc_va + w[2] * pf_va, 1e-12, 1.0 - 1e-12)
            return float(log_loss(y_va, p_mix))

        res_w = minimize(blend_loss, np.zeros(3), method="Nelder-Mead")
        w = np.exp(res_w.x - np.max(res_w.x))
        w /= w.sum()
        p_blend_te = w[0] * p_mkt_te + w[1] * p_dc_te + w[2] * p_fund_te

        # Residual binary logit
        imp_r, sc_r, tau_r, w_r, b_r = _fit_binary_residual(
            p_mkt_tr, X_tr[res_cols].to_numpy(dtype=np.float64), y_tr
        )
        Xs_te = sc_r.transform(imp_r.transform(X_te[res_cols].to_numpy(dtype=np.float64)))
        p_res_te = _sigmoid(tau_r * _logit(p_mkt_te) + Xs_te @ w_r + b_r)

        preds_map = {
            "ou25_market_baseline": p_mkt_te,
            "ou25_dc_only": p_dc_te,
            "ou25_fundamental_only": p_fund_te,
            "ou25_blend": p_blend_te,
            "ou25_residual": p_res_te,
        }
        pooled_y.append(y_te)
        pooled_o_odds.append(df.loc[te_mask, "avg_over25"].to_numpy(dtype=np.float64))
        pooled_u_odds.append(df.loc[te_mask, "avg_under25"].to_numpy(dtype=np.float64))

        for name, p in preds_map.items():
            pooled_preds[name].append(p)
            per_season_rows.append({"season": te_season, "n_matches": len(y_te), "model": name, **_eval_binary(y_te, p)})

    y_pool = np.concatenate(pooled_y)
    o_odds = np.concatenate(pooled_o_odds)
    u_odds = np.concatenate(pooled_u_odds)
    p_mkt_pool = np.concatenate(pooled_preds["ou25_market_baseline"])

    summary_rows = []
    for name, p_list in pooled_preds.items():
        p_pool = np.concatenate(p_list)
        summary_rows.append({"model": name, "n_matches": len(y_pool), **_eval_binary(y_pool, p_pool)})

    summary_df = pd.DataFrame(summary_rows).sort_values("log_loss").reset_index(drop=True)
    per_season_df = pd.DataFrame(per_season_rows)

    roi_df = pd.concat(
        [
            _eval_ou25_roi(y_pool, np.concatenate(pooled_preds["ou25_fundamental_only"]), p_mkt_pool, o_odds, u_odds, "ou25_fundamental_only"),
            _eval_ou25_roi(y_pool, np.concatenate(pooled_preds["ou25_blend"]), p_mkt_pool, o_odds, u_odds, "ou25_blend"),
        ],
        ignore_index=True,
    )

    out_dir = resolve_path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    summary_df.to_csv(out_dir / "ou25_backtest_summary.csv", index=False)
    per_season_df.to_csv(out_dir / "ou25_backtest_per_season.csv", index=False)
    roi_df.to_csv(out_dir / "ou25_value_roi.csv", index=False)

    print("=== Over/Under 2.5 Goals Walk-Forward Summary (2019/20 - 2026/27, 2,810 matches) ===")
    print(summary_df.to_string(index=False, float_format=lambda x: f"{x:.4f}"))

    print("\n=== Per-Season O/U 2.5 Log-Loss ===")
    print(per_season_df.pivot(index="season", columns="model", values="log_loss").to_string(float_format=lambda x: f"{x:.4f}"))

    print("\n=== Simulated Flat-Stake Value ROI (at Market Average O/U 2.5 Odds) ===")
    print(roi_df.to_string(index=False, float_format=lambda x: f"{x:+.4f}" if x < 0 else f"{x:.4f}"))


if __name__ == "__main__":
    main()
