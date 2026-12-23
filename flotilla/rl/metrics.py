"""Live metrics: GET /metrics.json on port 9100 returns every window's row of <run_dir>/metrics.jsonl as a JSON list
(oldest first), with CORS open so a page elsewhere can read it. Port 8080 serves the monitor page (monitor.html, this
folder) and the same /metrics.json, so the page reads it from its own origin.

Fields per row (the monitor reads these names): window, stage, accuracy, always_deep_accuracy, cost_s,
pick_share{route}, explore_share, escalation_share, budget_spent_usd, budget_limit_usd, questions_done,
last_decision; also always_deep_cost_s, gap_to_deep, reward, n_policy. cost_s and always_deep_cost_s are wall
seconds; since 2026-12-12 also cost_tokens, h100_equiv_s, always_deep_cost_tokens, always_deep_h100_equiv_s,
serial_cost_usd, serial_cost_usd_window, always_deep_serial_cost_usd, wall_seconds (= cost_s), cost_unit and lam
(the reward is correct - lam * cost in cost_unit). The monitor's cost chart plots h100_equiv_s (cost_s for older
rows) against always_deep_h100_equiv_s (108 s when absent), with cost_tokens on a second axis.

    python -m flotilla.rl.metrics --run-dir runs/rl-dry
"""
import argparse
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

MONITOR = Path(__file__).with_name("monitor.html")
FIELDS = ["window", "stage", "accuracy", "always_deep_accuracy", "cost_s", "pick_share", "explore_share",
          "escalation_share", "budget_spent_usd", "budget_limit_usd", "questions_done", "last_decision"]


def read_rows(run_dir) -> list[dict]:
    p = Path(run_dir) / "metrics.jsonl"
    if not p.exists():
        return []
    return [json.loads(l) for l in open(p) if l.strip()]


def handler(run_dir, page: bool):
    class H(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802
            path = self.path.split("?")[0]
            if path == "/metrics.json":
                return self._send(200, json.dumps(read_rows(run_dir)).encode(), "application/json")
            if page and path in ("/", "/index.html", "/monitor.html"):
                return self._send(200, MONITOR.read_bytes(), "text/html; charset=utf-8")
            return self._send(404, b"not found", "text/plain")

        def log_message(self, *a):
            pass

    return H


def serve_background(run_dir, metrics_port: int = 9100, page_port: int | None = 8080, host: str = "127.0.0.1"):
    """Both servers on daemon threads; returns them. Bound to localhost: reach them over an ssh port-forward."""
    servers = [ThreadingHTTPServer((host, metrics_port), handler(run_dir, page=False))]
    if page_port is not None:
        servers.append(ThreadingHTTPServer((host, page_port), handler(run_dir, page=True)))
    for s in servers:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    return servers


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--metrics-port", type=int, default=9100)
    ap.add_argument("--page-port", type=int, default=8080)
    a = ap.parse_args()
    import time
    serve_background(a.run_dir, a.metrics_port, a.page_port)
    print(f"monitor http://localhost:{a.page_port}  metrics http://localhost:{a.metrics_port}/metrics.json", flush=True)
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
