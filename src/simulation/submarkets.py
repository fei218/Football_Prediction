"""Over/Under 2.5 Goals and Asian Handicap (including quarter-ball) backtest engines."""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy.stats import poisson

from src.simulation.strategies import INITIAL_BANKROLL, _downsample_curve

GOALS_GRID = np.arange(9)
GH_GRID, GA_GRID = np.meshgrid(GOALS_GRID, GOALS_GRID, indexing="ij")
TOT_GRID = GH_GRID + GA_GRID
GD_GRID = GH_GRID - GA_GRID


def _poisson_matrix(lam: float, mu: float) -> np.ndarray:
    mat = np.outer(poisson.pmf(GOALS_GRID, max(lam, 0.1)), poisson.pmf(GOALS_GRID, max(mu, 0.1)))
    s = mat.sum()
    return mat / s if s > 0 else mat


def _settle_ah_half(gd: float, line: float, odds: float, side: str) -> float:
    """Return net profit multiplier per $1 staked for a single half-line (or whole-line) AH bet."""
    margin = (gd + line) if side == "H" else (-gd - line)
    if margin > 0:
        return odds - 1.0
    if margin == 0:
        return 0.0
    return -1.0


def settle_asian_handicap(home_goals: int, away_goals: int, ah_line: float, odds: float, side: str) -> float:
    """Exact Asian Handicap settlement supporting quarter-balls (-0.25, -0.75, +0.25, etc.)."""
    gd = float(home_goals - away_goals)
    rem = abs(ah_line * 4.0) % 2.0
    if abs(rem - 1.0) < 1e-6:
        # Quarter-ball splits stake 50/50 into (line - 0.25) and (line + 0.25)
        r1 = _settle_ah_half(gd, ah_line - 0.25, odds, side)
        r2 = _settle_ah_half(gd, ah_line + 0.25, odds, side)
        return 0.5 * (r1 + r2)
    return _settle_ah_half(gd, ah_line, odds, side)


def expected_ah_return(mat: np.ndarray, ah_line: float, odds: float, side: str) -> float:
    """Compute exact expected net return (EV per $1 staked) under the Poisson scoreline matrix."""
    rem = abs(ah_line * 4.0) % 2.0
    lines = [ah_line - 0.25, ah_line + 0.25] if abs(rem - 1.0) < 1e-6 else [ah_line]
    ev_total = 0.0
    for ln in lines:
        margin = (GD_GRID + ln) if side == "H" else (-GD_GRID - ln)
        p_win = float(mat[margin > 0].sum())
        p_loss = float(mat[margin < 0].sum())
        ev_total += p_win * (odds - 1.0) - p_loss
    return ev_total / len(lines)


def _finalize_submarket(
    name: str,
    short_name: str,
    key: str,
    color: str,
    description: str,
    initial_bankroll: float,
    bankroll: float,
    total_pnl: float,
    total_staked: float,
    bets: int,
    wins: int,
    max_dd: float,
    odds_vals: list[float],
    edge_vals: list[float],
    bet_returns: list[float],
    curve: list[dict[str, Any]],
) -> dict[str, Any]:
    roi = (total_pnl / total_staked) if total_staked > 0 else 0.0
    bankroll_ret = (bankroll - initial_bankroll) / initial_bankroll
    win_rate = (wins / bets) if bets > 0 else 0.0
    sharpe = 0.0
    if len(bet_returns) >= 5 and float(np.std(bet_returns)) > 1e-9:
        sharpe = float(np.mean(bet_returns) / np.std(bet_returns) * np.sqrt(len(bet_returns)))
    return {
        "key": key,
        "name": name,
        "short_name": short_name,
        "color": color,
        "description": description,
        "initial_bankroll": initial_bankroll,
        "final_equity": round(bankroll, 2),
        "total_pnl": round(total_pnl, 2),
        "bankroll_return": round(bankroll_ret * 100, 2),
        "roi": round(roi * 100, 2),
        "bets": bets,
        "wins": wins,
        "win_rate": round(win_rate * 100, 1),
        "total_staked": round(total_staked, 2),
        "max_drawdown": round(max_dd * 100, 2),
        "avg_odds": round(float(np.mean(odds_vals)), 2) if odds_vals else 0.0,
        "avg_edge": round(float(np.mean(edge_vals)) * 100, 2) if edge_vals else 0.0,
        "avg_clv": None,
        "sharpe": round(sharpe, 2),
        "curve": _downsample_curve(curve, max_points=140),
        "trades": [],
    }


