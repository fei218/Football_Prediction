"""Pure quantitative betting strategies and bankroll simulation engine (1X2 main market)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

INITIAL_BANKROLL = 10000.0
SIDES = ("H", "D", "A")
SIDE_CN = {"H": "主胜", "D": "平局", "A": "客胜"}


@dataclass(frozen=True)
class BetDecision:
    side: str
    odds: float
    model_prob: float
    mkt_prob: float
    edge: float
    stake: float
    reason: str


class BaseStrategy:
    key: str = ""
    name: str = ""
    short_name: str = ""
    color: str = "#2e5cff"
    description: str = ""

    def decide(self, rec: dict[str, Any], bankroll: float, initial_bankroll: float) -> BetDecision | None:
        raise NotImplementedError


class KellyEVStrategy(BaseStrategy):
    """S1: Quarter-Kelly sizing on positive-EV edges (V5 probability * odds - 1 >= 2%)."""

    key = "kelly_ev"
    name = "S1 · 凯利价值派"
    short_name = "凯利价值 (1/4 Kelly)"
    color = "#10b981"
    description = "仅当 V5 融合期望收益 EV ≥ +2% 且胜率 ≥ 20% 时，按 1/4 凯利动态仓位下单（单场上限 5%）。"

    def __init__(self, min_ev: float = 0.02, min_prob: float = 0.25, kelly_frac: float = 0.25, max_frac: float = 0.03) -> None:
        self.min_ev = min_ev
        self.min_prob = min_prob
        self.kelly_frac = kelly_frac
        self.max_frac = max_frac

    def decide(self, rec: dict[str, Any], bankroll: float, initial_bankroll: float) -> BetDecision | None:
        if bankroll < 20.0:
            return None
        best: BetDecision | None = None
        for s in SIDES:
            odds = float(rec["odds"][s])
            p_v5 = float(rec["hybrid"][s])
            p_mkt = float(rec["mkt"][s])
            if not np.isfinite(odds) or odds <= 1.05:
                continue
            ev = p_v5 * odds - 1.0
            if ev >= self.min_ev and p_v5 >= self.min_prob:
                full_kelly = ev / (odds - 1.0)
                frac = min(self.max_frac, max(0.0, full_kelly * self.kelly_frac))
                stake = round(min(bankroll, bankroll * frac), 2)
                if stake >= 10.0 and (best is None or ev > best.edge):
                    best = BetDecision(
                        side=s,
                        odds=odds,
                        model_prob=p_v5,
                        mkt_prob=p_mkt,
                        edge=ev,
                        stake=stake,
                        reason=f"正期望 EV {ev*100:+.1f}% · 1/4 Kelly",
                    )
        return best


class FlatFavoriteStrategy(BaseStrategy):
    """S2: Fixed 2% flat stake on high-confidence favorites (V5 >= 50%)."""

    key = "flat_favorite"
    name = "S2 · 稳健基线平注"
    short_name = "50% 基线平注"
    color = "#2e5cff"
    description = "遵循 50% 稳健基线：仅在主胜或客胜 V5 概率 ≥ 50% 时，按当前净值的 1% 动态平注。"

    def __init__(self, min_prob: float = 0.50, stake_frac: float = 0.01) -> None:
        self.min_prob = min_prob
        self.stake_frac = stake_frac

    def decide(self, rec: dict[str, Any], bankroll: float, initial_bankroll: float) -> BetDecision | None:
        if bankroll < 20.0:
            return None
        ph, pa = float(rec["hybrid"]["H"]), float(rec["hybrid"]["A"])
        side = "H" if ph >= pa else "A"
        p_v5 = ph if side == "H" else pa
        if p_v5 < self.min_prob:
            return None
        odds = float(rec["odds"][side])
        p_mkt = float(rec["mkt"][side])
        if not np.isfinite(odds) or odds <= 1.05:
            return None
        stake = round(max(10.0, min(bankroll, bankroll * self.stake_frac)), 2)
        ev = p_v5 * odds - 1.0
        return BetDecision(
            side=side,
            odds=odds,
            model_prob=p_v5,
            mkt_prob=p_mkt,
            edge=ev,
            stake=stake,
            reason=f"{SIDE_CN[side]}概率 {p_v5*100:.1f}% ≥ 50% 稳健线",
        )


class ContrarianFundamentalStrategy(BaseStrategy):
    """S3: Bet on outcomes where Pure Football V5 exceeds Market probability by >= +5%."""

    key = "contrarian_fund"
    name = "S3 · 逆向基本面派"
    short_name = "纯足球分歧价值"
    color = "#f59e0b"
    description = "专抓 V5 纯足球比市场去水概率高出 ≥ +5% 且赔率 ≤ 5.5 的被低估选项，按当前净值的 0.75% 下注。"

    def __init__(self, min_div: float = 0.05, max_odds: float = 5.5, stake_frac: float = 0.0075) -> None:
        self.min_div = min_div
        self.max_odds = max_odds
        self.stake_frac = stake_frac

    def decide(self, rec: dict[str, Any], bankroll: float, initial_bankroll: float) -> BetDecision | None:
        if bankroll < 20.0:
            return None
        best: BetDecision | None = None
        best_div = self.min_div
        for s in SIDES:
            odds = float(rec["odds"][s])
            p_fnd = float(rec["fundamental"][s])
            p_mkt = float(rec["mkt"][s])
            p_v5 = float(rec["hybrid"][s])
            if not np.isfinite(odds) or odds <= 1.05 or odds > self.max_odds:
                continue
            div = p_fnd - p_mkt
            if div >= best_div:
                best_div = div
                stake = round(max(10.0, min(bankroll, bankroll * self.stake_frac)), 2)
                best = BetDecision(
                    side=s,
                    odds=odds,
                    model_prob=p_v5,
                    mkt_prob=p_mkt,
                    edge=p_v5 * odds - 1.0,
                    stake=stake,
                    reason=f"纯足球高于市场 {div*100:+.1f}%",
                )
        return best


class MarketBenchmarkStrategy(BaseStrategy):
    """S4: Control group — always flat-bet 2% on the market's highest-probability outcome."""

    key = "market_benchmark"
    name = "S4 · 市场热门对照组"
    short_name = "市场随大流基准"
    color = "#94a3b8"
    description = "对照组：每场无脑买入市场隐含概率最高的一方，按当前净值的 1% 下注，用来检验是否真跑赢大盘。"

    def __init__(self, stake_frac: float = 0.01) -> None:
        self.stake_frac = stake_frac

    def decide(self, rec: dict[str, Any], bankroll: float, initial_bankroll: float) -> BetDecision | None:
        if bankroll < 20.0:
            return None
        side = max(SIDES, key=lambda s: float(rec["mkt"][s]))
        odds = float(rec["odds"][side])
        p_mkt = float(rec["mkt"][side])
        p_v5 = float(rec["hybrid"][side])
        if not np.isfinite(odds) or odds <= 1.05:
            return None
        stake = round(max(10.0, min(bankroll, bankroll * self.stake_frac)), 2)
        return BetDecision(
            side=side,
            odds=odds,
            model_prob=p_v5,
            mkt_prob=p_mkt,
            edge=p_v5 * odds - 1.0,
            stake=stake,
            reason=f"市场最高概率 {p_mkt*100:.1f}%",
        )


