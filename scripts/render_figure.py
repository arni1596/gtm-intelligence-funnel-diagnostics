"""Redraw assets/study.svg and assets/detail.svg from the published GTM exports.

Reads outputs/scenario_summary.csv and outputs/seller_capacity.csv.
Does not replay the lead queue.
"""

from __future__ import annotations

import csv
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / "outputs" / "scenario_summary.csv"
SELLERS = ROOT / "outputs" / "seller_capacity.csv"

PAPER = "#faf4e9"
INK = "#24183b"
PLUM = "#6438a2"
PEACH = "#fbd2b0"
NIGHT = "#17243a"
SERIF = "Georgia, 'Times New Roman', Times, serif"
SANS = "'Segoe UI', Helvetica, Arial, sans-serif"


def esc(value: str) -> str:
    return escape(str(value), {"'": "&apos;", '"': "&quot;"})


def text(x, y, value, size, fill, font, weight="400", anchor="start", spacing=None, opacity=None):
    extra = ""
    if spacing is not None:
        extra += f' letter-spacing="{spacing}"'
    if opacity is not None:
        extra += f' fill-opacity="{opacity}"'
    return (
        f'<text x="{x}" y="{y}" fill="{fill}" font-family="{font}" font-size="{size}" '
        f'font-weight="{weight}" text-anchor="{anchor}"{extra}>{esc(value)}</text>'
    )


def document(width, height, title, desc, parts):
    body = "\n  ".join(parts)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img">\n'
        f"  <title>{esc(title)}</title>\n"
        f"  <desc>{esc(desc)}</desc>\n"
        f'  <rect width="{width}" height="{height}" fill="{PAPER}"/>\n'
        f"  {body}\n"
        f"</svg>\n"
    )


def count(value) -> str:
    return f"{int(value):,}"


