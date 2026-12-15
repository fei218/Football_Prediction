"""Markdown weekly preview and post-match review report generator (V4)."""

from __future__ import annotations

import pandas as pd

from src.tracking.ledger import summarize_graded_ledger


def render_preview_markdown(
    preds_df: pd.DataFrame,
    source_name: str,
    run_time: str,
) -> str:
    lines: list[str] = [
        "# EPL Weekly Match Prediction Preview (V4)",
        "",
        f"- **Generated At (UTC)**: `{run_time}`",
        f"- **Fixtures / Odds Source**: `{source_name}`",
        f"- **Matches Covered**: `{len(preds_df)}`",
        "",
        "## 1. Full Round Forecast",
        "",
        "| Date | Match | V3 Hybrid (H / D / A) | V3 Pure Football (H / D / A) | Pick | Exp Goals | O2.5 | BTTS | Top 2 Scores | Fund vs Mkt |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- | :---: |",
    ]

    for _, r in preds_df.iterrows():
        match = f"**{r['home_team']}** vs {r['away_team']}"
        hyb = f"{r['v3_blend_H']*100:.1f}% / {r['v3_blend_D']*100:.1f}% / {r['v3_blend_A']*100:.1f}%"
        fnd = f"{r['v3_fund_H']*100:.1f}% / {r['v3_fund_D']*100:.1f}% / {r['v3_fund_A']*100:.1f}%"
        lines.append(
            f"| {r['match_date']} | {match} | {hyb} | {fnd} | **{r['top_pick']}** ({r['confidence']*100:.0f}%) "
            f"| {r['exp_goals']} | {r['p_over25_dc']*100:.0f}% | {r['p_btts_dc']*100:.0f}% | {r['top_scores']} | `{r['max_fund_vs_mkt']}` |"
        )

    # High-confidence picks
    high_conf = preds_df[preds_df["confidence"] >= 0.65].sort_values("confidence", ascending=False)
    lines.extend(["", "## 2. High-Confidence Picks (>= 65%)", ""])
    if high_conf.empty:
        lines.append("_No matches exceeded 65% top-pick confidence this round._")
    else:
        for _, r in high_conf.iterrows():
            lines.append(
                f"- **{r['home_team']} vs {r['away_team']}** ({r['match_date']}): "
                f"Pick **{r['top_pick']}** ({r['confidence']*100:.1f}%), Exp Goals `{r['exp_goals']}`, Top Scores: {r['top_scores']}"
            )

    # High-disagreement / upset watch
    upset = preds_df[preds_df["abs_div"] >= 0.06].sort_values("abs_div", ascending=False)
    lines.extend(["", "## 3. Market vs Pure Football Divergence Watch (|Diff| >= 6%)", ""])
    if upset.empty:
        lines.append("_Market and V3 Pure Football model are closely aligned on all matches this round._")
    else:
        for _, r in upset.iterrows():
            lines.append(
                f"- **{r['home_team']} vs {r['away_team']}** ({r['match_date']}): "
                f"Divergence `{r['max_fund_vs_mkt']}` — Market H/D/A `{r['mkt_H']*100:.1f}%/{r['mkt_D']*100:.1f}%/{r['mkt_A']*100:.1f}%` "
                f"vs Pure Football `{r['v3_fund_H']*100:.1f}%/{r['v3_fund_D']*100:.1f}%/{r['v3_fund_A']*100:.1f}%`"
            )

    lines.append("")
    return "\n".join(lines)


def render_review_markdown(
    ledger: pd.DataFrame,
    newly_graded: int,
    run_time: str,
) -> str:
    graded = ledger[ledger["actual_result"].isin(["H", "D", "A"])].copy()
    pending = ledger[~ledger["actual_result"].isin(["H", "D", "A"])].copy()

    lines: list[str] = [
        "# EPL Forward-Tracking Post-Match Review (V4)",
        "",
        f"- **Generated At (UTC)**: `{run_time}`",
        f"- **Newly Graded Matches**: `{newly_graded}`",
        f"- **Total Graded Matches**: `{len(graded)}` | **Pending Matches**: `{len(pending)}`",
        "",
    ]

    summary = summarize_graded_ledger(ledger)
    if summary.empty:
        lines.append("_No graded matches in the forward-tracking ledger yet. Run `review` after matches finish._")
        return "\n".join(lines)

    lines.extend(
        [
            "## 1. Cumulative Forward-Tracking Scorecard",
            "",
            "| Model | Matches | Log-Loss ↓ | RPS ↓ | Brier ↓ | Accuracy ↑ | ECE ↓ |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]
    )
    for _, r in summary.iterrows():
        lines.append(
            f"| **{r['model']}** | {int(r['n_graded'])} | {r['log_loss']:.4f} | {r['rps']:.4f} "
            f"| {r['brier']:.4f} | {r['accuracy']*100:.2f}% | {r['ece']:.4f} |"
        )

    lines.extend(
        [
            "",
            "## 2. Recent Graded Matches (Latest 15)",
            "",
            "| Date | Match | Score | Actual | V3 Hybrid (H/D/A) | Pick | Hit | Log-Loss |",
            "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]
    )
    for _, r in graded.tail(15).iterrows():
        score = f"{int(r['actual_home_goals'])}-{int(r['actual_away_goals'])}"
        hyb = f"{r['v3_blend_H']*100:.1f}% / {r['v3_blend_D']*100:.1f}% / {r['v3_blend_A']*100:.1f}%"
        hit = "OK" if int(r["hit_blend"]) == 1 else "MISS"
        lines.append(
            f"| {r['match_date']} | {r['home_team']} vs {r['away_team']} | {score} | {r['actual_result']} "
            f"| {hyb} | {r['top_pick']} | {hit} | {r['logloss_blend']:.3f} |"
        )

    lines.append("")
    return "\n".join(lines)
