from unittest import TestCase
from unittest.mock import patch
import investigate as ig


class InvestigationTests(TestCase):
    def setUp(self):
        self.data = {
            "up": dict.fromkeys(ig.WORKERS, 1), "stamp": dict.fromkeys(ig.WORKERS, 100),
            "jobs/s": dict.fromkeys(ig.WORKERS, 24), "delay_ms": dict.fromkeys(ig.WORKERS, 40),
            "rejected_10s": dict.fromkeys(ig.WORKERS, 0), "unavailable": {}, "drift": {},
        }

    def drift(self):
        self.data["delay_ms"]["worker2"] = 160
        self.data["jobs/s"]["worker2"] = 6
        self.data["drift"] = {"worker2": 1}

    def read(self, expr, stamp):
        for key, query in ig.CORE.items():
            if expr == query:
                return self.data[key]
        return dict.fromkeys(ig.WORKERS, 0)

    def run_agent(self, select, read=None):
        with patch("investigate.time.time", return_value=100):
            return ig.investigate(read or self.read, lambda w: "running", select)

    def test_context_and_budget(self):
        self.drift()
        calls = []
        def choose(m, trace, options):
            calls.append((len(trace), len(options)))
            return 0
        r = self.run_agent(choose)
        self.assertEqual(calls, [(0, 4), (1, 3)])
        self.assertEqual(r["plan"], "reset-delay:worker2")
        self.assertIn("6.00 jobs/s", ig.markdown(r))
        self.assertNotEqual(r["trace"][0]["tool"], r["trace"][1]["tool"])

    def test_frequent_changes_escalate(self):
        self.drift()
        def read(expr, stamp):
            result = self.read(expr, stamp)
            if expr.startswith("changes("):
                result["worker2"] = 4
            return result
        r = self.run_agent(lambda *args: 0, read)
        self.assertEqual(r["status"], "review")
        self.assertIsNone(r["plan"])

    def test_stale_snapshot(self):
        self.data["stamp"]["worker1"] = 92
        self.assertEqual(ig.decide(self.data, 100)[0], "review")

    def test_missing_metric(self):
        self.data["delay_ms"].pop("worker2")
        self.assertEqual(ig.decide(self.data, 100)[0], "review")

    def test_mixed_evidence(self):
        self.drift()
        self.data["rejected_10s"]["worker1"] = 5
        self.assertIsNone(ig.decide(self.data, 100)[2])

    def test_invalid_selection_fails_closed(self):
        self.drift()
        for idx in (-1, 10, "start", True):
            self.assertIsNone(self.run_agent(lambda *args: idx)["plan"])

    def test_unavailable_model(self):
        self.drift()
        def fail(*args):
            raise OSError("offline")
        self.assertEqual(self.run_agent(fail)["status"], "review")

    @patch("investigate.subprocess.run")
    def test_no_execution_on_review(self, run):
        ig.submit({"plan": None}, ["go"])
        with self.assertRaises(ValueError):
            ig.submit({"plan": "start:other"}, ["go"])
        run.assert_not_called()

    def test_paused_container(self):
        self.data["up"]["worker1"] = 0
        self.data["unavailable"] = {"worker1": 1}
        self.assertEqual(ig.decide(self.data, 100, lambda w: "paused")[0], "review")
        self.assertEqual(ig.decide(self.data, 100, lambda w: "exited")[2], "start:worker1")
