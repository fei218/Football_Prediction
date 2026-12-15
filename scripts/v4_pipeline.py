"""V4 Automated EPL Weekly Preview & Post-Match Review Pipeline."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import poisson

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import load_config, resolve_path
from src.data.football_data import build_dataset
from src.data.fpl_data import merge_fpl_onto_matches
from src.data.live_fixtures import load_upcoming_fixtures
from src.evaluation.metrics import CLASSES, encode_targets
from src.features import build_feature_pipeline
from src.inference.predictor import MatchPredictor
from src.models import create_model
from src.models.dixon_coles import DixonColesModel
from src.tracking.ledger import grade_ledger, upsert_predictions
from src.tracking.reporter import render_preview_markdown, render_review_markdown


def _dc_score_insights(dc: DixonColesModel, home: str, away: str) -> tuple[str, str, float, float]:
    """Return (exp_goals_str, top2_scores_str, p_over25, p_btts) from Dixon-Coles matrix."""
    att_h = dc.attack_[dc.team_to_idx_[home]] if home in dc.team_to_idx_ else -0.12
    dfn_h = dc.defense_[dc.team_to_idx_[home]] if home in dc.team_to_idx_ else -0.12
    att_a = dc.attack_[dc.team_to_idx_[away]] if away in dc.team_to_idx_ else -0.12
    dfn_a = dc.defense_[dc.team_to_idx_[away]] if away in dc.team_to_idx_ else -0.12

    lam = float(np.exp(np.clip(dc.intercept_ + dc.home_adv_ + att_h - dfn_a, -3.0, 3.0)))
    mu = float(np.exp(np.clip(dc.intercept_ + att_a - dfn_h, -3.0, 3.0)))
    g = np.arange(9)
    mat = np.outer(poisson.pmf(g, lam), poisson.pmf(g, mu))
    mat[0, 0] *= max(1.0 - lam * mu * dc.rho_, 1e-6)
    mat[0, 1] *= max(1.0 + lam * dc.rho_, 1e-6)
    mat[1, 0] *= max(1.0 + mu * dc.rho_, 1e-6)
    mat[1, 1] *= max(1.0 - dc.rho_, 1e-6)
    mat /= mat.sum()

    # Over 2.5 goals & Both Teams To Score (BTTS)
    gh, ga = np.meshgrid(g, g, indexing="ij")
    p_over25 = float(mat[(gh + ga) >= 3].sum())
    p_btts = float(mat[(gh >= 1) & (ga >= 1)].sum())

    flat_idx = np.argsort(mat.ravel())[::-1][:2]
    top2 = ", ".join(f"{idx // 9}-{idx % 9} ({mat.ravel()[idx]*100:.1f}%)" for idx in flat_idx)
    return f"{lam:.2f} - {mu:.2f}", top2, p_over25, p_btts


def _ensure_dataset(cfg: dict, refresh_latest: bool = False) -> pd.DataFrame:
    data_cfg = cfg["data"]
    processed_path = resolve_path(data_cfg["processed_path"])
    raw_dir = resolve_path(data_cfg["raw_dir"])
    seasons = [str(s) for s in data_cfg["seasons"]]
    uses_fpl = str(data_cfg.get("source", "")) == "football_data_plus_fpl"
    base_path = resolve_path("data/processed/epl_matches_v2.csv") if uses_fpl else processed_path

    if refresh_latest or not base_path.exists():
        if refresh_latest:
            latest_raw = raw_dir / f"{data_cfg.get('league', 'E0')}_{seasons[-1]}.csv"
            if latest_raw.exists():
                latest_raw.unlink()
        base_df = build_dataset(
            seasons=seasons,
            raw_dir=raw_dir,
            processed_path=base_path,
            league=data_cfg.get("league", "E0"),
            force_download=False,
        )
    else:
        base_df = pd.read_csv(base_path, dtype={"season": str})

    if uses_fpl and (refresh_latest or not processed_path.exists()):
        fpl_raw_dir = resolve_path("data/raw/fpl")
        if refresh_latest:
            latest_fpl = fpl_raw_dir / f"fpl_merged_gw_{seasons[-1]}.csv"
            if latest_fpl.exists():
                latest_fpl.unlink()
        try:
            return merge_fpl_onto_matches(
                base_matches_path=base_path,
                fpl_raw_dir=fpl_raw_dir,
                out_path=processed_path,
                force_download=False,
            )
        except Exception as exc:
            print(f"[warn] FPL refresh failed ({exc}); falling back to base dataset.")
            return base_df

    if processed_path.exists():
        return pd.read_csv(processed_path, dtype={"season": str})
    return base_df


def _resolve_model_keys(cfg: dict) -> tuple[str, str]:
    models = cfg["models"]
    blend_key = "v5_fpl_blend_open" if "v5_fpl_blend_open" in models else "v3_super_blend_open"
    fund_key = "v5_fpl_fundamental" if "v5_fpl_fundamental" in models else "v3_fundamental_only"
    return blend_key, fund_key


def _ensure_models(cfg: dict, hist_df: pd.DataFrame, retrain: bool = False) -> tuple[MatchPredictor, MatchPredictor]:
    art_dir = resolve_path(cfg["artifacts"]["dir"])
    blend_key, fund_key = _resolve_model_keys(cfg)
    blend_path = art_dir / f"{blend_key}_bundle.joblib"
    fund_path = art_dir / f"{fund_key}_bundle.joblib"

    if retrain or not blend_path.exists() or not fund_path.exists():
        pipeline = build_feature_pipeline(cfg["features"])
        feats = pipeline.transform(hist_df)
        y = encode_targets(hist_df["result"].to_numpy())

        for name, out_path in [(blend_key, blend_path), (fund_key, fund_path)]:
            model = create_model(cfg["models"][name])
            model.fit(feats, y, feature_columns=pipeline.feature_columns)
            MatchPredictor(model=model, feature_cfg=cfg["features"], model_name=name).save(out_path)

    return MatchPredictor.load(blend_path), MatchPredictor.load(fund_path)


def _write_github_summary(markdown_text: str) -> None:
    summary_file = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_file:
        with open(summary_file, "a", encoding="utf-8") as f:
            f.write(markdown_text + "\n")


def run_preview(args: argparse.Namespace) -> None:
    cfg = load_config(args.config)
    hist_df = _ensure_dataset(cfg, refresh_latest=args.refresh_data)
    blend_pred, fund_pred = _ensure_models(cfg, hist_df, retrain=args.retrain)

    latest_season = str(cfg["data"]["seasons"][-1])
    fix_path = resolve_path(args.fixtures) if args.fixtures else None
    fix_df, source_name = load_upcoming_fixtures(hist_df, fixtures_csv=fix_path, season=latest_season)

    if fix_df.empty:
        print(f"No upcoming unplayed EPL fixtures found from '{source_name}'.")
        print("Tip: Pass --fixtures data/gw16_2026_fixtures.csv or set ODDS_API_KEY.")
        return

    fix_df = fix_df.copy()
    fix_df["result"] = np.nan

    combined = pd.concat([hist_df, fix_df], ignore_index=True)
    pipeline = build_feature_pipeline(cfg["features"])
    all_feats = pipeline.transform(combined)
    up_feats = all_feats.iloc[len(hist_df) :].reset_index(drop=True)

    p_mkt = up_feats[["ref_pinnacle_power_h", "ref_pinnacle_power_d", "ref_pinnacle_power_a"]].to_numpy()
    p_blend = blend_pred.model.predict_proba(up_feats)
    p_fund = fund_pred.model.predict_proba(up_feats)

    # Fit latest Goal Dixon-Coles for exact scorelines, O/U 2.5, and BTTS
    dates = pd.to_datetime(hist_df["date"])
    ref_day = pd.to_datetime(fix_df["date"]).min()
    days_ago = (ref_day - dates).dt.days.to_numpy(dtype=np.float64)
    recent = days_ago <= 1460.0
    dc_latest = DixonColesModel(xi=0.0018, l2_reg=0.015).fit(
        hist_df.loc[recent, "home_team"].to_numpy(),
        hist_df.loc[recent, "away_team"].to_numpy(),
        hist_df.loc[recent, "home_goals"].to_numpy(),
        hist_df.loc[recent, "away_goals"].to_numpy(),
        days_ago[recent],
        use_rho=True,
    )

    now_utc = datetime.now(timezone.utc)
    now_str = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    day_tag = now_utc.strftime("%Y%m%d")

    rows = []
    for i, r in fix_df.iterrows():
        exp_g, top2, p_o25, p_btts = _dc_score_insights(dc_latest, r["home_team"], r["away_team"])
        pick_idx = int(np.argmax(p_blend[i]))
        diff_vec = p_fund[i] - p_mkt[i]
        max_div_idx = int(np.argmax(np.abs(diff_vec)))
        m_date = str(r["date"])[:10]
        match_key = f"{m_date}_{r['home_team']}_vs_{r['away_team']}"

        rows.append(
            {
                "match_key": match_key,
                "predicted_at": now_str,
                "source": source_name,
                "match_date": m_date,
                "home_team": r["home_team"],
                "away_team": r["away_team"],
                "odds_h": float(r.get("ps_h", r.get("avg_h", np.nan))),
                "odds_d": float(r.get("ps_d", r.get("avg_d", np.nan))),
                "odds_a": float(r.get("ps_a", r.get("avg_a", np.nan))),
                "mkt_H": float(p_mkt[i, 0]),
                "mkt_D": float(p_mkt[i, 1]),
                "mkt_A": float(p_mkt[i, 2]),
                "v3_blend_H": float(p_blend[i, 0]),
                "v3_blend_D": float(p_blend[i, 1]),
                "v3_blend_A": float(p_blend[i, 2]),
                "v3_fund_H": float(p_fund[i, 0]),
                "v3_fund_D": float(p_fund[i, 1]),
                "v3_fund_A": float(p_fund[i, 2]),
                "top_pick": CLASSES[pick_idx],
                "confidence": float(p_blend[i, pick_idx]),
                "exp_goals": exp_g,
                "p_over25_dc": p_o25,
                "p_btts_dc": p_btts,
                "top_scores": top2,
                "max_fund_vs_mkt": f"{CLASSES[max_div_idx]} {diff_vec[max_div_idx]*100:+.1f}%",
                "abs_div": float(np.abs(diff_vec[max_div_idx])),
            }
        )

    preds_df = pd.DataFrame(rows)
    v4_dir = resolve_path(args.out_dir)
    ledger_path = v4_dir / "predictions_ledger.csv"
    upsert_predictions(ledger_path, preds_df)

    md = render_preview_markdown(preds_df, source_name=source_name, run_time=now_str)
    reports_dir = v4_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    report_path = reports_dir / f"preview_{day_tag}.md"
    report_path.write_text(md, encoding="utf-8")
    (reports_dir / "latest_preview.md").write_text(md, encoding="utf-8")
    _write_github_summary(md)

    print(md)
    print(f"Updated forward-tracking ledger: {ledger_path}")
    print(f"Saved preview report           : {report_path}")


def run_review(args: argparse.Namespace) -> None:
    cfg = load_config(args.config)
    hist_df = _ensure_dataset(cfg, refresh_latest=args.refresh_data)

    v4_dir = resolve_path(args.out_dir)
    ledger_path = v4_dir / "predictions_ledger.csv"
    ledger, newly_graded = grade_ledger(ledger_path, hist_df)

    now_utc = datetime.now(timezone.utc)
    now_str = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    day_tag = now_utc.strftime("%Y%m%d")

    md = render_review_markdown(ledger, newly_graded=newly_graded, run_time=now_str)
    reports_dir = v4_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    report_path = reports_dir / f"review_{day_tag}.md"
    report_path.write_text(md, encoding="utf-8")
    (reports_dir / "latest_review.md").write_text(md, encoding="utf-8")
    _write_github_summary(md)

    print(md)
    print(f"Graded ledger        : {ledger_path}")
    print(f"Saved review report  : {report_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="V4 EPL Weekly Automation Pipeline.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_prev = sub.add_parser("preview", help="Generate weekly EPL predictions and log to ledger.")
    p_prev.add_argument("--config", default="configs/v5_fpl_xg.yaml")
    p_prev.add_argument("--fixtures", default=None, help="Optional local fixture CSV override.")
    p_prev.add_argument("--out-dir", default="artifacts/v4_automation")
    p_prev.add_argument("--refresh-data", action="store_true", help="Re-download latest EPL season results.")
    p_prev.add_argument("--retrain", action="store_true", help="Retrain models on refreshed data.")
    p_prev.set_defaults(func=run_preview)

    p_rev = sub.add_parser("review", help="Grade completed matches in ledger and output review report.")
    p_rev.add_argument("--config", default="configs/v5_fpl_xg.yaml")
    p_rev.add_argument("--out-dir", default="artifacts/v4_automation")
    p_rev.add_argument("--refresh-data", action="store_true", help="Re-download latest EPL season results.")
    p_rev.set_defaults(func=run_review)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
