"""Loopback-only, read-only bridge for the InferGuard console."""
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import math
import time
from urllib.parse import urlencode
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
PORT = 8765
METRICS = {
    "up": 'up{job="inferguard"}',
    "rate": 'rate(inferguard_completed_total{job="inferguard"}[10s])',
    "delay": 'inferguard_service_delay_ms{job="inferguard"}',
    "queue": 'inferguard_queued{job="inferguard"}',
    "reject": 'rate(inferguard_rejected_total{job="inferguard"}[10s])',
    "duration": 'rate(inferguard_duration_seconds_total{job="inferguard"}[10s])',
    "stamp": 'timestamp(up{job="inferguard"})',
}


def read_series(expr, end):
    params = urlencode(dict(query=expr, start=end-120, end=end, step=2))
    with urlopen("http://127.0.0.1:9090/api/v1/query_range?"+params, timeout=3) as response:
        body = json.load(response)
    if body["status"] != "success" or body.get("warnings"):
        raise ValueError("Query incomplete")
    rows = {}
    for series in body["data"]["result"]:
        name = series["metric"]["instance"]
        if name in rows:
            raise ValueError("Duplicate worker")
        rows[name] = {int(t): float(v) for t, v in series["values"] if math.isfinite(float(v))}
    return rows


def aggregate(metrics, t):
    workers = []
    duration = 0
    for i in (1, 2, 3):
        name = f"worker{i}:8080"
        row = {key: data.get(name, {}).get(t) for key, data in metrics.items()}
        stamp = row.pop("stamp")
        if stamp is None or not -1 <= t-stamp <= 6 or row["up"] not in (0, 1):
            return None
        if not row["up"]:
            workers.append(dict(up=0, rate=0, delay=None, queue=0, reject=0))
            continue
        if None in row.values():
            return None
        duration += row.pop("duration")
        workers.append(row)
    rate = sum(w["rate"] for w in workers)
    return dict(time=t, workers=workers, rate=rate, latency=1000*duration/rate if rate else None,
                queue=sum(w["queue"] for w in workers), reject=sum(w["reject"] for w in workers))


def snapshot():
    end = int(time.time())
    with ThreadPoolExecutor(max_workers=len(METRICS)) as pool:
        data = dict(zip(METRICS, pool.map(lambda expr: read_series(expr, end), METRICS.values())))
    samples = [aggregate(data, t) for t in range(end-120, end+1, 2)]
    if samples[-1] is None:
        raise ValueError("Stale, missing or warming up")
    return samples


def reports():
    results = []
    for path in sorted((ROOT/"inferguard-reports").glob("*.json"), reverse=True)[:100]:
        try:
            if path.is_symlink() or path.stat().st_size > 500000:
                continue
            item = json.loads(path.read_text())
            if isinstance(item, dict) and "utc" in item:
                results.append({k: item.get(k) for k in
                                ("utc","status","reason","trace","plan","outcome","metrics","controller")})
        except (OSError, ValueError):
            continue
    return results


class Console(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get("Host") not in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"):
            return self.send_error(403)
        path = self.path.split("?")[0]
        code = 200
        if path in ("/", "/InferGuard.html"):
            kind = "text/html"
            payload = (ROOT/"InferGuard.html").read_bytes()
        elif path in ("/api/fleet", "/api/reports"):
            kind = "application/json"
            try:
                payload = json.dumps(snapshot() if path.endswith("fleet") else reports(),
                                     allow_nan=False).encode()
            except (OSError, ValueError, KeyError, TypeError):
                payload, code = b'{"error":"Telemetry unavailable"}', 503
        else:
            return self.send_error(404)
        self.send_response(code)
        self.send_header("Content-Type", kind+"; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(payload)


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", PORT), Console) as server:
        print(f"Open http://127.0.0.1:{PORT}", flush=True)
        server.serve_forever()
