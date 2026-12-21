import unittest
from pathlib import Path

from queue_report import load_inputs, simulate
from run import rows


class InteractiveReplayTest(unittest.TestCase):
    def test_matches_sql_exports(self):
        leads, capacities = load_inputs()
        root = Path(__file__).resolve().parents[1] / "outputs"
        for reference in rows(root / "scenario_summary.csv"):
            with self.subTest(scenario=reference["scenario_id"]):
                metrics, daily, bands, queues = simulate(
                    leads, capacities, int(reference["capacity_pct"]), reference["policy"] == "Intent")
                for key, column in [("leads", "leads"), ("touched", "touched"), ("backlog", "backlog"),
                                    ("met", "sla_met"), ("breached", "sla_breaches"), ("pending", "sla_pending")]:
                    self.assertEqual(metrics[key], int(reference[column]))
                self.assertAlmostEqual(metrics["breach_rate"], float(reference["sla_breach_rate"]), places=4)
                self.assertEqual(sum(q["Open"] for q in queues), metrics["backlog"])
                self.assertEqual(daily[-1]["Open"], metrics["backlog"])
                self.assertTrue(all(0 <= d["Overdue"] <= d["Open"] for d in daily))

    def test_custom_capacity_and_day_90_pending(self):
        leads = [(1, 1, 89, .9, "Enterprise"), (2, 1, 89, .2, "SMB")]
        metrics, daily, _, _ = simulate(leads, {1: 4}, 35, True)
        self.assertEqual(metrics["met"], 1)
        self.assertEqual(metrics["pending"], 1)
        self.assertEqual(metrics["breach_rate"], 0)
        self.assertEqual(daily[-1]["Open"], 1)


if __name__ == "__main__":
    unittest.main()
