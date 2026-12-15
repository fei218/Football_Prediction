"""Time-decayed Dixon-Coles (1997) Poisson goal model for football 1X2 probabilities."""

from __future__ import annotations

import numpy as np
from scipy.optimize import minimize
from scipy.stats import poisson


def _tau(x: np.ndarray, y: np.ndarray, lam: np.ndarray, mu: np.ndarray, rho: float) -> np.ndarray:
    """Dixon-Coles low-score correlation adjustment factor."""
    out = np.ones_like(lam, dtype=np.float64)
    m00 = (x == 0) & (y == 0)
    m01 = (x == 0) & (y == 1)
    m10 = (x == 1) & (y == 0)
    m11 = (x == 1) & (y == 1)
    out[m00] = 1.0 - lam[m00] * mu[m00] * rho
    out[m01] = 1.0 + lam[m01] * rho
    out[m10] = 1.0 + mu[m10] * rho
    out[m11] = 1.0 - rho
    return np.clip(out, 1e-6, None)


class DixonColesModel:
    """Fits team attack/defense strengths + home advantage + low-score correlation rho.

    Uses exponential time-decay weights w_i = exp(-xi * days_ago_i) and L2 regularization
    so newly promoted or small-sample teams shrink cleanly toward league average (0.0).
    """

    def __init__(
        self,
        xi: float = 0.0018,
        l2_reg: float = 0.015,
        max_goals: int = 9,
    ) -> None:
        self.xi = float(xi)
        self.l2_reg = float(l2_reg)
        self.max_goals = int(max_goals)
        self.teams_: list[str] = []
        self.team_to_idx_: dict[str, int] = {}
        self.attack_: np.ndarray = np.array([])
        self.defense_: np.ndarray = np.array([])
        self.home_adv_: float = 0.25
        self.intercept_: float = 0.20
        self.rho_: float = -0.05

    def fit(
        self,
        home_teams: np.ndarray,
        away_teams: np.ndarray,
        home_goals: np.ndarray,
        away_goals: np.ndarray,
        days_ago: np.ndarray,
        use_rho: bool = True,
    ) -> "DixonColesModel":
        teams = sorted(set(home_teams.tolist()) | set(away_teams.tolist()))
        self.teams_ = teams
        self.team_to_idx_ = {t: i for i, t in enumerate(teams)}
        n_teams = len(teams)

        h_idx = np.array([self.team_to_idx_[t] for t in home_teams], dtype=np.int64)
        a_idx = np.array([self.team_to_idx_[t] for t in away_teams], dtype=np.int64)
        hg = np.asarray(home_goals, dtype=np.float64)
        ag = np.asarray(away_goals, dtype=np.float64)
        weights = np.exp(-self.xi * np.clip(days_ago, 0.0, None))
        w_sum = float(weights.sum()) + 1e-12

        # Parameters: [attack (n_teams), defense (n_teams), home_adv, intercept, rho]
        def obj_and_grad(params: np.ndarray) -> tuple[float, np.ndarray]:
            att = params[:n_teams]
            dfn = params[n_teams : 2 * n_teams]
            home_adv = params[2 * n_teams]
            intercept = params[2 * n_teams + 1]
            rho = params[2 * n_teams + 2] if use_rho else 0.0

            log_lam = np.clip(intercept + home_adv + att[h_idx] - dfn[a_idx], -3.0, 3.0)
            log_mu = np.clip(intercept + att[a_idx] - dfn[h_idx], -3.0, 3.0)
            lam = np.exp(log_lam)
            mu = np.exp(log_mu)

            # Poisson negative log-likelihood (ignoring constant log(k!) term)
            nll_vec = (lam - hg * log_lam) + (mu - ag * log_mu)
            if use_rho:
                tau = _tau(hg, ag, lam, mu, rho)
                nll_vec = nll_vec - np.log(tau)

            loss = float(np.dot(weights, nll_vec) / w_sum)
            reg = 0.5 * self.l2_reg * (np.sum(att * att) + np.sum(dfn * dfn)) + 0.05 * (rho * rho)
            total_loss = loss + reg

            # Analytical gradients for Poisson part (rho uses finite-diff fallback if enabled)
            d_log_lam = weights * (lam - hg) / w_sum
            d_log_mu = weights * (mu - ag) / w_sum

            g_att = np.zeros(n_teams, dtype=np.float64)
            g_dfn = np.zeros(n_teams, dtype=np.float64)
            np.add.at(g_att, h_idx, d_log_lam)
            np.add.at(g_att, a_idx, d_log_mu)
            np.add.at(g_dfn, a_idx, -d_log_lam)
            np.add.at(g_dfn, h_idx, -d_log_mu)

            g_att += self.l2_reg * att
            g_dfn += self.l2_reg * dfn
            g_home = float(np.sum(d_log_lam))
            g_int = float(np.sum(d_log_lam) + np.sum(d_log_mu))
            g_rho = 0.1 * rho

            if use_rho:
                # Add exact gradient of -log(tau) w.r.t. rho, log_lam, log_mu
                m00 = (hg == 0) & (ag == 0)
                m01 = (hg == 0) & (ag == 1)
                m10 = (hg == 1) & (ag == 0)
                m11 = (hg == 1) & (ag == 1)
                tau = _tau(hg, ag, lam, mu, rho)
                dtau_drho = np.zeros_like(lam)
                dtau_drho[m00] = -lam[m00] * mu[m00]
                dtau_drho[m01] = lam[m01]
                dtau_drho[m10] = mu[m10]
                dtau_drho[m11] = -1.0
                g_rho += float(-np.dot(weights, dtau_drho / tau) / w_sum)

                dtau_dl = np.zeros_like(lam)
                dtau_dl[m00] = -lam[m00] * mu[m00] * rho
                dtau_dl[m01] = lam[m01] * rho
                dl_extra = -weights * (dtau_dl / tau) / w_sum

                dtau_dm = np.zeros_like(mu)
                dtau_dm[m00] = -lam[m00] * mu[m00] * rho
                dtau_dm[m10] = mu[m10] * rho
                dm_extra = -weights * (dtau_dm / tau) / w_sum

                np.add.at(g_att, h_idx, dl_extra)
                np.add.at(g_att, a_idx, dm_extra)
                np.add.at(g_dfn, a_idx, -dl_extra)
                np.add.at(g_dfn, h_idx, -dm_extra)
                g_home += float(np.sum(dl_extra))
                g_int += float(np.sum(dl_extra) + np.sum(dm_extra))

            grad = np.concatenate([g_att, g_dfn, [g_home, g_int, g_rho]])
            return total_loss, grad

        x0 = np.zeros(2 * n_teams + 3, dtype=np.float64)
        x0[2 * n_teams] = 0.25  # home_adv
        x0[2 * n_teams + 1] = 0.20  # intercept
        x0[2 * n_teams + 2] = -0.05 if use_rho else 0.0

        bounds = [(None, None)] * (2 * n_teams + 2) + [(-0.25, 0.25)]
        res = minimize(obj_and_grad, x0, method="L-BFGS-B", jac=True, bounds=bounds)

        self.attack_ = res.x[:n_teams]
        self.defense_ = res.x[n_teams : 2 * n_teams]
        self.home_adv_ = float(res.x[2 * n_teams])
        self.intercept_ = float(res.x[2 * n_teams + 1])
        self.rho_ = float(res.x[2 * n_teams + 2]) if use_rho else 0.0
        return self

    def predict_match(self, home_team: str, away_team: str) -> tuple[float, float, float, float, float]:
        """Return (P(H), P(D), P(A), expected_home_goals, expected_away_goals)."""
        # Newly promoted / unseen team defaults to slightly below average (-0.12 attack, -0.12 defense)
        att_h = self.attack_[self.team_to_idx_[home_team]] if home_team in self.team_to_idx_ else -0.12
        dfn_h = self.defense_[self.team_to_idx_[home_team]] if home_team in self.team_to_idx_ else -0.12
        att_a = self.attack_[self.team_to_idx_[away_team]] if away_team in self.team_to_idx_ else -0.12
        dfn_a = self.defense_[self.team_to_idx_[away_team]] if away_team in self.team_to_idx_ else -0.12

        lam = float(np.exp(np.clip(self.intercept_ + self.home_adv_ + att_h - dfn_a, -3.0, 3.0)))
        mu = float(np.exp(np.clip(self.intercept_ + att_a - dfn_h, -3.0, 3.0)))

        g = np.arange(self.max_goals + 1)
        p_h = poisson.pmf(g, lam)
        p_a = poisson.pmf(g, mu)
        mat = np.outer(p_h, p_a)

        # Apply Dixon-Coles low-score correlation adjustment
        if self.rho_ != 0.0:
            mat[0, 0] *= max(1.0 - lam * mu * self.rho_, 1e-6)
            mat[0, 1] *= max(1.0 + lam * self.rho_, 1e-6)
            mat[1, 0] *= max(1.0 + mu * self.rho_, 1e-6)
            mat[1, 1] *= max(1.0 - self.rho_, 1e-6)
        mat = mat / mat.sum()

        prob_h = float(np.tril(mat, -1).sum())
        prob_d = float(np.trace(mat))
        prob_a = float(np.triu(mat, 1).sum())
        return prob_h, prob_d, prob_a, lam, mu
