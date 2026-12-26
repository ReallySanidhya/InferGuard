import unittest
from lab import Trial, COUNT, FAULT_ID


class LabTests(unittest.IsolatedAsyncioTestCase):
    async def test_repair_and_conservation(self):
        trial = Trial()
        result = await trial.run()
        self.assertEqual(result["restarts"], 1)
        self.assertTrue(result["recovery_ms"] > 0)
        self.assertEqual([r["id"] for r in result["requests"]], list(range(COUNT)))
        self.assertEqual(trial.children[2].returncode, 42)
        self.assertTrue(all(p.returncode is not None for p in trial.children))

    async def test_budget_stops_restart_loop(self):
        trial = Trial(faults=(FAULT_ID, FAULT_ID+3))
        with self.assertRaisesRegex(RuntimeError, "budget exhausted"):
            await trial.run()
        self.assertTrue(all(p.returncode is not None for p in trial.children))

    async def test_healthy_run(self):
        result = await Trial(faults=()).run()
        self.assertEqual(result["restarts"], 0)
        self.assertIsNone(result["recovery_ms"])
