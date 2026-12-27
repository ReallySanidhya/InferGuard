import unittest
from dashboard import aggregate


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.data = {key: {f"worker{i}:8080": {100: value} for i in (1, 2, 3)}
                     for key, value in dict(up=1, rate=20, duration=1, queue=2,
                                            delay=40, reject=0, stamp=99).items()}

    def test_weighted_mean(self):
        self.data["rate"]["worker3:8080"][100] = 10
        sample = aggregate(self.data, 100)
        self.assertEqual(sample["rate"], 50)
        self.assertEqual(sample["latency"], 60)
        self.assertEqual(sample["queue"], 6)

    def test_down_worker(self):
        self.data["up"]["worker2:8080"][100] = 0
        self.data["duration"].pop("worker2:8080")
        sample = aggregate(self.data, 100)
        self.assertEqual(sample["rate"], 40)
        self.assertEqual(sample["latency"], 50)
        self.assertIsNone(sample["workers"][1]["delay"])

    def test_stale_sample_is_gap(self):
        self.data["stamp"]["worker1:8080"][100] = 90
        self.assertIsNone(aggregate(self.data, 100))

    def test_missing_sample_is_gap(self):
        self.data["rate"].pop("worker1:8080")
        self.assertIsNone(aggregate(self.data, 100))
