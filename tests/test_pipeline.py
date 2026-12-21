from collections import defaultdict
import csv
from decimal import Decimal
from pathlib import Path
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from excel_report import NS, SHEETS
from run import replay

OUTPUT = Path(__file__).resolve().parents[1] / "outputs"
XML = {"x": NS}


def csv_rows(name):
    with (OUTPUT / f"{name}.csv").open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def cell_text(element):
    data = element.find("x:v", XML)
    if data is None:
        data = element.find("x:is/x:t", XML)
    return data.text if data is not None and data.text is not None else ""


class ReplayTest(unittest.TestCase):
    def test_first_touch_order_and_id_tiebreak(self):
        seller = "0051U00000NwR2aQAF"
        low = "00Q1U00001Kp7c1QAR"
        later = "00Q1U00001Kp9m4QAR"
        earlier = "00Q1U00001Kp8d2QAR"
        leads = [
            (low, seller, 0, 0.214883),
            (later, seller, 0, 0.901442),
            (earlier, seller, 0, 0.901442),
        ]
        self.assertEqual(replay(leads, {seller: 18}, 6, False), {low: 0, earlier: 1, later: 2})
        self.assertEqual(replay(leads, {seller: 18}, 6, True), {earlier: 0, later: 1, low: 2})

    def test_observation_cutoff_keeps_backlog_explicit(self):
        overflow = "0051U00000NwS3bQAF"
        spare = "0051U00000NwT4cQAF"
        first = "00Q1U00001Mq1a7QAR"
        stuck = "00Q1U00001Mq2b9QAR"
        other = "00Q1U00001Mq3c4QAR"
        leads = [
            (first, overflow, 89, 0.318204),
            (stuck, overflow, 89, 0.207551),
            (other, spare, 89, 0.094118),
        ]
        self.assertEqual(
            replay(leads, {overflow: 4, spare: 6}, 15, False),
            {first: 89, other: 89},
        )


class ReportTest(unittest.TestCase):
    def test_validation_and_sla_coverage(self):
        validation = csv_rows("validation")
        self.assertEqual(len(validation), 11)
        self.assertTrue(all(row["passed"] == "t" for row in validation))
        daily = defaultdict(list)
        for row in csv_rows("sla_daily"):
            daily[row["scenario_id"]].append(row)
        self.assertEqual(set(daily), {row["scenario_id"] for row in csv_rows("scenario_summary")})
        for scenario, report in daily.items():
            self.assertEqual([int(row["day"]) for row in report], list(range(90)), scenario)
            self.assertTrue(all(int(row["expired_open"]) <= int(row["open_backlog"]) for row in report))

    def test_workbook_matches_postgresql_exports(self):
        with ZipFile(OUTPUT / "gtm_intelligence.xlsx") as book:
            self.assertIsNone(book.testzip())
            names = ET.fromstring(book.read("xl/workbook.xml"))
            self.assertEqual([sheet.attrib["name"] for sheet in names.findall("x:sheets/x:sheet", XML)],
                             ["Overview", *SHEETS.values()])
            overview = ET.fromstring(book.read("xl/worksheets/sheet1.xml"))
            formulas = overview.findall(".//x:f", XML)
            self.assertEqual(len(formulas), 16)
            self.assertTrue(all("MATCH(" in item.text and "Scenarios!" in item.text for item in formulas))
            for index, name in enumerate(SHEETS, 2):
                tree = ET.fromstring(book.read(f"xl/worksheets/sheet{index}.xml"))
                expected = csv_rows(name)
                xml_rows = tree.findall("x:sheetData/x:row", XML)[1:]
                self.assertEqual(len(xml_rows), len(expected), name)
                for row, sql_result in zip(xml_rows, expected, strict=True):
                    values = [cell_text(cell) for cell in row]
                    expected_values = list(sql_result.values())
                    if name == "validation":
                        expected_values[1] = "Pass" if expected_values[1] == "t" else "Fail"
                    self.assertEqual(values, expected_values, name)

    def test_baseline_and_stress_signal(self):
        summaries = {row["scenario_id"]: row for row in csv_rows("scenario_summary")}
        self.assertEqual(len(summaries), 10)
        self.assertEqual(int(summaries["100_fifo"]["leads"]), 12000)
        self.assertEqual(int(summaries["100_fifo"]["backlog"]), 0)
        fifo, intent = summaries["025_fifo"], summaries["025_intent"]
        self.assertGreater(int(fifo["backlog"]), 0)
        self.assertEqual(fifo["touched"], intent["touched"])
        self.assertGreater(Decimal(fifo["sla_breach_rate"]), Decimal(summaries["050_fifo"]["sla_breach_rate"]))


if __name__ == "__main__":
    unittest.main()
