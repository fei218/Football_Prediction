"""Market-Prior Residual Learning & Market-Fundamental Blending models (V2)."""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from src.models.base import BaseMatchModel
from src.models.baseline import PROB_SOURCES

EPS = 1e-6


def _softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - logits.max(axis=1, keepdims=True)
    exps = np.exp(shifted)
    return exps / exps.sum(axis=1, keepdims=True)


class MarketResidualLogitModel(BaseMatchModel):
    """Starts from de-vigged market log-probabilities as a fixed prior (offset)
    and learns heavily regularized residual adjustments from additional features.

    logits(x) = tau * log(p_market) + X_extra @ W + b
    When l2_reg -> inf, the model smoothly reduces to the exact market baseline.
    """

    def __init__(
        self,
        prob_source: str = "pinnacle_power",
        selected_features: list[str] | None = None,
        l2_reg: float = 0.05,
        bias_reg: float = 0.1,
        tau_reg: float = 1.0,
        auto_tune_reg: bool = True,
        reg_grid: list[float] | None = None,
        **kwargs,
    ) -> None:
        super().__init__(
            prob_source=prob_source,
            selected_features=selected_features,
            l2_reg=l2_reg,
            bias_reg=bias_reg,
            tau_reg=tau_reg,
            auto_tune_reg=auto_tune_reg,
            reg_grid=reg_grid,
            **kwargs,
        )
        if prob_source not in PROB_SOURCES:
            raise ValueError(f"Unknown prob_source '{prob_source}'")
        self.prob_cols = PROB_SOURCES[prob_source]
        self.selected_features = selected_features
        self.l2_reg = float(l2_reg)
        self.bias_reg = float(bias_reg)
        self.tau_reg = float(tau_reg)
        self.auto_tune_reg = bool(auto_tune_reg)
        self.reg_grid = reg_grid or [0.02, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 10.0]

        self.imputer = SimpleImputer(strategy="median")
        self.scaler = StandardScaler()
        self.tau_: float = 1.0
        self.W_: np.ndarray | None = None
        self.b_: np.ndarray | None = None
        self.best_reg_: float = self.l2_reg

    def _get_log_prior(self, X: pd.DataFrame) -> np.ndarray:
        p = X[self.prob_cols].to_numpy(dtype=np.float64)
        p = np.clip(p, EPS, 1.0 - EPS)
        p = p / p.sum(axis=1, keepdims=True)
        return np.log(p)

    def _fit_with_reg(
        self,
        log_prior: np.ndarray,
        Xs: np.ndarray,
        y: np.ndarray,
        l2_reg: float,
    ) -> tuple[float, np.ndarray, np.ndarray]:
        n, d = Xs.shape
        n_classes = 3
        y_onehot = np.zeros((n, n_classes), dtype=np.float64)
        y_onehot[np.arange(n), y] = 1.0

        def obj_and_grad(theta: np.ndarray) -> tuple[float, np.ndarray]:
            tau = theta[0]
            b = theta[1 : 1 + n_classes]
            W = theta[1 + n_classes :].reshape(d, n_classes)

            logits = tau * log_prior + Xs @ W + b
            probs = _softmax(logits)

            # Negative log-likelihood + L2 regularization centered at (tau=1, W=0, b=0)
            nll = -np.mean(np.log(np.clip(probs[np.arange(n), y], 1e-12, 1.0)))
            reg = (
                0.5 * l2_reg * np.sum(W * W)
                + 0.5 * self.bias_reg * np.sum(b * b)
                + 0.5 * self.tau_reg * (tau - 1.0) ** 2
            )
            loss = float(nll + reg)

            diff = (probs - y_onehot) / n  # (n, 3)
            grad_tau = float(np.sum(diff * log_prior) + self.tau_reg * (tau - 1.0))
            grad_b = diff.sum(axis=0) + self.bias_reg * b
            grad_W = Xs.T @ diff + l2_reg * W

            grad = np.concatenate([[grad_tau], grad_b, grad_W.ravel()])
            return loss, grad

        theta0 = np.zeros(1 + n_classes + d * n_classes, dtype=np.float64)
        theta0[0] = 1.0
        res = minimize(obj_and_grad, theta0, method="L-BFGS-B", jac=True)
        tau = float(res.x[0])
        b = res.x[1 : 1 + n_classes].copy()
        W = res.x[1 + n_classes :].reshape(d, n_classes).copy()
        return tau, W, b

    def fit(
        self,
        X: pd.DataFrame,
        y: np.ndarray,
        feature_columns: list[str] | None = None,
    ) -> "MarketResidualLogitModel":
        if self.selected_features is not None:
            self.feature_columns = [c for c in self.selected_features if c in X.columns]
        else:
            self.feature_columns = list(feature_columns) if feature_columns is not None else list(X.columns)

        log_prior = self._get_log_prior(X)
        X_raw = X[self.feature_columns].to_numpy(dtype=np.float64)

        best_reg = self.l2_reg
        if self.auto_tune_reg and len(X) >= 400:
            # Strict chronological inner validation (last 20% of training window)
            split = int(len(X) * 0.8)
            imp_cv = SimpleImputer(strategy="median")
            sc_cv = StandardScaler()
            Xs_tr = sc_cv.fit_transform(imp_cv.fit_transform(X_raw[:split]))
            Xs_va = sc_cv.transform(imp_cv.transform(X_raw[split:]))
            lp_tr, lp_va = log_prior[:split], log_prior[split:]
            y_tr, y_va = y[:split], y[split:]

            best_val_loss = float("inf")
            for reg in self.reg_grid:
                tau, W, b = self._fit_with_reg(lp_tr, Xs_tr, y_tr, reg)
                probs_va = _softmax(tau * lp_va + Xs_va @ W + b)
                val_loss = float(-np.mean(np.log(np.clip(probs_va[np.arange(len(y_va)), y_va], 1e-12, 1.0))))
                if val_loss < best_val_loss:
                    best_val_loss = val_loss
                    best_reg = float(reg)

        self.best_reg_ = best_reg
        Xs_full = self.scaler.fit_transform(self.imputer.fit_transform(X_raw))
        self.tau_, self.W_, self.b_ = self._fit_with_reg(log_prior, Xs_full, y, best_reg)
        return self

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        assert self.W_ is not None and self.b_ is not None
        log_prior = self._get_log_prior(X)
        Xs = self.scaler.transform(self.imputer.transform(X[self.feature_columns].to_numpy(dtype=np.float64)))
        return _softmax(self.tau_ * log_prior + Xs @ self.W_ + self.b_)