def rate_label(value: str) -> str:
    shown = (Decimal(value) * Decimal(100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    rendered = format(shown, "f").rstrip("0").rstrip(".")
    return f"{rendered}%"


def read_csv(path: Path):
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def load():
    scenarios = read_csv(SCENARIOS)
    sellers = read_csv(SELLERS)
    by_key = {}
    for row in scenarios:
        key = (int(row["capacity_pct"]), row["policy"])
        if key in by_key:
            raise SystemExit(f"Duplicate scenario for {key}")
        by_key[key] = row
    capacities = sorted({capacity for capacity, _policy in by_key})
    for capacity in capacities:
        if (capacity, "FIFO") not in by_key or (capacity, "Intent") not in by_key:
            raise SystemExit(f"Capacity {capacity} is missing FIFO or Intent")
        fifo = by_key[(capacity, "FIFO")]
        intent = by_key[(capacity, "Intent")]
        if fifo["leads"] != "12000" or intent["leads"] != "12000":
            raise SystemExit("Lead count is not 12,000 in every scenario")
        if fifo["backlog"] != intent["backlog"]:
            raise SystemExit(f"Backlog differs between policies at {capacity}%")
    focus = by_key[(25, "FIFO")]
    if focus["backlog"] != "1195":
        raise SystemExit(f"25% FIFO backlog is {focus['backlog']}, not 1,195")
    queues = [row for row in sellers if row["scenario_id"] == "025_fifo"]
    if sum(int(row["ending_backlog"]) for row in queues) != 1195:
        raise SystemExit("25% FIFO seller ending backlog does not sum to 1,195")
    ranked = sorted(queues, key=lambda row: (int(row["backlog_rank"]), int(row["seller_id"])))
    top = ranked[:5]
    if [int(row["backlog_rank"]) for row in top] != [1, 2, 3, 4, 5]:
        raise SystemExit("Five distinct seller ranks are not present for 25% FIFO")
    held = sum(int(row["ending_backlog"]) for row in top)
    share = (Decimal(held) / Decimal(1195) * Decimal(100)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    if share != Decimal("57.1"):
        raise SystemExit(f"Five-queue share rounds to {share}, not 57.1%")
    return {
        "by_key": by_key,
        "capacities": capacities,
        "top": top,
        "held": held,
        "rest": 1195 - held,
        "queues": len(queues),
        "share": share,
    }


def study(facts):
    held = facts["held"]
    rest = facts["rest"]
    title = "At 25% FIFO capacity, 1,195 synthetic leads remain open"
    desc = (
        "12,000 synthetic leads. At 25% FIFO capacity, 1,195 leads remain open and "
        f"five seller queues hold {held} of them, 57.1% of that backlog."
    )
    bar_x = Decimal(500)
    bar_w = Decimal(640)
    five_w = (Decimal(held) / Decimal(1195) * bar_w).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    rest_w = bar_w - five_w
    parts = [
        text(48, 52, "GTM INTELLIGENCE", 16, PLUM, SANS, spacing="1.8"),
        text(1152, 52, "12,000 SYNTHETIC LEADS", 16, INK, SANS, anchor="end", opacity="0.72"),
        '<line x1="48" y1="72" x2="1152" y2="72" stroke="#6438a2" stroke-width="1.5"/>',
        text(48, 132, "1,195 leads remain open", 48, INK, SERIF),
        text(
            48,
            176,
            "At 25% FIFO capacity, five seller queues hold 57.1% of that backlog.",
            20,
            INK,
            SANS,
        ),
        '<rect x="48" y="214" width="380" height="456" fill="#17243a"/>',
        text(76, 262, "25% FIFO CAPACITY", 16, PEACH, SANS, spacing="1.4"),
        text(76, 340, "1,195", 72, PAPER, SERIF),
        text(76, 384, "open leads", 22, PAPER, SANS),
        '<line x1="76" y1="416" x2="380" y2="416" stroke="#faf4e9" stroke-opacity="0.28"/>',
        text(76, 462, "57.1%", 40, PEACH, SERIF),
        text(76, 500, f"{count(held)} of 1,195 open leads", 18, PAPER, SANS),
        text(76, 536, f"in five of {facts['queues']} seller queues", 18, PAPER, SANS, opacity="0.82"),
        text(76, 620, "Not a Salesforce measurement", 16, PEACH, SANS),
        text(500, 250, "FIVE QUEUES AND THE REST", 16, PLUM, SANS, spacing="1.2"),
        f'<rect x="{bar_x}" y="272" width="{five_w}" height="36" fill="{PLUM}"/>',
        f'<rect x="{bar_x + five_w}" y="272" width="{rest_w}" height="36" fill="{PEACH}" stroke="#6438a2" stroke-width="1.5"/>',
        text(500, 336, f"Five queues · {count(held)}", 16, INK, SANS),
        text(1140, 336, f"Other queues · {count(rest)}", 16, INK, SANS, anchor="end"),
        text(500, 390, "ENDING BACKLOG IN THE FIVE QUEUES", 16, PLUM, SANS, spacing="1.2"),
    ]
    largest = max(int(row["ending_backlog"]) for row in facts["top"])
    scale = Decimal(460) / Decimal(largest)
    for index, row in enumerate(facts["top"]):
        backlog = int(row["ending_backlog"])
        y = 420 + index * 48
        width = (Decimal(backlog) * scale).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        parts.append(text(500, y + 22, f"Seller {row['seller_id']}", 18, INK, SANS))
        parts.append(f'<rect x="660" y="{y}" width="{width}" height="28" fill="{PLUM}"/>')
        parts.append(text(670 + width, y + 20, count(backlog), 18, INK, SANS))
    parts.append(
        text(
            48,
            710,
            "Sources outputs/scenario_summary.csv (025_fifo) and outputs/seller_capacity.csv · Synthetic leads, not a Salesforce measurement",
            16,
            INK,
            SANS,
            opacity="0.72",
        )
    )
    return document(1200, 748, title, desc, parts)


def detail(facts):
    title = "Capacity and assessed SLA breach rate"
    desc = (
        "On 12,000 synthetic leads, FIFO and intent leave the same open backlog at each capacity. "
        "Assessed SLA breach rates differ, including 45.73% FIFO and 19.98% intent at 25% capacity."
    )
    parts = [
        text(48, 52, "GTM INTELLIGENCE", 16, PLUM, SANS, spacing="1.8"),
        text(1152, 52, "12,000 SYNTHETIC LEADS", 16, INK, SANS, anchor="end", opacity="0.72"),
        '<line x1="48" y1="72" x2="1152" y2="72" stroke="#6438a2" stroke-width="1.5"/>',
        text(48, 128, "Same backlog, different SLA", 46, INK, SERIF),
        text(
            48,
            170,
            "Open backlog matches across FIFO and intent. The assessed breach rate does not.",
            20,
            INK,
            SANS,
        ),
        text(48, 224, "CAPACITY", 15, PLUM, SANS, spacing="1.1"),
        text(210, 224, "OPEN LEADS", 15, PLUM, SANS, spacing="1.1"),
        text(430, 224, "FIFO BREACH RATE", 15, PLUM, SANS, spacing="1.1"),
        text(860, 224, "INTENT BREACH RATE", 15, PLUM, SANS, spacing="1.1"),
    ]
    track = Decimal(250)
    for index, capacity in enumerate(facts["capacities"]):
        fifo = facts["by_key"][(capacity, "FIFO")]
        intent = facts["by_key"][(capacity, "Intent")]
        y = 248 + index * 92
        if capacity == 25:
            parts.append(f'<rect x="36" y="{y - 8}" width="1128" height="84" fill="{PEACH}"/>')
        parts.append(text(48, y + 36, f"{capacity}%", 26, INK, SERIF))
        parts.append(text(210, y + 28, count(fifo["backlog"]), 24, INK, SERIF))
        parts.append(text(210, y + 52, "both policies", 15, INK, SANS, opacity="0.7"))
        for row, color, label_x in ((fifo, PLUM, 430), (intent, NIGHT, 860)):
            rate = Decimal(row["sla_breach_rate"])
            width = (rate * track).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            track_fill = PAPER if capacity == 25 else PEACH
            parts.append(
                f'<rect x="{label_x}" y="{y + 14}" width="{track}" height="16" fill="{track_fill}" '
                f'stroke="#6438a2" stroke-width="1"/>'
            )
            if width > 0:
                parts.append(
                    f'<rect x="{label_x}" y="{y + 14}" width="{width}" height="16" fill="{color}"/>'
                )
            parts.append(
                text(
                    label_x,
                    y + 52,
                    f"{rate_label(row['sla_breach_rate'])} · {count(row['sla_breaches'])} breached",
                    16,
                    INK,
                    SANS,
                )
            )
    parts.extend(
        [
            text(
                48,
                732,
                "Source outputs/scenario_summary.csv · sla_breach_rate and backlog as stored · Synthetic leads, not a Salesforce measurement",
                16,
                INK,
                SANS,
                opacity="0.72",
            )
        ]
    )
    return document(1200, 768, title, desc, parts)


def main():
    facts = load()
    assets = ROOT / "assets"
    assets.mkdir(exist_ok=True)
    (assets / "study.svg").write_text(study(facts), encoding="utf-8")
    (assets / "detail.svg").write_text(detail(facts), encoding="utf-8")
    focus = facts["by_key"][(25, "FIFO")]
    paired = facts["by_key"][(25, "Intent")]
    print(f"leads {focus['leads']} synthetic")
    print(f"25% FIFO backlog {focus['backlog']}")
    print(f"five queues {facts['held']} share {facts['share']}%")
    print(f"25% breach FIFO {focus['sla_breach_rate']} intent {paired['sla_breach_rate']}")
    for capacity in facts["capacities"]:
        fifo = facts["by_key"][(capacity, "FIFO")]
        intent = facts["by_key"][(capacity, "Intent")]
        print(
            f"{capacity}% backlog {fifo['backlog']} "
            f"FIFO {fifo['sla_breach_rate']} ({fifo['sla_breaches']}) "
            f"Intent {intent['sla_breach_rate']} ({intent['sla_breaches']})"
        )
    print(f"sources {SCENARIOS} {SELLERS}")


if __name__ == "__main__":
    main()