def simulate_ou25_backtest(
    records: list[dict[str, Any]],
    period: str,
    n_seasons: int,
    initial_bankroll: float = INITIAL_BANKROLL,
) -> dict[str, Any]:
    """Backtest 3 quant strategies on the Over/Under 2.5 Goals sub-market."""
    valid = [
        r for r in records
        if np.isfinite(r.get("over25", np.nan)) and np.isfinite(r.get("under25", np.nan))
        and r["over25"] > 1.05 and r["under25"] > 1.05
    ]
    overround = float(np.mean([1.0 / r["over25"] + 1.0 / r["under25"] - 1.0 for r in valid]) * 100.0) if valid else 0.0

    specs = [
        ("ou_value", "OU-S1 · 双轨 DC 价值派", "DC 大小球价值", "#10b981", "当双轨 Dixon-Coles 泊松概率相对市场大小球赔率存在 EV ≥ +2% 时，按净值 1% 下注。"),
        ("ou_agent", "OU-S2 · 战术 Agent (大小球)", "大小球 Agent", "#a855f7", "结合双轨 DC 预期总进球、高置信阈值（≥56%）与正向期望过滤，动态 1.2% 仓位下注。"),
        ("ou_benchmark", "OU-S3 · 市场热门对照组", "大小球对照组", "#94a3b8", "对照组：每场无脑买入大小球盘口赔率更低（隐含概率更高）的一边，1% 动态平注。"),
    ]

    strategies_out = []
    for key, name, short_name, color, desc in specs:
        bankroll = float(initial_bankroll)
        peak = bankroll
        max_dd = 0.0
        total_staked = total_pnl = 0.0
        bets = wins = 0
        odds_vals, edge_vals, bet_returns = [], [], []
        curve = [{"label": "初始", "equity": round(bankroll, 2)}]

        for r in valid:
            mat = _poisson_matrix(r["dc_lam"], r["dc_mu"])
            p_over = float(mat[TOT_GRID >= 3].sum())
            p_under = 1.0 - p_over
            o_over, o_under = float(r["over25"]), float(r["under25"])
            ev_over, ev_under = p_over * o_over - 1.0, p_under * o_under - 1.0

            pick = None
            stake_frac = 0.01
            if key == "ou_value":
                if ev_over >= 0.02 and ev_over >= ev_under:
                    pick = ("O", o_over, ev_over)
                elif ev_under >= 0.02:
                    pick = ("U", o_under, ev_under)
            elif key == "ou_agent":
                stake_frac = 0.012
                if p_over >= 0.56 and ev_over >= 0.0:
                    pick = ("O", o_over, ev_over)
                elif p_under >= 0.56 and ev_under >= 0.0:
                    pick = ("U", o_under, ev_under)
            else:
                pick = ("O", o_over, ev_over) if o_over <= o_under else ("U", o_under, ev_under)

            if pick is None or bankroll < 20.0:
                curve.append({"label": r["date"], "equity": bankroll})
                continue

            side, odds, edge = pick
            stake = round(max(10.0, min(bankroll, bankroll * stake_frac)), 2)
            actual_over = (r["home_goals"] + r["away_goals"]) >= 3
            won = (side == "O" and actual_over) or (side == "U" and not actual_over)
            pnl = round(stake * (odds - 1.0), 2) if won else round(-stake, 2)

            bets += 1
            if won:
                wins += 1
            total_staked += stake
            total_pnl = round(total_pnl + pnl, 2)
            bankroll = round(bankroll + pnl, 2)
            peak = max(peak, bankroll)
            max_dd = max(max_dd, (peak - bankroll) / peak if peak > 0 else 0.0)
            odds_vals.append(odds)
            edge_vals.append(edge)
            bet_returns.append(pnl / stake)
            curve.append({"label": r["date"], "equity": bankroll})

        strategies_out.append(
            _finalize_submarket(
                name, short_name, key, color, desc,
                initial_bankroll, bankroll, total_pnl, total_staked,
                bets, wins, max_dd, odds_vals, edge_vals, bet_returns, curve,
            )
        )

    best = max(strategies_out, key=lambda s: s["roi"])
    mkt = strategies_out[-1]
    takeaway = (
        f"大小球 O/U 2.5 市场（{len(valid)} 场，平均抽水 {overround:.2f}%）："
        f"「{best['name']}」表现最优（净值 ${best['final_equity']:,.0f}，单注 ROI {best['roi']:+.2f}%，胜率 {best['win_rate']:.1f}%），"
        f"{'跑赢' if best['roi'] > mkt['roi'] else '接近'}对照组（ROI {mkt['roi']:+.2f}%）。"
    )
    return {
        "n_matches": len(valid),
        "n_pending": 0,
        "initial_bankroll": initial_bankroll,
        "period": period,
        "n_seasons": n_seasons,
        "avg_overround": round(overround, 2),
        "odds_source": f"市场均值 O/U 2.5 赔率（平均抽水 {overround:+.2f}%）· 双轨 DC 泊松定价",
        "takeaway": takeaway,
        "strategies": strategies_out,
        "pending_positions": [],
    }


