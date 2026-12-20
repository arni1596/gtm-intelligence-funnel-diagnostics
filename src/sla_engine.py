"""Business-hours SLA metrics and a rep-capacity what-if."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PARQUET = ROOT / "data" / "funnel_events.parquet"
SQL_DIR = ROOT / "sql"
GENERATED_REPS = 12
REP_DAILY_CAPACITY = 8
DEFAULT_SLA_HOURS = 4.0


def validate_events(frame: pd.DataFrame) -> pd.DataFrame:
    required = {
        "event_id",
        "lead_id",
        "created_ts",
        "event_ts",
        "from_stage",
        "to_stage",
        "rep_id",
        "segment",
        "amount",
        "assigned",
    }
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"missing columns: {', '.join(missing)}")

    checked = frame.copy()
    for column in ("created_ts", "event_ts"):
        parsed = pd.to_datetime(checked[column], errors="coerce")
        bad = parsed.isna()
        if bool(bad.any()):
            row = int(checked.index[bad][0])
            value = checked.loc[row, column]
            raise ValueError(f"{column} is null or malformed at row {row}: {value!r}")
        checked[column] = parsed
    return checked


def load_events(path: Path | str = DEFAULT_PARQUET) -> pd.DataFrame:
    frame = pd.read_parquet(path)
    return validate_events(frame)


def _business_seconds_before(ts: datetime) -> float:
    """Business seconds from Monday 2020-01-06 00:00 up to ts, clipped to 09:00-17:00."""
    origin = datetime(2020, 1, 6)
    if ts <= origin:
        return 0.0
    day = datetime(ts.year, ts.month, ts.day)
    elapsed_days = (day - origin).days
    weeks, weekday = divmod(elapsed_days, 7)
    full_days = weeks * 5 + min(weekday, 5)
    seconds = full_days * 8 * 3600
    if ts.weekday() < 5:
        opened = day.replace(hour=9)
        closed = day.replace(hour=17)
        if ts > opened:
            seconds += (min(ts, closed) - opened).total_seconds()
    return seconds


def business_hours(start: datetime, end: datetime) -> float:
    if pd.isna(start) or pd.isna(end):
        raise ValueError("business_hours requires two timestamps")
    start_ts = pd.Timestamp(start).to_pydatetime()
    end_ts = pd.Timestamp(end).to_pydatetime()
    if end_ts <= start_ts:
        return 0.0
    return (_business_seconds_before(end_ts) - _business_seconds_before(start_ts)) / 3600.0


def _connect(frame: pd.DataFrame) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.register("funnel_events_raw", frame)
    con.execute(
        """
        CREATE TEMP TABLE funnel_events AS
        SELECT
            event_id,
            lead_id,
            CAST(created_ts AS TIMESTAMP) AS created_ts,
            CAST(event_ts AS TIMESTAMP) AS event_ts,
            from_stage,
            to_stage,
            rep_id,
            segment,
            amount,
            assigned
        FROM funnel_events_raw
        """
    )
    con.execute((SQL_DIR / "business_hours.sql").read_text(encoding="utf-8"))
    con.execute((SQL_DIR / "funnel_metrics.sql").read_text(encoding="utf-8"))
    return con


def compute_metrics(
    frame: pd.DataFrame,
    sla_target_hours: float = DEFAULT_SLA_HOURS,
) -> dict:
    checked = validate_events(frame)
    con = _connect(checked)
    try:
        leads = con.execute(
            """
            SELECT
                lead_id,
                segment,
                amount,
                created_ts,
                first_response_ts,
                rep_id,
                current_stage,
                ever_assigned,
                raw_response_hours,
                business_response_hours,
                is_open,
                (NOT ever_assigned OR business_response_hours > ?) AS breached
            FROM lead_sla
            """,
            [sla_target_hours],
        ).df()
        conversion = con.execute(
            """
            WITH reached AS (
                SELECT to_stage AS stage, count(DISTINCT lead_id) AS leads
                FROM funnel_events
                GROUP BY to_stage
            ),
            total AS (
                SELECT count(DISTINCT lead_id) AS leads FROM funnel_events
            )
            SELECT
                reached.stage,
                reached.leads,
                reached.leads::DOUBLE / total.leads AS conversion_rate
            FROM reached
            CROSS JOIN total
            """
        ).df()
        stage_time = con.execute(
            """
            SELECT
                stage_name AS stage,
                median(business_hours(entered_ts, left_ts)) AS median_business_hours,
                count(*) AS completed_spans
            FROM stage_spans
            WHERE left_ts IS NOT NULL
            GROUP BY stage_name
            """
        ).df()
        by_rep = con.execute(
            """
            SELECT
                rep_id,
                count(*) AS leads,
                avg(CASE WHEN NOT ever_assigned OR business_response_hours > ? THEN 1.0 ELSE 0.0 END) AS breach_rate,
                median(business_response_hours) AS median_business_hours
            FROM lead_sla
            WHERE ever_assigned
            GROUP BY rep_id
            ORDER BY rep_id
            """,
            [sla_target_hours],
        ).df()
        by_segment = con.execute(
            """
            SELECT
                segment,
                count(*) AS leads,
                avg(CASE WHEN NOT ever_assigned OR business_response_hours > ? THEN 1.0 ELSE 0.0 END) AS breach_rate,
                median(business_response_hours) AS median_business_hours
            FROM lead_sla
            GROUP BY segment
            ORDER BY segment
            """,
            [sla_target_hours],
        ).df()
    finally:
        con.close()

    leads["breached"] = leads["breached"].fillna(False).astype(bool)
    at_risk = leads["is_open"] & (leads["breached"] | ~leads["ever_assigned"])
    responded = leads.loc[leads["ever_assigned"], "business_response_hours"]
    return {
        "leads": leads,
        "conversion": conversion,
        "stage_time": stage_time,
        "by_rep": by_rep,
        "by_segment": by_segment,
        "breach_rate": float(leads["breached"].mean()) if len(leads) else 0.0,
        "at_risk_pipeline": float(leads.loc[at_risk, "amount"].sum()),
        "median_response_hours": float(responded.median()) if len(responded) else 0.0,
        "lead_count": len(leads),
    }


def _next_business_open(ts: datetime) -> datetime:
    cursor = ts
    while True:
        if cursor.weekday() < 5:
            opened = cursor.replace(hour=9, minute=0, second=0, microsecond=0)
            closed = cursor.replace(hour=17, minute=0, second=0, microsecond=0)
            if cursor < opened:
                return opened
            if cursor < closed:
                return cursor
        cursor = (cursor + timedelta(days=1)).replace(
            hour=9, minute=0, second=0, microsecond=0
        )


def scale_arrivals(arrivals: pd.DataFrame, multiplier: float) -> pd.DataFrame:
    """Scale arrivals across the original observation period, not its prefix.

    Systematic sampling uses evenly spaced positions in chronological order.
    When volume increases, repeated source rows receive distinct synthetic IDs.
    The original temporal distribution is approximated, not re-estimated.
    """
    if multiplier <= 0:
        raise ValueError("multiplier must be positive")
    ordered = arrivals.sort_values(["created_ts", "lead_id"]).reset_index(drop=True)
    count = len(ordered)
    if count == 0:
        return ordered.copy()
    target = max(1, round(count * multiplier))
    positions = [(i * count) // target for i in range(target)]
    if target == 1:
        positions = [count // 2]
    elif target < count:
        positions = [(i * (count - 1)) // (target - 1) for i in range(target)]
    scaled = ordered.iloc[positions].copy().reset_index(drop=True)
    if target > count:
        duplicate = scaled["lead_id"].duplicated()
        first_new_id = int(ordered["lead_id"].max()) + 1
        scaled.loc[duplicate, "lead_id"] = range(first_new_id, first_new_id + int(duplicate.sum()))
    return scaled.sort_values(["created_ts", "lead_id"]).reset_index(drop=True)


def simulate_capacity(
    frame: pd.DataFrame,
    lead_volume_multiplier: float,
    active_reps: int,
    sla_target_hours: float,
    include_leads: bool = True,
) -> dict:
    if lead_volume_multiplier <= 0:
        raise ValueError("lead_volume_multiplier must be positive")
    if active_reps < 1:
        raise ValueError("active_reps must be at least 1")
    if sla_target_hours <= 0:
        raise ValueError("sla_target_hours must be positive")

    checked = validate_events(frame)
    con = duckdb.connect()
    try:
        con.register("funnel_events", checked)
        con.execute((SQL_DIR / "capacity_sim.sql").read_text(encoding="utf-8"))
        arrivals = con.execute("SELECT * FROM lead_arrivals").df()
    finally:
        con.close()

    arrivals["created_ts"] = pd.to_datetime(arrivals["created_ts"])
    arrivals = arrivals.sort_values(["created_ts", "lead_id"]).reset_index(drop=True)
    sample = scale_arrivals(arrivals, lead_volume_multiplier)

    cutoff = pd.Timestamp(checked["event_ts"].max()).to_pydatetime()
    capacity_left: dict = {}
    breaches = 0
    backlog_hours = 0.0
    response_hours: list[float] = []
    at_risk_pipeline = 0.0
    simulated_rows: list[dict] = []

    for row in sample.itertuples(index=False):
        created = pd.Timestamp(row.created_ts).to_pydatetime()
        assigned_at = None
        cursor = _next_business_open(created)
        # Match the generator: try the creation day and the next business day.
        for _ in range(2):
            if cursor > cutoff:
                break
            day = cursor.date()
            capacity_left.setdefault(day, active_reps * REP_DAILY_CAPACITY)
            if cursor.weekday() < 5 and capacity_left[day] > 0:
                capacity_left[day] -= 1
                assigned_at = max(created, cursor)
                break
            cursor = _next_business_open(
                datetime(cursor.year, cursor.month, cursor.day) + timedelta(days=1)
            )
        waited_until = assigned_at if assigned_at is not None else min(cursor, cutoff)
        waited = business_hours(created, waited_until)
        backlog_hours += waited
        if assigned_at is not None:
            response_hours.append(waited)
        breached = assigned_at is None or waited > sla_target_hours
        if breached:
            breaches += 1
            at_risk_pipeline += float(row.amount)
        if include_leads:
            simulated_rows.append(
                {
                    "lead_id": int(row.lead_id),
                    "segment": row.segment,
                    "amount": float(row.amount),
                    "created_ts": created,
                    "first_response_ts": assigned_at,
                    "business_response_hours": waited,
                    "assigned": assigned_at is not None,
                    "breached": breached,
                }
            )

    lead_count = len(sample)
    response_hours.sort()
    if response_hours:
        mid = len(response_hours) // 2
        if len(response_hours) % 2:
            median_response = response_hours[mid]
        else:
            median_response = (response_hours[mid - 1] + response_hours[mid]) / 2
    else:
        median_response = 0.0
    return {
        "lead_count": lead_count,
        "breach_rate": breaches / lead_count if lead_count else 0.0,
        "backlog_hours": backlog_hours,
        "breaches": breaches,
        "median_response_hours": median_response,
        "at_risk_pipeline": at_risk_pipeline,
        "leads": pd.DataFrame(simulated_rows) if include_leads else pd.DataFrame(),
    }
