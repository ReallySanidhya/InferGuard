import unittest
from benchmark import cases, distribution, summarize


class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            dict(round=1, policy=name, completions=270, restarts=int(delay is not None),
                 detection_ms=1 if delay is not None else None, recovery_ms=delay,
                 fault_request=50 if delay is not None else None)
            for name, delay in [("delayed", 3300), ("healthy", None), ("immediate", 250)]]
        self.data = dict(trials=self.rows, checks=list(cases()), rounds=1, requests_per_trial=270,
                         requests_per_second=45, platform="test", arch="test", seed=1, python="", utc="")

    def test_scores(self):
        report, passed = summarize(self.data)
        self.assertTrue(passed)
        self.assertIn("3,050.00 ms", report)
        self.assertIn("Correct labels: 39/39", report)
        self.assertIn("allowed: 0/33", report)
        self.assertEqual(distribution(range(1, 21)), "10.50 / 19.00")

    def test_false_positives(self):
        self.rows[1]["restarts"] = 1
        self.data["checks"][0]["plan"] = "start:worker1"
        report, passed = summarize(self.data)
        self.assertFalse(passed)
        self.assertIn("1/1", report)
        self.assertIn("1/33", report)

    def test_reject_bad_trials(self):
        for change in [dict(error="timeout"), dict(completions=269), dict(recovery_ms=None),
                       dict(fault_request=51), dict(detection_ms=4000)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                summarize(dict(self.data, trials=[dict(self.rows[0], **change), *self.rows[1:]]))
        with self.assertRaises(ValueError):
            summarize(dict(self.data, trials=self.rows[:-1]))
