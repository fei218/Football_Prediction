"""Export the Polymarket-style V6 dashboard as a static GitHub Pages site under docs/."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.dashboard.api import DashboardEngine


def main() -> None:
    parser = argparse.ArgumentParser(description="Export static dashboard site for GitHub Pages.")
    parser.add_argument("--config", default="configs/v5_fpl_xg.yaml")
    parser.add_argument("--out-dir", default="docs")
    parser.add_argument("--refresh-squads", action="store_true", help="Force refresh live FPL squad & injury API.")
    args = parser.parse_args()

    out_dir = PROJECT_ROOT / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    # Copy static frontend assets & club badges (with cache-busting version query in docs/index.html)
    src_dir = PROJECT_ROOT / "dashboard"
    ver = str(int(__import__("time").time()))
    for fname in ("styles.css", "app.js"):
        shutil.copy2(src_dir / fname, out_dir / fname)
    html = (src_dir / "index.html").read_text(encoding="utf-8")
    html = html.replace('href="styles.css"', f'href="styles.css?v={ver}"')
    html = html.replace('src="app.js"', f'src="app.js?v={ver}"')
    html = html.replace('badges/pl-lion.svg', f'badges/pl-lion.svg?v={ver}')
    (out_dir / "index.html").write_text(html, encoding="utf-8")
    badges_src = src_dir / "badges"
    if badges_src.exists():
        shutil.copytree(badges_src, out_dir / "badges", dirs_exist_ok=True)

    # Generate live JSON snapshot
    engine = DashboardEngine(config_path=args.config, refresh_squads=args.refresh_squads)
    overview = engine.get_overview(force_refresh=True)
    (out_dir / "data.json").write_text(
        json.dumps(overview, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    # Prevent Jekyll from interfering with static files on GitHub Pages
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")

    print(f"Exported static site to: {out_dir}")
    print(f"Matches exported: {len(overview['matches'])}")


if __name__ == "__main__":
    main()