class MarketFundamentalBlendModel(BaseMatchModel):
    """Convex probability blend of Market Baseline and a pure Fundamental (zero-odds) model.

    Learns the optimal blend weight alpha in [0, 1] chronologically on the inner validation tail:
    p = alpha * p_market + (1 - alpha) * p_fundamental
    """

    def __init__(
        self,
        prob_source: str = "pinnacle_power",
        fundamental_features: list[str] | None = None,
        C: float = 0.1,
        **kwargs,
    ) -> None:
        super().__init__(
            prob_source=prob_source,
            fundamental_features=fundamental_features,
            C=C,
            **kwargs,
        )
        self.prob_cols = PROB_SOURCES[prob_source]
        self.fundamental_features = fundamental_features or []
        self.C = float(C)
        self.fund_pipe = Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                ("clf", LogisticRegression(C=self.C, max_iter=1000, random_state=42)),
            ]
        )
        self.alpha_: float = 1.0

    def _get_market_probs(self, X: pd.DataFrame) -> np.ndarray:
        p = X[self.prob_cols].to_numpy(dtype=np.float64)
        p = np.clip(p, EPS, 1.0 - EPS)
        return p / p.sum(axis=1, keepdims=True)

    def fit(
        self,
        X: pd.DataFrame,
        y: np.ndarray,
        feature_columns: list[str] | None = None,
    ) -> "MarketFundamentalBlendModel":
        self.feature_columns = [c for c in self.fundamental_features if c in X.columns]
        split = int(len(X) * 0.75)

        # Fit fundamental model on first 75% to tune blend weight alpha on last 25%
        temp_pipe = Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                ("clf", LogisticRegression(C=self.C, max_iter=1000, random_state=42)),
            ]
        )
        temp_pipe.fit(X[self.feature_columns].iloc[:split], y[:split])
        p_fund_va = temp_pipe.predict_proba(X[self.feature_columns].iloc[split:])
        p_mkt_va = self._get_market_probs(X.iloc[split:])
        y_va = y[split:]

        best_alpha = 1.0
        best_loss = float("inf")
        for alpha in np.linspace(0.5, 1.0, 51):
            p_mix = alpha * p_mkt_va + (1.0 - alpha) * p_fund_va
            loss = float(-np.mean(np.log(np.clip(p_mix[np.arange(len(y_va)), y_va], 1e-12, 1.0))))
            if loss < best_loss:
                best_loss = loss
                best_alpha = float(alpha)

        self.alpha_ = best_alpha
        self.fund_pipe.fit(X[self.feature_columns], y)
        return self

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        p_mkt = self._get_market_probs(X)
        p_fund = self.fund_pipe.predict_proba(X[self.feature_columns])
        p = self.alpha_ * p_mkt + (1.0 - self.alpha_) * p_fund
        return p / p.sum(axis=1, keepdims=True)


