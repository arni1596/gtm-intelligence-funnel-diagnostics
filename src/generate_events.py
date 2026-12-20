"""Generate synthetic CRM stage events with weekend, skip, and capacity cases."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "funnel_events.parquet"
SEED = 20261220
N_EVENTS = 50_000
N_REPS = 12
REP_DAILY_CAPACITY = 8
STAGES = ("New", "Discovery", "Demo", "Proposal", "Closed Won", "Closed Lost")
SEGMENTS = ("SMB", "Midmarket", "Enterprise")
WINDOW_START = datetime(2026, 1, 5, 9, 0, 0)
WINDOW_END = datetime(2026, 4, 3, 17, 0, 0)


def _business_days(start: datetime, end: datetime) -> list[datetime]:
    days = []
    day = datetime(start.year, start.month, start.day)
    last = datetime(end.year, end.month, end.day)
    while day <= last:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


def _next_business_open(ts: datetime) -> datetime:
    cursor = ts
    while True:
        if cursor.weekday() < 5:
            open_at = cursor.replace(hour=9, minute=0, second=0, microsecond=0)
            close_at = cursor.replace(hour=17, minute=0, second=0, microsecond=0)
            if cursor < open_at:
                return open_at
            if cursor < close_at:
                return cursor
        cursor = (cursor + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)


def _add_business_minutes(ts: datetime, minutes: int) -> datetime:
    cursor = _next_business_open(ts)
    left = minutes
    while left > 0:
        close_at = cursor.replace(hour=17, minute=0, second=0, microsecond=0)
        available = int((close_at - cursor).total_seconds() // 60)
        if left <= available:
            return cursor + timedelta(minutes=left)
        left -= available
        cursor = _next_business_open(close_at)
    return cursor


def _amount(rng: np.random.Generator, segment: str) -> float:
    base = {"SMB": 4200, "Midmarket": 14000, "Enterprise": 38000}[segment]
    return round(float(base * rng.uniform(0.55, 1.65)), 2)


def _journey(rng: np.random.Generator) -> list[str]:
    roll = rng.random()
    if roll < 0.12:
        path = ["New", "Demo", "Proposal"]
    elif roll < 0.22:
        path = ["New", "Discovery", "Demo", "Proposal", "Discovery", "Demo", "Proposal"]
    else:
        path = ["New", "Discovery", "Demo", "Proposal"]
    if rng.random() < 0.62:
        path.append("Closed Won" if rng.random() < 0.38 else "Closed Lost")
    return path


def generate_events(n_events: int = N_EVENTS, seed: int = SEED) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    days = _business_days(WINDOW_START, WINDOW_END)
    # Keep adding business days until the event target is reachable.
    extra = WINDOW_END
    while len(days) < 180:
        extra = extra + timedelta(days=1)
        if extra.weekday() < 5:
            days.append(datetime(extra.year, extra.month, extra.day))
    leads: list[dict] = []
    lead_id = 1

    for day in days:
        # Some days exceed 12 reps * 8 assignments, so the queue carries forward.
        created_today = int(rng.integers(140, 220))
        for _ in range(created_today):
            segment = str(rng.choice(SEGMENTS, p=[0.5, 0.32, 0.18]))
            hour = int(rng.integers(9, 17))
            minute = int(rng.integers(0, 60))
            created = day.replace(hour=hour, minute=minute)
            leads.append(
                {
                    "lead_id": lead_id,
                    "created_ts": created,
                    "segment": segment,
                    "amount": _amount(rng, segment),
                    "path": _journey(rng),
                }
            )
            lead_id += 1
        if day.weekday() == 4:
            for minute in (55, 55, 55, 55):
                segment = str(rng.choice(SEGMENTS))
                leads.append(
                    {
                        "lead_id": lead_id,
                        "created_ts": day.replace(hour=16, minute=minute),
                        "segment": segment,
                        "amount": _amount(rng, segment),
                        "path": _journey(rng),
                    }
                )
                lead_id += 1

    leads.sort(key=lambda row: (row["created_ts"], row["lead_id"]))

    capacity_left = {day.date(): N_REPS * REP_DAILY_CAPACITY for day in days}
    assignment_cutoff = leads[-1]["created_ts"].date()
    rep_cycle = 0
    rows: list[dict] = []
    event_id = 1

    for lead in leads:
        assigned_at = None
        rep_id = None
        cursor_day = _next_business_open(lead["created_ts"])
        # A lead gets the creation day and the next business day. After that it stays unassigned.
        for _ in range(2):
            if cursor_day.date() > assignment_cutoff:
                break
            if cursor_day.weekday() < 5 and capacity_left.get(cursor_day.date(), 0) > 0:
                capacity_left[cursor_day.date()] -= 1
                rep_id = (rep_cycle % N_REPS) + 1
                rep_cycle += 1
                assigned_at = max(lead["created_ts"], cursor_day)
                if assigned_at.hour >= 17 or assigned_at.weekday() >= 5:
                    assigned_at = _next_business_open(assigned_at)
                break
            cursor_day = _next_business_open(
                datetime(cursor_day.year, cursor_day.month, cursor_day.day) + timedelta(days=1)
            )

        rows.append(
            {
                "event_id": event_id,
                "lead_id": lead["lead_id"],
                "created_ts": lead["created_ts"],
                "event_ts": lead["created_ts"],
                "from_stage": None,
                "to_stage": "New",
                "rep_id": pd.NA,
                "segment": lead["segment"],
                "amount": lead["amount"],
                "assigned": False,
            }
        )
        event_id += 1

        if assigned_at is None:
            if len(rows) >= n_events:
                break
            continue

        path = lead["path"]
        event_ts = assigned_at
        for index in range(1, len(path)):
            event_ts = _add_business_minutes(event_ts, int(rng.integers(30, 480)))
            if event_ts > days[-1].replace(hour=17):
                break
            rows.append(
                {
                    "event_id": event_id,
                    "lead_id": lead["lead_id"],
                    "created_ts": lead["created_ts"],
                    "event_ts": event_ts,
                    "from_stage": path[index - 1],
                    "to_stage": path[index],
                    "rep_id": rep_id,
                    "segment": lead["segment"],
                    "amount": lead["amount"],
                    "assigned": True,
                }
            )
            event_id += 1
            if len(rows) >= n_events:
                break
        if len(rows) >= n_events:
            break

    frame = pd.DataFrame(rows[:n_events])
    frame["rep_id"] = frame["rep_id"].astype("Int64")
    frame["assigned"] = frame["assigned"].astype(bool)
    if len(frame) != n_events:
        raise RuntimeError(f"expected {n_events} events, built {len(frame)}")
    return frame


def main() -> None:
    frame = generate_events()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(OUTPUT, index=False)
    friday = frame[
        (frame["to_stage"] == "New")
        & (frame["created_ts"].dt.day_of_week == 4)
        & (frame["created_ts"].dt.hour == 16)
        & (frame["created_ts"].dt.minute == 55)
    ]
    skips = frame[(frame["from_stage"] == "New") & (frame["to_stage"] == "Demo")]
    backward = frame[(frame["from_stage"] == "Proposal") & (frame["to_stage"] == "Discovery")]
    unassigned = frame[(frame["to_stage"] == "New") & (~frame["assigned"])]
    # Creation rows are unassigned until a later event. Count leads with no assigned event.
    assigned_leads = set(frame.loc[frame["assigned"], "lead_id"])
    never = frame.loc[~frame["lead_id"].isin(assigned_leads), "lead_id"].nunique()
    print(f"wrote {len(frame)} events to {OUTPUT}")
    print(f"friday 16:55 creations: {len(friday)}")
    print(f"new to demo skips: {len(skips)}")
    print(f"proposal to discovery returns: {len(backward)}")
    print(f"creation rows: {len(unassigned)}")
    print(f"leads never assigned: {never}")


if __name__ == "__main__":
    main()