class TacticalAgentStrategy(BaseStrategy):
    """S5: Context-aware multi-factor tactical decision agent (anti-trap + rest + xG luck regression)."""

    key = "tactical_agent"
    name = "S5 · 战术综合 Agent"
    short_name = "战术综合 Agent"
    color = "#a855f7"
    description = "多维上下文决策 Agent：避开长尾冷门（胜率≥42%）、启用纯足球防冷盾（基本面低估超过-4%直接弃权），并叠加体能休息优势与真实 xG 运气回归信号动态分档下注。"

    def decide(self, rec: dict[str, Any], bankroll: float, initial_bankroll: float) -> BetDecision | None:
        if bankroll < 20.0:
            return None
        ph, pa = float(rec["hybrid"]["H"]), float(rec["hybrid"]["A"])
        side = "H" if ph >= pa else "A"
        p_v5 = ph if side == "H" else pa
        if p_v5 < 0.42:
            return None

        odds = float(rec["odds"][side])
        p_mkt = float(rec["mkt"][side])
        p_fnd = float(rec["fundamental"][side])
        if not np.isfinite(odds) or odds <= 1.05:
            return None

        # Anti-trap shield: if pure football fundamentals strongly warn against the favorite, skip!
        fund_div = p_fnd - p_mkt
        if fund_div < -0.04:
            return None

        ctx = rec.get("context") or {}
        rest_diff = float(ctx.get("rest_days_diff", 0.0) or 0.0)
        luck_diff = float(ctx.get("fpl_luck_diff_15", 0.0) or 0.0)
        # Positive sign means favorable to `side`
        sign = 1.0 if side == "H" else -1.0
        rest_edge = sign * rest_diff
        # Negative luck_diff means `side` has been underperforming its xG -> due for positive regression!
        regression_edge = -sign * luck_diff

        ev = p_v5 * odds - 1.0
        # Composite Agent score combining EV, fundamental support, rest advantage, and xG regression
        score = 0.0
        reasons: list[str] = []
        if ev >= 0.0:
            score += 1.5
            reasons.append(f"EV {ev*100:+.1f}%")
        elif ev >= -0.025 and p_v5 >= 0.52:
            score += 0.6
        if fund_div >= 0.015:
            score += 1.0
            reasons.append(f"基本面支持 {fund_div*100:+.1f}%")
        if rest_edge >= 2.0:
            score += 0.7
            reasons.append(f"体能多休 {rest_edge:.0f} 天")
        elif rest_edge <= -3.0:
            score -= 0.8
        if regression_edge >= 0.15:
            score += 0.8
            reasons.append("xG欠债看涨")
        elif regression_edge <= -0.35:
            score -= 0.7

        if score < 1.3:
            return None

        # Tiered sizing: 1.0% normal conviction, 1.6% high conviction
        frac = 0.016 if score >= 2.3 else 0.010
        stake = round(max(10.0, min(bankroll, bankroll * frac)), 2)
        return BetDecision(
            side=side,
            odds=odds,
            model_prob=p_v5,
            mkt_prob=p_mkt,
            edge=ev,
            stake=stake,
            reason=" · ".join(reasons[:2]) if reasons else f"Agent 综合评分 {score:.1f}",
        )


