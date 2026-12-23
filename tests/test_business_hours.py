import unittest
from pathlib import Path
import csv

from business_hours import DAY, compare, deadline, interval, load_inputs, scenario


class BusinessHoursTest(unittest.TestCase):
    def test_friday_deadline_rolls_to_monday(self):
        self.assertEqual(deadline(4 * DAY + 16 * 60, 120), 7 * DAY + 10 * 60)

    def test_exact_close_counts_as_due_at_close(self):
        self.assertEqual(deadline(16 * 60, 60), 17 * 60)

    def test_same_seed_conserves_work_and_matches_paired_arrivals(self):
        leads, slots = load_inputs()
        fifo = scenario(leads, slots, 42, .75, False)
        self.assertEqual(fifo, scenario(leads, slots, 42, .75, False))
        intent = scenario(leads, slots, 42, .75, True)
        self.assertEqual(fifo["leads"], 12000)
        self.assertEqual(fifo["leads"], intent["leads"])
        for result in (fifo, intent):
            self.assertEqual(result["leads"], result["open"] + result["touched"])
            self.assertEqual(result["leads"], result["assessed"] + result["pending"])
            self.assertLessEqual(result["missed"], result["assessed"])

    def test_committed_seed_export_is_current(self):
        with Path("outputs/business_hours_sensitivity.csv").open(newline="", encoding="utf-8") as handle:
            published = list(csv.DictReader(handle))
        calculated = [{k: str(v) for k, v in row.items()} for row in compare(*load_inputs())]
        self.assertEqual(published, calculated)

    def test_constant_interval(self):
        self.assertEqual(interval([.5] * 10), (.5, .5, .5))
