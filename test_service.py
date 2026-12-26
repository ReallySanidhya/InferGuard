import json
import socket
import unittest
from http.client import HTTPResponse
from pathlib import Path
from types import SimpleNamespace

from service import Handler, Lane
from worker import process


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.worker = Lane(capacity=1)

    def request(self, method, path, body=b""):
        client, server = socket.socketpair()
        with client, server:
            client.settimeout(2)
            client.sendall(f"{method} {path} HTTP/1.0\r\nContent-Length: {len(body)}\r\n\r\n".encode()+body)
            Handler(server, ("local", 0), SimpleNamespace(worker=self.worker))
            reply = HTTPResponse(client)
            reply.begin()
            return reply.status, reply.read().decode()

    def test_completion_and_metrics(self):
        self.assertEqual(self.request("GET", "/health"), (200, "ok\n"))
        self.assertEqual(self.request("POST", "/jobs", b"47"), (200, f"{process(47)}\n"))
        status, data = self.request("GET", "/metrics")
        self.assertEqual(status, 200)
        self.assertIn("inferguard_completed_total 1\n", data)
        self.assertIn("inferguard_queued 0\n", data)
        self.assertGreater(self.worker.seconds, 0.03)

    def test_delay_metric_tracks_configuration(self):
        for value in (40, 160, 40):
            self.worker.delay_ms = value
            self.assertIn(f"inferguard_service_delay_ms {value}\n", self.request("GET", "/metrics")[1])

    def test_full_queue(self):
        with self.worker.slots:
            self.assertEqual(self.request("POST", "/jobs", b"1")[0], 429)
        self.assertEqual(self.worker.rejected, 1)
        self.assertEqual(self.worker.completed, 0)

    def test_validation(self):
        for body in (b"", b"0"*13, b"abc", b"-1"):
            self.assertEqual(self.request("POST", "/jobs", body)[0], 400)
        self.assertEqual(self.request("GET", "/crash")[0], 404)

    def test_dashboard_series(self):
        import re
        board = json.loads(Path(__file__).with_name("inferguard.json").read_text())
        self.assertEqual(len(board["panels"]), 8)
        for panel in board["panels"]:
            for metric in re.findall(r"inferguard_\w+", panel["targets"][0]["expr"]):
                self.assertIn(metric+" ", self.worker.metrics())
