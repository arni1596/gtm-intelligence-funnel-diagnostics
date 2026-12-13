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
        leads = [(7, 1, 0, .2), (9, 1, 0, .9), (8, 1, 0, .9)]
        self.assertEqual(replay(leads, {1: 1}, 100, False), {7: 0, 8: 1, 9: 2})
        self.assertEqual(replay(leads, {1: 1}, 100, True), {8: 0, 9: 1, 7: 2})

    def test_observation_cutoff_keeps_backlog_explicit(self):
        leads = [(1, 5, 89, .3), (2, 5, 89, .2), (3, 8, 89, .1)]
        self.assertEqual(replay(leads, {5: 1, 8: 1}, 15, False), {1: 89, 3: 89})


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
