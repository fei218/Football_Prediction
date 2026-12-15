"""Launch the local V6 Football Prediction Visual Analytics Dashboard."""

from __future__ import annotations

import argparse
import json
import mimetypes
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.dashboard.api import DashboardEngine

STATIC_DIR = PROJECT_ROOT / "dashboard"


def make_handler(engine: DashboardEngine):
    class DashboardHandler(BaseHTTPRequestHandler):
        def _send_json(self, payload: dict, status: int = 200) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_file(self, file_path: Path) -> None:
            if not file_path.exists() or not file_path.is_file():
                self.send_error(404, "File not found")
                return
            ctype, _ = mimetypes.guess_type(str(file_path))
            data = file_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", f"{ctype or 'application/octet-stream'}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/api/overview":
                self._send_json(engine.get_overview())
                return
            if parsed.path == "/api/health":
                self._send_json({"status": "ok"})
                return

            rel = parsed.path.lstrip("/") or "index.html"
            target = (STATIC_DIR / rel).resolve()
            if not str(target).startswith(str(STATIC_DIR.resolve())):
                self.send_error(403, "Forbidden")
                return
            self._send_file(target)

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/api/predict":
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                try:
                    req = json.loads(raw.decode("utf-8"))
                    res = engine.predict_live(
                        home_team=str(req["home_team"]),
                        away_team=str(req["away_team"]),
                        odds_h=float(req["odds_h"]),
                        odds_d=float(req["odds_d"]),
                        odds_a=float(req["odds_a"]),
                    )
                    self._send_json(res)
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=400)
                return
            self.send_error(404, "Endpoint not found")

        def log_message(self, format: str, *args) -> None:
            # Keep server console clean
            return

    return DashboardHandler


def main() -> None:
    parser = argparse.ArgumentParser(description="Run V6 EPL Prediction Visual Dashboard.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8050)
    parser.add_argument("--config", default="configs/v5_fpl_xg.yaml")
    args = parser.parse_args()

    print("Loading V5 models and computing EPL analytics snapshot...")
    engine = DashboardEngine(config_path=args.config)
    engine.get_overview()

    server = ThreadingHTTPServer((args.host, args.port), make_handler(engine))
    print(f"Dashboard ready at: http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nDashboard server stopped.")


if __name__ == "__main__":
    main()