def default_strategies() -> list[BaseStrategy]:
    return [
        KellyEVStrategy(),
        FlatFavoriteStrategy(),
        ContrarianFundamentalStrategy(),
        MarketBenchmarkStrategy(),
        TacticalAgentStrategy(),
    ]


def _downsample_indices(n: int, max_points: int = 140) -> list[int]:
    if n <= max_points:
        return list(range(n))
    idx = np.linspace(0, n - 1, max_points).round().astype(int)
    seen: set[int] = set()
    out: list[int] = []
    for i in idx:
        ii = int(i)
        if ii not in seen:
            seen.add(ii)
            out.append(ii)
    return out


def _downsample_curve(points: list[dict[str, Any]], max_points: int = 140) -> list[dict[str, Any]]:
    return [points[i] for i in _downsample_indices(len(points), max_points)]


def simulate_strategies(
    records: list[dict[str, Any]],
    strategies: list[BaseStrategy] | None = None,
    initial_bankroll: float = INITIAL_BANKROLL,
    include_trades: bool = False,
    max_curve_points: int = 140,
) -> dict[str, Any]:
    """Run all strategies chronologically over match records and return structured analytics."""
    strats = strategies or default_strategies()
    results_out: list[dict[str, Any]] = []
    pending_positions: list[dict[str, Any]] = []

    graded_recs = [r for r in records if r.get("actual") in SIDES]
    open_recs = [r for r in records if r.get("actual") not in SIDES]
    sample_idx = _downsample_indices(len(graded_recs) + 1, max_points=max_curve_points)

    for st in strats:
        bankroll = float(initial_bankroll)
        peak = bankroll
        max_dd = 0.0
        total_staked = 0.0
        total_pnl = 0.0
        wins = 0
        bets = 0
        clv_vals: list[float] = []
        edge_vals: list[float] = []
        odds_vals: list[float] = []
        bet_returns: list[float] = []
        trades_log: list[dict[str, Any]] = []

        # Synchronized match-by-match timeline (1 point per settled match so all strategies align!)
        curve: list[dict[str, Any]] = [{"label": "初始", "equity": round(bankroll, 2), "delta": 0.0}]

        for idx, rec in enumerate(graded_recs):
            dec = st.decide(rec, bankroll, initial_bankroll)
            m_date = str(rec.get("date", ""))[:10]
            m_title = f"{rec['home']} {rec.get('score', '')} {rec['away']}".strip()

            if dec is None:
                pt: dict[str, Any] = {"label": m_date or f"#{idx + 1}", "equity": bankroll, "delta": 0.0}
                if include_trades:
                    pt["match"] = m_title
                    pt["note"] = "未出手"
                curve.append(pt)
                continue

            bets += 1
            total_staked += dec.stake
            won = str(rec["actual"]) == dec.side
            pnl = round(dec.stake * (dec.odds - 1.0), 2) if won else round(-dec.stake, 2)
            bankroll = round(bankroll + pnl, 2)
            total_pnl = round(total_pnl + pnl, 2)
            if won:
                wins += 1
            if bankroll > peak:
                peak = bankroll
            dd = (peak - bankroll) / peak if peak > 0 else 0.0
            if dd > max_dd:
                max_dd = dd

            edge_vals.append(dec.edge)
            odds_vals.append(dec.odds)
            bet_returns.append(pnl / dec.stake if dec.stake > 0 else 0.0)

            clv = None
            close_odds_map = rec.get("close_odds") or {}
            c_odds = close_odds_map.get(dec.side)
            if c_odds is not None and np.isfinite(float(c_odds)) and float(c_odds) > 1.01:
                clv = float(dec.odds / float(c_odds) - 1.0)
                clv_vals.append(clv)

            pt = {"label": m_date or f"#{idx + 1}", "equity": bankroll, "delta": pnl}
            if include_trades:
                pt["match"] = m_title
                pt["note"] = f"{SIDE_CN[dec.side]} @{dec.odds:.2f}"
            curve.append(pt)

            if include_trades:
                trades_log.append(
                    {
                        "strategy": st.key,
                        "strategy_name": st.short_name,
                        "color": st.color,
                        "date": m_date,
                        "match": f"{rec['home']} vs {rec['away']}",
                        "score": rec.get("score", ""),
                        "side": dec.side,
                        "side_cn": SIDE_CN[dec.side],
                        "odds": round(dec.odds, 2),
                        "stake": dec.stake,
                        "pnl": pnl,
                        "won": won,
                        "edge": round(dec.edge * 100, 1),
                        "clv": round(clv * 100, 2) if clv is not None else None,
                        "reason": dec.reason,
                        "equity_after": bankroll,
                    }
                )

        # Evaluate any upcoming unplayed fixtures as active virtual positions
        for rec in open_recs:
            dec = st.decide(rec, bankroll, initial_bankroll)
            if dec is not None:
                pending_positions.append(
                    {
                        "strategy": st.key,
                        "strategy_name": st.short_name,
                        "color": st.color,
                        "date": str(rec.get("date", ""))[:10],
                        "match": f"{rec['home']} vs {rec['away']}",
                        "side": dec.side,
                        "side_cn": SIDE_CN[dec.side],
                        "odds": round(dec.odds, 2),
                        "stake": dec.stake,
                        "edge": round(dec.edge * 100, 1),
                        "reason": dec.reason,
                    }
                )

        roi = (total_pnl / total_staked) if total_staked > 0 else 0.0
        bankroll_ret = (bankroll - initial_bankroll) / initial_bankroll
        win_rate = (wins / bets) if bets > 0 else 0.0
        sharpe = 0.0
        if len(bet_returns) >= 5 and float(np.std(bet_returns)) > 1e-9:
            sharpe = float(np.mean(bet_returns) / np.std(bet_returns) * np.sqrt(len(bet_returns)))

        results_out.append(
            {
                "key": st.key,
                "name": st.name,
                "short_name": st.short_name,
                "color": st.color,
                "description": st.description,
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
                "avg_clv": round(float(np.mean(clv_vals)) * 100, 2) if clv_vals else None,
                "sharpe": round(sharpe, 2),
                "curve": [curve[i] for i in sample_idx],
                "trades": list(reversed(trades_log)) if include_trades else [],
            }
        )

    return {
        "n_matches": len(graded_recs),
        "n_pending": len(open_recs),
        "initial_bankroll": initial_bankroll,
        "strategies": results_out,
        "pending_positions": pending_positions,
    }
