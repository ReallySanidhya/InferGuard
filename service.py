"""One bounded, single-lane worker per container. No administrative HTTP API."""
import signal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, BoundedSemaphore
from time import monotonic, sleep
from urllib.parse import urlsplit
from worker import process


class Lane:
    def __init__(self, capacity=8):
        self.slots = BoundedSemaphore(capacity)
        self.lane = Lock()
        self.lock = Lock()
        self.waiting = self.completed = self.rejected = 0
        self.seconds = 0.0
        self.delay_ms = 40

    def run(self, request_id):
        start = monotonic()
        if not self.slots.acquire(blocking=False):
            with self.lock:
                self.rejected += 1
            return None
        try:
            with self.lock:
                self.waiting += 1
            with self.lane:
                with self.lock:
                    self.waiting -= 1
                result = process(request_id)
                sleep(self.delay_ms / 1000)
                with self.lock:
                    self.completed += 1
                    self.seconds += monotonic() - start
                return result
        finally:
            self.slots.release()

    def metrics(self):
        with self.lock:
            values = [
                ("service_delay_ms", "gauge", self.delay_ms),
                ("queued", "gauge", self.waiting),
                ("completed_total", "counter", self.completed),
                ("rejected_total", "counter", self.rejected),
                ("duration_seconds_total", "counter", self.seconds),
            ]
        return "".join(f"# TYPE inferguard_{k} {kind}\ninferguard_{k} {v}\n"
                       for k, kind, v in values)


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def reply(self, code, body):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/health":
            return self.reply(200, "ok\n")
        if path == "/metrics":
            return self.reply(200, self.server.worker.metrics())
        self.reply(404, "unknown route\n")

    def do_POST(self):
        if self.path != "/jobs":
            return self.reply(404, "unknown route\n")
        length = self.headers.get("Content-Length", "")
        if not length.isdigit() or len(length) > 2 or not 1 <= int(length) <= 12:
            return self.reply(400, "expected a numeric job ID\n")
        data = self.rfile.read(int(length))
        if len(data) != int(length) or not data.isdigit():
            return self.reply(400, "invalid job ID\n")
        result = self.server.worker.run(int(data))
        if result is None:
            return self.reply(429, "queue full\n")
        self.reply(200, str(result) + "\n")

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    with ThreadingHTTPServer(("0.0.0.0", 8080), Handler) as server:
        server.worker = Lane()
        # Lab-only signals change one parameter without restarting the worker.
        signal.signal(signal.SIGUSR1, lambda *_: setattr(server.worker, "delay_ms", 160))
        signal.signal(signal.SIGUSR2, lambda *_: setattr(server.worker, "delay_ms", 40))
        server.serve_forever()
