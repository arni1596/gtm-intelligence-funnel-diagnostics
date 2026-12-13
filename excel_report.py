"""Write Excel-compatible reporting sheets with no additional Python packages."""

from dataclasses import dataclass
from pathlib import Path
import csv
import re
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

SHEETS = {
    "scenario_summary": "Scenarios",
    "funnel": "Funnel",
    "funnel_weekly": "Weekly Cohorts",
    "seller_capacity": "Seller Capacity",
    "sla_daily": "Daily SLA",
    "sla_segments": "SLA Cohorts",
    "validation": "Quality Checks",
}
INTEGER = re.compile(r"-?(0|[1-9][0-9]*)$")
DECIMAL = re.compile(r"-?(0|[1-9][0-9]*)\.[0-9]+$")
NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CONTENT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"


@dataclass(frozen=True)
class Metric:
    formula: str
    cached: str
    rate: bool = False


def column_name(position):
    label = ""
    while position:
        position, digit = divmod(position - 1, 26)
        label = chr(ord("A") + digit) + label
    return label


def xml_cell(ref, value, style):
    if isinstance(value, Metric):
        return f'<c r="{ref}" s="{3 if value.rate else 0}"><f>{escape(value.formula)}</f><v>{escape(value.cached)}</v></c>'
    if not value:
        return f'<c r="{ref}" s="{style}"/>'
    if style != 1 and (INTEGER.fullmatch(value) or DECIMAL.fullmatch(value)):
        return f'<c r="{ref}" s="{style}"><v>{escape(value)}</v></c>'
    return f'<c r="{ref}" s="{style}" t="inlineStr"><is><t>{escape(value)}</t></is></c>'


def sheet_xml(headers, data, styled_headers=None, report=True):
    if styled_headers is None:
        styled_headers = [title.replace("_", " ").title().replace("Sla", "SLA") for title in headers]
    cols = []
    for i, (header, column) in enumerate(zip(styled_headers, zip(*data), strict=True), 1):
        longest = max(len(str(x)) for x in column if not isinstance(x, Metric)) if any(
            not isinstance(x, Metric) for x in column
        ) else 0
        width = min(56 if report else 74, max(14, len(header) + 4, longest + 2))
        cols.append(f'<col min="{i}" max="{i}" width="{width}" customWidth="1"/>')

    rows = []
    for index, row in enumerate([styled_headers, *data], 1):
        cells = []
        for position, value in enumerate(row, 1):
            if index == 1:
                style = 1
            elif value in {"Alert", "Fail"}:
                style = 4
            elif headers[position - 1].endswith("_rate") and value:
                style = 3
            elif isinstance(value, str) and DECIMAL.fullmatch(value):
                style = 2
            else:
                style = 0
            cells.append(xml_cell(f"{column_name(position)}{index}", value, style))
        row_height = ' ht="26" customHeight="1"' if index == 1 else ""
        rows.append(f'<row r="{index}"{row_height}>{"".join(cells)}</row>')
    last = f"{column_name(len(headers))}{len(data) + 1}"
    filter_xml = f'<autoFilter ref="A1:{last}"/>' if report else ""
    return (
        f'<worksheet xmlns="{NS}"><dimension ref="A1:{last}"/>'
        '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" '
        'activePane="bottomLeft" state="frozen"/><selection pane="bottomLeft" activeCell="A2" '
        'sqref="A2"/></sheetView></sheetViews><sheetFormatPr defaultRowHeight="17"/>'
        f'<cols>{"".join(cols)}</cols><sheetData>{"".join(rows)}</sheetData>'
        f'{filter_xml}</worksheet>'
    )


def read_report(path):
    with path.open(encoding="utf-8", newline="") as report:
        reader = csv.reader(report)
        return next(reader), list(reader)


