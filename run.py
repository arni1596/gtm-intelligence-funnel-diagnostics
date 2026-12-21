"""Replay the prototype lead cohort and render PostgreSQL analytical outputs."""

from argparse import ArgumentParser
from collections import defaultdict
from contextlib import contextmanager
import csv
from math import exp
from pathlib import Path
from random import Random
import shutil
import socket
import subprocess
from tempfile import TemporaryDirectory

from excel_report import write_workbook

ROOT = Path(__file__).resolve().parent
HORIZON = 90
CAPACITY_PCTS = (15, 25, 50, 100, 125)
REPORTS = (
    "scenario_summary", "funnel", "funnel_weekly", "seller_capacity",
    "sla_daily", "sla_segments", "validation",
)
INPUTS = {"account": "accounts", "seller": "sellers", "lead": "leads"}


def rows(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def write_csv(path, headers, contents):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(headers)
        writer.writerows(contents)


def replay(leads, capacities, capacity_pct, intent_priority):
    """Assign first touches under the prototype's FIFO or intent-priority queue."""
    arrivals = defaultdict(list)
    for lead_id, seller_id, day, intent in leads:
        arrivals[seller_id, day].append((lead_id, day, intent))

    def queue_order(lead):
        lead_id, day, intent = lead
        return (-intent, day, lead_id) if intent_priority else (day, lead_id)

    touches = {}
    for seller_id, nominal_capacity in capacities.items():
        slots = max(1, nominal_capacity * capacity_pct // 100)
        queue = []
        for day in range(HORIZON):
            queue.extend(arrivals[seller_id, day])
            queue.sort(key=queue_order)
            for lead_id, _, _ in queue[:slots]:
                touches[lead_id] = day
            queue = queue[slots:]
    return touches


def prepare_scenarios(staging):
    leads = sorted(
        (int(row["lead_id"]), int(row["seller_id"]), int(row["arrival_day"]), float(row["intent"]))
        for row in rows(ROOT / "inputs/leads.csv")
    )
    capacities = {
        int(row["seller_id"]): int(row["daily_capacity"])
        for row in rows(ROOT / "inputs/sellers.csv")
    }
    rng = Random(42)
    # Each lead gets the same underlying outcome draws in every scenario.
    draws = {lead_id: (rng.random(), rng.random(), rng.random()) for lead_id, *_ in leads}
    scenarios = [
        (f"{capacity_pct:03d}_{'intent' if priority else 'fifo'}", capacity_pct, priority)
        for capacity_pct in CAPACITY_PCTS for priority in (False, True)
    ]
    write_csv(staging / "scenario.csv", ["scenario_id", "capacity_pct", "intent_priority"], scenarios)

    def outcomes():
        for name, capacity_pct, priority in scenarios:
            touches = replay(leads, capacities, capacity_pct, priority)
            for lead_id, _, arrival_day, intent in leads:
                touch_day = touches.get(lead_id)
                if touch_day is None:
                    yield name, lead_id, "", False, False, False
                    continue
                u, v, w = draws[lead_id]
                qualified = u < (.15 + .55 * intent) * exp(-(touch_day - arrival_day) / 12)
                opportunity = qualified and v < .55
                won = opportunity and w < .30
                yield name, lead_id, touch_day, qualified, opportunity, won

    write_csv(
        staging / "execution.csv",
        ["scenario_id", "lead_id", "touch_day", "qualified", "opportunity", "won"],
        outcomes(),
    )


def call(args, label, quiet=False):
    completed = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if completed.returncode:
        raise RuntimeError(f"{label} failed: {completed.stderr.strip() or completed.stdout.strip()}")
    if not quiet and completed.stdout.strip():
        print(completed.stdout.strip())


@contextmanager
def local_postgres(psql, staging):
    """Start a disposable PostgreSQL cluster bound solely to loopback."""
    suffix = psql.suffix
    initdb = psql.with_name(f"initdb{suffix}")
    ctl = psql.with_name(f"pg_ctl{suffix}")
    db = staging / "pgdata"
    log = staging / "postgresql.log"
    # Debian's default socket directory is /var/run/postgresql, which a
    # non-root local run cannot write. Keep the socket next to the data dir.
    socket_dir = staging / "sock"
    socket_dir.mkdir()
    call(
        [str(initdb), "-D", str(db), "--auth=trust", "--username=gtm_local", "--encoding=UTF8", "--no-locale"],
        "initdb", quiet=True,
    )
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    try:
        # Windows PostgreSQL descendants may inherit launcher handles. Do
        # not wait on a capture pipe that stays open for the server lifetime.
        launch_log = staging / "pg_ctl.log"
        with launch_log.open("wb") as stream:
            started = subprocess.run(
                [str(ctl), "-D", str(db), "-l", str(log), "-w", "start", "-o", f"-h 127.0.0.1 -p {port} -k {socket_dir}"],
                stdout=stream, stderr=subprocess.STDOUT, timeout=70,
            )
        if started.returncode:
            detail = launch_log.read_text(encoding="utf-8", errors="replace")
            raise RuntimeError(f"PostgreSQL startup failed: {detail.strip()}")

        yield f"host=127.0.0.1 port={port} user=gtm_local dbname=postgres connect_timeout=5"
    finally:
        if (db / "postmaster.pid").exists():
            call([str(ctl), "-D", str(db), "-w", "-m", "fast", "stop"], "PostgreSQL shutdown", quiet=True)


def quoted_path(path):
    return "'" + path.resolve().as_posix().replace("'", "''") + "'"


def run_sql(psql, dsn, scratch, exports):
    imports = {table: ROOT / "inputs" / f"{filename}.csv" for table, filename in INPUTS.items()}
    imports.update({name: scratch / f"{name}.csv" for name in ("scenario", "execution")})
    lines = ["SET client_encoding TO 'UTF8';", "BEGIN;", (ROOT / "sql/schema.sql").read_text(encoding="utf-8")]
    lines.extend(
        f"\\copy {table} FROM {quoted_path(path)} WITH (FORMAT CSV, HEADER)"
        for table, path in imports.items()
    )
    lines.append((ROOT / "sql/analysis.sql").read_text(encoding="utf-8"))
    lines.extend(
        f"\\copy (SELECT * FROM {name}) TO {quoted_path(exports / (name + '.csv'))} WITH (FORMAT CSV, HEADER)"
        for name in REPORTS
    )
    lines.extend(("SELECT version() AS postgresql_version;", "COMMIT;"))
    sql_path = scratch / "run.sql"
    sql_path.write_text("\n".join(lines), encoding="utf-8")
    call(
        [str(psql), "-X", "-q", "--no-password", "-v", "ON_ERROR_STOP=1", "-d", dsn, "-f", str(sql_path)],
        "PostgreSQL report",
    )


def write_findings(exports):
    summary = {row["scenario_id"]: row for row in rows(exports / "scenario_summary.csv")}
    reference, busy, ranked, rebalance = [summary[key] for key in
                                            ("100_fifo", "025_fifo", "025_intent", "050_fifo")]
    capacity = [row for row in rows(exports / "seller_capacity.csv") if row["scenario_id"] == "025_fifo"]
    cohorts = [row for row in rows(exports / "sla_segments.csv") if row["scenario_id"] == "025_intent"]
    segment = max((row for row in cohorts if row["dimension"] == "Segment"),
                  key=lambda row: float(row["sla_breach_rate"]))
    alert_days = sum(row["monitor_status"] == "Alert" and row["scenario_id"] == "025_fifo"
                     for row in rows(exports / "sla_daily.csv"))
    backlog_share = sum(int(row["ending_backlog"]) for row in capacity[:5]) / int(busy["backlog"])
    rate = lambda row: f'{float(row["sla_breach_rate"]):.1%}'
    rebound = int(ranked["won"]) - int(busy["won"])
    text = f"""# GTM findings

This analysis replays the prototype’s 90-day synthetic workload. Stage probabilities, SLA targets,
and capacity settings are assumptions. The results guide a pilot design without estimating business impact.

1. **Monitor SLA pressure before using mean wait.** Nominal FIFO processed {int(reference["touched"]):,}
   of {int(reference["leads"]):,} leads. At 25% capacity FIFO left {int(busy["backlog"]):,} open,
   breached {int(busy["sla_breaches"]):,} assessed SLAs ({rate(busy)}) and crossed the seven-day
   alert threshold on {alert_days} days. Use the rolling due-cohort rate with the expired-open count.
2. **Rebalance seller assignments first.** At 25% FIFO, the five largest ending queues held
   {backlog_share:.1%} of backlog. Use Seller Capacity ranks to route the oldest eligible leads to spare
   capacity during a pilot. The 50% FIFO scenario left {int(rebalance["backlog"]):,} open; the tested
   capacity settings do not model headcount, labor cost, or cross-seller routing.
3. **Protect deadlines when using intent priority.** At 25% capacity, intent priority left
   {int(ranked["backlog"]):,} open and produced {rebound:+d} modeled wins versus FIFO. Its assessed
   breach rate was {rate(ranked)}, and {segment["cohort"]} had the highest segment breach rate
   ({rate(segment)}). Pair priority with an aging or deadline override. Compare outcomes across intent
   bands before promoting a queue policy.

The last cohort has fewer observation days by design. Untouched leads past their SLA are breaches;
untouched leads with a future due day are pending and excluded from assessed SLA denominators.
Wait percentiles use touched leads only. Qualifications, opportunities and wins are simulated stage flags.
"""
    (exports / "findings.md").write_text(text, encoding="utf-8")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--psql", default=shutil.which("psql"), help="Path to psql executable")
    parser.add_argument("--output", type=Path, default=ROOT / "outputs")
    connection = parser.add_mutually_exclusive_group(required=True)
    connection.add_argument("--local", action="store_true", help="Use temporary PostgreSQL cluster")
    connection.add_argument("--dsn", help="Use existing PostgreSQL connection; reports use temporary objects only")
    args = parser.parse_args()
    if not args.psql:
        parser.error("provide --psql or add PostgreSQL bin to PATH")
    psql = Path(args.psql).resolve()
    if not psql.is_file():
        parser.error("psql executable does not exist")

    with TemporaryDirectory(prefix="gtm-intelligence-") as temp:
        scratch = Path(temp)
        exports = scratch / "exports"
        exports.mkdir()
        prepare_scenarios(scratch)
        if args.local:
            with local_postgres(psql, scratch) as dsn:
                run_sql(psql, dsn, scratch, exports)
        else:
            run_sql(psql, args.dsn, scratch, exports)
        assertions = rows(exports / "validation.csv")
        failed = [row["test"] for row in assertions if row["passed"] != "t"]
        if failed:
            raise RuntimeError(f"Report invariants failed: {', '.join(failed)}")

        write_findings(exports)
        write_workbook(exports, assertions)
        args.output.mkdir(parents=True, exist_ok=True)
        for result in exports.iterdir():
            shutil.copy2(result, args.output / result.name)
    print(f"{len(assertions)} PostgreSQL assertions passed. Reports saved to {args.output}")


if __name__ == "__main__":
    main()
