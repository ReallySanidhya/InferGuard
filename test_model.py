import io
import unittest
from unittest.mock import patch

import kube_lab
import model_lab


class ModelTests(unittest.TestCase):
    def test_percentiles(self):
        rows = [dict(tokens=[1]*8, ttft_ms=i, total_ms=2*i) for i in range(100, 0, -1)]
        result = model_lab.stats(rows)
        self.assertEqual(result["ttft_ms_p95"], 95)
        self.assertEqual(result["total_ms_p99"], 198)
        self.assertEqual(result["tokens_per_second"], 79.21)

    def test_reject_short_stream(self):
        stream = io.BytesIO(b'{"token":10}\n')
        stream.headers = {"X-Revision": "candidate"}
        with patch("model_lab.urlopen", return_value=stream):
            with self.assertRaisesRegex(ValueError, "Truncated"):
                model_lab.sample("live")

    def test_model_steps(self):
        spec = kube_lab.recovery_manifest()["spec"]
        tasks = spec["templates"][0]["dag"]["tasks"]
        self.assertEqual([t["name"] for t in tasks], ["check", "restore", "validate"])
        self.assertEqual(tasks[-1]["dependencies"], ["restore"])
        for t in spec["templates"][1:]:
            compile(t["container"]["args"][0], "argo", "exec")