class MultiSourceBlendModel(BaseMatchModel):
    """Learns optimal convex log-linear / linear blend across multiple probability sources
    (e.g., Pinnacle Opening + Market Avg + Dixon-Coles + Fundamental LogReg).
    """

    def __init__(
        self,
        prob_sources: list[str],
        fundamental_features: list[str] | None = None,
        C: float = 0.05,
        mode: str = "linear",  # "linear" or "log_pool"
        **kwargs,
    ) -> None:
        super().__init__(
            prob_sources=prob_sources,
            fundamental_features=fundamental_features,
            C=C,
            mode=mode,
            **kwargs,
        )
        self.prob_sources = list(prob_sources)
        self.fundamental_features = fundamental_features or []
        self.C = float(C)
        self.mode = mode
        self.weights_: np.ndarray = np.array([])
        self.fund_pipe: Pipeline | None = None

    def _extract_source_probs(self, X: pd.DataFrame, pipe: Pipeline | None) -> list[np.ndarray]:
        mats: list[np.ndarray] = []
        for src in self.prob_sources:
            cols = PROB_SOURCES[src]
            p = np.clip(X[cols].to_numpy(dtype=np.float64), EPS, 1.0 - EPS)
            mats.append(p / p.sum(axis=1, keepdims=True))
        if pipe is not None and self.feature_columns:
            p_f = np.clip(pipe.predict_proba(X[self.feature_columns]), EPS, 1.0 - EPS)
            mats.append(p_f / p_f.sum(axis=1, keepdims=True))
        return mats

    def _combine(self, mats: list[np.ndarray], weights: np.ndarray) -> np.ndarray:
        if self.mode == "log_pool":
            log_mix = sum(w * np.log(m) for w, m in zip(weights, mats))
            return _softmax(log_mix)
        mix = sum(w * m for w, m in zip(weights, mats))
        return mix / mix.sum(axis=1, keepdims=True)

    def fit(
        self,
        X: pd.DataFrame,
        y: np.ndarray,
        feature_columns: list[str] | None = None,
    ) -> "MultiSourceBlendModel":
        self.feature_columns = [c for c in self.fundamental_features if c in X.columns]
        split = int(len(X) * 0.75)

        temp_pipe: Pipeline | None = None
        if self.feature_columns:
            temp_pipe = Pipeline(
                [
                    ("imputer", SimpleImputer(strategy="median")),
                    ("scaler", StandardScaler()),
                    ("clf", LogisticRegression(C=self.C, max_iter=1000, random_state=42)),
                ]
            )
            temp_pipe.fit(X[self.feature_columns].iloc[:split], y[:split])

        mats_va = self._extract_source_probs(X.iloc[split:], temp_pipe)
        y_va = y[split:]
        k = len(mats_va)

        def loss_fn(raw_w: np.ndarray) -> float:
            w = np.exp(raw_w - np.max(raw_w))
            w = w / w.sum()
            p = self._combine(mats_va, w)
            return float(-np.mean(np.log(np.clip(p[np.arange(len(y_va)), y_va], 1e-12, 1.0))))

        res = minimize(loss_fn, np.zeros(k, dtype=np.float64), method="Nelder-Mead")
        w = np.exp(res.x - np.max(res.x))
        self.weights_ = w / w.sum()

        if self.feature_columns:
            self.fund_pipe = Pipeline(
                [
                    ("imputer", SimpleImputer(strategy="median")),
                    ("scaler", StandardScaler()),
                    ("clf", LogisticRegression(C=self.C, max_iter=1000, random_state=42)),
                ]
            )
            self.fund_pipe.fit(X[self.feature_columns], y)
        return self

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        mats = self._extract_source_probs(X, self.fund_pipe)
        return self._combine(mats, self.weights_)
