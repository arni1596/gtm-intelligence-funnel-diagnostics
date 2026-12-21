"""Summarize an interactive replay using the same assumptions as run.py."""

from collections import Counter, defaultdict

from run import HORIZON, ROOT, replay, rows


def load_inputs():
    accounts = {int(r["account_id"]): r["segment"] for r in rows(ROOT / "inputs/accounts.csv")}
    leads = sorted(
        (int(r["lead_id"]), int(r["seller_id"]), int(r["arrival_day"]),
         float(r["intent"]), accounts[int(r["account_id"])])
        for r in rows(ROOT / "inputs/leads.csv")
    )
    capacity = {int(r["seller_id"]): int(r["daily_capacity"])
                for r in rows(ROOT / "inputs/sellers.csv")}
    return leads, capacity


def rate(breached, assessed):
    return breached / assessed if assessed else None


def simulate(leads, capacities, capacity_pct, priority):
    """Return summary, daily backlog, intent bands and seller queues."""
    touches = replay([lead[:4] for lead in leads], capacities, capacity_pct, priority)
    counts = Counter(leads=0, met=0, breached=0, pending=0, backlog=0)
    arrivals, worked = Counter(), Counter()
    overdue, late = Counter(), Counter()
    bands = defaultdict(Counter)
    sellers = defaultdict(Counter)
    wait_total = 0
    for lead_id, seller, day, intent, segment in sorted(leads):
        touch = touches.get(lead_id)
        due = day + (0 if segment == "Enterprise" else 1)
        status = ("met" if touch is not None and touch <= due else
                  "breached" if touch is not None or due < HORIZON else "pending")
        band = f"Q{min(int(intent * 4), 3) + 1}"
        arrivals[day] += 1
        for counter in (counts, bands[band], sellers[seller]):
            counter["leads"] += 1
            counter[status] += 1
            counter["backlog"] += touch is None
        if status == "breached":
            overdue[due] += 1
            if touch is not None:
                late[touch] += 1
        if touch is not None:
            worked[touch] += 1
            wait = touch - day
            wait_total += wait
    counts["touched"] = len(touches)
    counts["breach_rate"] = rate(counts["breached"], counts["met"] + counts["breached"])
    counts["mean_wait"] = wait_total / len(touches) if touches else None
    daily = []
    backlog = expired = 0
    for day in range(HORIZON):
        backlog += arrivals[day] - worked[day]
        expired += overdue[day] - late[day]
        daily.append({"Day": day + 1, "Open": backlog, "Overdue": expired})
    cohorts = [{"Intent band": band, "Leads": c["leads"], "Breached": c["breached"],
                "Pending": c["pending"], "Breach rate": rate(c["breached"], c["met"] + c["breached"])}
               for band, c in sorted(bands.items())]
    queues = [{"Seller": seller, "Assigned": c["leads"], "Open": c["backlog"],
               "Available slots": max(1, capacities[seller] * capacity_pct // 100) * HORIZON,
               "Breach rate": rate(c["breached"], c["met"] + c["breached"])}
              for seller, c in sorted(sellers.items(), key=lambda pair: (-pair[1]["backlog"], pair[0]))]
    return dict(counts), daily, cohorts, queues