def overview(headers, scenarios, assertions):
    last = len(scenarios) + 1
    full = {row[0]: dict(zip(headers, row, strict=True)) for row in scenarios}
    keys = ("touched", "backlog", "won", "sla_breach_rate")
    result = []
    for i, name in enumerate(("100_fifo", "025_fifo", "025_intent", "050_fifo"), 2):
        stats = []
        for key in keys:
            column = column_name(headers.index(key) + 1)
            stats.append(Metric(
                f"INDEX(Scenarios!${column}$2:${column}${last},MATCH(A{i},Scenarios!$A$2:$A${last},0))",
                full[name][key], rate=key.endswith("_rate"),
            ))
        result.append([name, *stats])
    result.extend([
        ["", "", "", "", ""],
        ["Readout", "", "", "", ""],
        ["Scope: synthetic prototype, 90 days from day 0 to 89", "", "", "", ""],
        ["Capacity % scales a seller’s modeled slots; it is not headcount", "", "", "", ""],
        ["Baseline: 100_fifo. Stress: 025_fifo and 025_intent.", "", "", "", ""],
        ["SLA: Enterprise by same day; all other leads by next day", "", "", "", ""],
        ["Daily SLA: alert at 15% trailing breach rate and 30+ due", "", "", "", ""],
        ["SLA rates exclude pending leads; wait uses touched leads", "", "", "", ""],
        [f"Reconciliation checks passed: {len(assertions)}", "", "", "", ""],
    ])
    return ["Scenario or reading note", "Touched", "Open backlog", "Modeled wins", "SLA breach rate"], result


STYLES = f"""<styleSheet xmlns="{NS}">
<numFmts count="1"><numFmt numFmtId="164" formatCode="0.0%;-0.0%"/></numFmts>
<fonts count="3">
 <font><sz val="11"/><color rgb="FF172C3D"/><name val="Aptos"/></font>
 <font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Aptos"/></font>
 <font><b/><sz val="11"/><color rgb="FF8C2600"/><name val="Aptos"/></font>
</fonts>
<fills count="4">
 <fill><patternFill patternType="none"/></fill>
 <fill><patternFill patternType="gray125"/></fill>
 <fill><patternFill patternType="solid"><fgColor rgb="FF153950"/><bgColor indexed="64"/></patternFill></fill>
 <fill><patternFill patternType="solid"><fgColor rgb="FFFFE4D4"/><bgColor indexed="64"/></patternFill></fill>
</fills>
<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="5">
 <xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
 <xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="center"/></xf>
 <xf numFmtId="2" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
 <xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
 <xf numFmtId="0" fontId="2" fillId="3" borderId="0" xfId="0" applyFont="1" applyFill="1"/>
</cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>"""


def write_workbook(exports: Path, assertions):
    reports = {label: read_report(exports / f"{name}.csv") for name, label in SHEETS.items()}
    highlights, examples = overview(*reports["Scenarios"], assertions)
    worksheets = {"Overview": sheet_xml(highlights, examples, highlights, report=False)}
    for name, (headers, data) in reports.items():
        if name == "Quality Checks":
            data = [[test, "Pass" if passed == "t" else "Fail"] for test, passed in data]
        worksheets[name] = sheet_xml(headers, data)

    workbook_sheets = []
    workbook_relations = []
    types = []
    with ZipFile(exports / "gtm_intelligence.xlsx", mode="w") as workbook:
        def write_part(name, xml):
            # ZipInfo defaults to the ZIP epoch for repeatable sidecar hashes.
            workbook.writestr(ZipInfo(name), xml, compress_type=ZIP_DEFLATED)

        for i, (name, sheet) in enumerate(worksheets.items(), 1):
            path = f"worksheets/sheet{i}.xml"
            workbook_sheets.append(f'<sheet name="{name}" sheetId="{i}" r:id="rId{i}"/>')
            workbook_relations.append(f'<Relationship Id="rId{i}" Type="{REL_NS}/worksheet" Target="{path}"/>')
            types.append(f'<Override PartName="/xl/{path}" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>')
            write_part("xl/" + path, sheet)
        workbook_relations.append(f'<Relationship Id="rIdStyles" Type="{REL_NS}/styles" Target="styles.xml"/>')
        write_part("xl/styles.xml", STYLES)
        write_part("xl/workbook.xml",
                          f'<workbook xmlns="{NS}" xmlns:r="{REL_NS}"><bookViews><workbookView/></bookViews>'
                          f'<sheets>{"".join(workbook_sheets)}</sheets><calcPr fullCalcOnLoad="1"/></workbook>')
        write_part("xl/_rels/workbook.xml.rels",
                          f'<Relationships xmlns="{PACKAGE_NS}">{"".join(workbook_relations)}</Relationships>')
        write_part("_rels/.rels",
                          f'<Relationships xmlns="{PACKAGE_NS}"><Relationship Id="rId1" '
                          f'Type="{REL_NS}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        write_part("[Content_Types].xml",
                          f'<Types xmlns="{CONTENT_NS}"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                          '<Default Extension="xml" ContentType="application/xml"/>'
                          '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                          '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                          f'{"".join(types)}</Types>')