def simulate_ah_backtest(
    records: list[dict[str, Any]],
    period: str,
    n_seasons: int,
    initial_bankroll: float = INITIAL_BANKROLL,
) -> dict[str, Any]:
    """Backtest 3 quant strategies on Pinnacle Asian Handicap (lowest-vig football market)."""
    valid = [
        r for r in records
        if np.isfinite(r.get("ah_line", np.nan))
        and np.isfinite(r.get("ah_h", np.nan))
        and np.isfinite(r.get("ah_a", np.nan))
        and r["ah_h"] > 1.05 and r["ah_a"] > 1.05
    ]
    overround = float(np.mean([1.0 / r["ah_h"] + 1.0 / r["ah_a"] - 1.0 for r in valid]) * 100.0) if valid else 0.0

    specs = [
        ("ah_value", "AH-S1 · 亚盘泊松价值派", "亚盘价值派", "#10b981", "用双轨 Dixon-Coles 精确计算亚盘（含 0.25/0.75 半赢半输）期望收益，EV ≥ +1.5% 时 1% 下注。"),
        ("ah_agent", "AH-S2 · 战术综合 Agent (亚盘)", "亚盘 Agent", "#a855f7", "结合亚盘期望收益（EV ≥ +1%）、纯足球防冷盾与真实 xG 运气回归信号，1.2% 动态下注。"),
        ("ah_benchmark", "AH-S3 · 亚盘让球方对照组", "亚盘对照组", "#94a3b8", "对照组：每场买入亚盘赔率较低一方（低水方），1% 动态平注，检验低抽水市场基准。"),
    ]

    strategies_out = []
    for key, name, short_name, color, desc in specs:
        bankroll = float(initial_bankroll)
        peak = bankroll
        max_dd = 0.0
        total_staked = total_pnl = 0.0
        bets = wins = 0
        odds_vals, edge_vals, bet_returns = [], [], []
        curve = [{"label": "初始", "equity": round(bankroll, 2)}]

        for r in valid:
            mat = _poisson_matrix(r["dc_lam"], r["dc_mu"])
            line, oh, oa = float(r["ah_line"]), float(r["ah_h"]), float(r["ah_a"])
            ev_h = expected_ah_return(mat, line, oh, "H")
            ev_a = expected_ah_return(mat, line, oa, "A")

            pick = None
            stake_frac = 0.01
            if key == "ah_value":
                if ev_h >= 0.015 and ev_h >= ev_a:
                    pick = ("H", oh, ev_h)
                elif ev_a >= 0.015:
                    pick = ("A", oa, ev_a)
            elif key == "ah_agent":
                stake_frac = 0.012
                ctx = r.get("context") or {}
                luck = float(ctx.get("fpl_luck_diff_15", 0.0) or 0.0)
                rest = float(ctx.get("rest_days_diff", 0.0) or 0.0)
                # Prefer side with positive EV and favorable or non-negative context
                if ev_h >= 0.01 and ev_h >= ev_a and (r["fundamental"]["H"] - r["mkt"]["H"] >= -0.03) and (-luck + 0.05 * rest >= -0.20):
                    pick = ("H", oh, ev_h)
                elif ev_a >= 0.01 and (r["fundamental"]["A"] - r["mkt"]["A"] >= -0.03) and (luck - 0.05 * rest >= -0.20):
                    pick = ("A", oa, ev_a)
            else:
                pick = ("H", oh, ev_h) if oh <= oa else ("A", oa, ev_a)

            if pick is None or bankroll < 20.0:
                curve.append({"label": r["date"], "equity": bankroll})
                continue

            side, odds, edge = pick
            stake = round(max(10.0, min(bankroll, bankroll * stake_frac)), 2)
            ret_mult = settle_asian_handicap(r["home_goals"], r["away_goals"], line, odds, side)
            pnl = round(stake * ret_mult, 2)

            bets += 1
            if ret_mult > 0:
                wins += 1
            total_staked += stake
            total_pnl = round(total_pnl + pnl, 2)
            bankroll = round(bankroll + pnl, 2)
            peak = max(peak, bankroll)
            max_dd = max(max_dd, (peak - bankroll) / peak if peak > 0 else 0.0)
            odds_vals.append(odds)
            edge_vals.append(edge)
            bet_returns.append(ret_mult)
            curve.append({"label": r["date"], "equity": bankroll})

        strategies_out.append(
            _finalize_submarket(
                name, short_name, key, color, desc,
                initial_bankroll, bankroll, total_pnl, total_staked,
                bets, wins, max_dd, odds_vals, edge_vals, bet_returns, curve,
            )
        )

    best = max(strategies_out, key=lambda s: s["roi"])
    mkt = strategies_out[-1]
    takeaway = (
        f"亚洲让球盘 AH（{len(valid)} 场 Pinnacle 低水盘口，平均抽水仅 {overround:.2f}%，含 0.25/0.75 半赢半输精确结算）："
        f"「{best['name']}」表现最优（净值 ${best['final_equity']:,.0f}，单注 ROI {best['roi']:+.2f}%），对照组 ROI {mkt['roi']:+.2f}%。"
    )
    return {
        "n_matches": len(valid),
        "n_pending": 0,
        "initial_bankroll": initial_bankroll,
        "period": period,
        "n_seasons": n_seasons,
        "avg_overround": round(overround, 2),
        "odds_source": f"Pinnacle 亚洲让球盘（平均抽水 {overround:+.2f}%）· 精确四分之一盘结算",
        "takeaway": takeaway,
        "strategies": strategies_out,
        "pending_positions": [],
    }
