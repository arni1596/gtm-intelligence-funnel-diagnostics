"""Business-hours first-touch sensitivity model for fixed synthetic seller queues."""
from collections import defaultdict
import csv
import heapq
import math
from pathlib import Path
import random
import statistics

ROOT = Path(__file__).parent
DAY = 1440
OPEN = 9 * 60
CLOSE = 17 * 60


def next_open(minute):
    day, clock = divmod(minute, DAY)
    if day % 7 < 5 and clock < CLOSE:
        return max(minute, day * DAY + OPEN)
    day += 1
    while day % 7 >= 5:
        day += 1
    return day * DAY + OPEN


def deadline(arrival, allowance):
    minute = next_open(arrival)
    while allowance > CLOSE - minute % DAY:
        allowance -= CLOSE - minute % DAY
        minute = next_open(minute + CLOSE - minute % DAY)
    return minute + allowance


def load_inputs():
    def read(name):
        with (ROOT / "inputs" / f"{name}.csv").open(newline="", encoding="utf-8") as source:
            return list(csv.DictReader(source))
    accounts = {row["account_id"]: row["segment"] for row in read("accounts")}
    leads = [(int(r["lead_id"]), int(r["seller_id"]), int(r["arrival_day"]),
              float(r["intent"]), accounts[r["account_id"]]) for r in read("leads")]
    slots = {int(r["seller_id"]): int(r["daily_capacity"]) for r in read("sellers")}
    return leads, slots


def scenario(leads, slots, seed, effort, intent_priority, horizon_days=90):
    """Draw the same candidate workload and staffing calendar in paired scenarios."""
    rng = random.Random(seed)
    queues = defaultdict(list)
    closes = {}
    horizon = horizon_days * DAY - 1
    for seller in sorted(slots):
        for day in range(horizon_days):
            # Nominal seller slots imply a mean service duration; release time is illustrative.
            available = rng.random() >= .08
            closes[seller, day] = min(CLOSE, OPEN + round((CLOSE - OPEN) * effort)) if available else OPEN
    for key, seller, day, intent, segment in sorted(leads):
        # Preserve input arrival day; synthesize a morning or afternoon arrival peak.
        clock = round(rng.triangular(7 * 60, 20 * 60, 10 * 60 if rng.random() < .65 else 15 * 60))
        arrival = day * DAY + clock
        mean = (CLOSE - OPEN) / slots[seller]
        duration = max(1, round(rng.triangular(.5 * mean, 1.7 * mean, .8 * mean) / max(1, effort)))
        due = deadline(arrival, 240 if segment == "Enterprise" else 480)
        if arrival <= horizon:
            queues[seller].append((arrival, key, intent, duration, due))

    touched = {}
    wait = []
    for seller, entries in queues.items():
        entries.sort()
        position = 0
        pending = []
        free = 0
        for day in range(horizon_days):
            if day % 7 >= 5:
                continue
            closing = day * DAY + closes[seller, day]
            free = day * DAY + OPEN
            while free < closing:
                while position < len(entries) and entries[position][0] <= free:
                    entry = entries[position]
                    key = (-entry[2], entry[0], entry[1]) if intent_priority else (entry[0], entry[1])
                    heapq.heappush(pending, (key, entry))
                    position += 1
                if not pending:
                    if position == len(entries):
                        break
                    free = max(free, entries[position][0])
                    continue
                _, entry = pending[0]
                if free + entry[3] > closing:
                    break
                heapq.heappop(pending)
                free += entry[3]
                touched[entry[1]] = free
                wait.append(free - entry[0])
    observed = [entry for queue in queues.values() for entry in queue]
    missed = sum(touched.get(key, horizon + 1) > due
                 for _, key, _, _, due in observed if key in touched or due <= horizon)
    assessed = sum(key in touched or due <= horizon for _, key, _, _, due in observed)
    return {"leads": len(observed), "touched": len(touched), "open": len(observed) - len(touched),
            "missed": missed, "assessed": assessed, "pending": len(observed) - assessed,
            "breach_rate": missed / assessed if assessed else None,
            "median_wait_hours": statistics.median(wait) / 60 if wait else None}


def interval(values):
    """Two-sided 95% t interval for ten independent simulation seed means."""
    mean = statistics.mean(values)
    margin = 2.262 * statistics.stdev(values) / math.sqrt(len(values))
    return mean, mean - margin, mean + margin


def compare(leads, slots, efforts=(.5, .75, 1, 1.25)):
    for effort in efforts:
        for seed in range(42, 52):
            for label, priority in [("FIFO", False), ("Intent", True)]:
                yield dict(effort=effort, seed=seed, policy=label,
                           **scenario(leads, slots, seed, effort, priority))


if __name__ == "__main__":
    rows = list(compare(*load_inputs()))
    with (ROOT / "outputs" / "business_hours_sensitivity.csv").open("w", newline="", encoding="utf-8") as dest:
        writer = csv.DictWriter(dest, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
