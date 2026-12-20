"""Streamlit view of business-hours SLA, stage timing, and rep capacity."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from src.generate_events import OUTPUT, generate_events
from src.sla_engine import (
    DEFAULT_SLA_HOURS,
    GENERATED_REPS,
    compute_metrics,
    load_events,
    simulate_capacity,
)

st.set_page_config(page_title="Funnel SLA", layout="wide")


@st.cache_data
def events_frame() -> pd.DataFrame:
    path = Path(OUTPUT)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        generate_events().to_parquet(path, index=False)
    return load_events(path)


st.title("Funnel SLA")
st.write(
    "Synthetic CRM stage events. The SLA clock counts Monday–Friday, 9:00 AM to 5:00 PM. "
    "Weekend hours do not count. These rows are generated, not pulled from a live CRM."
)

frame = events_frame()

volume_pct = st.sidebar.slider("Inbound Lead Volume (%)", 50, 200, 100, 5)
active_reps = st.sidebar.slider("Active Sales Reps", 2, 25, GENERATED_REPS)
sla_target = st.sidebar.slider("SLA Target (Business Hours)", 1, 24, int(DEFAULT_SLA_HOURS))

@st.cache_data
def cached_simulation(volume_multiplier: float, reps: int, sla_hours: float) -> dict:
    return simulate_capacity(events_frame(), volume_multiplier, reps, sla_hours)


baseline = cached_simulation(1.0, GENERATED_REPS, float(DEFAULT_SLA_HOURS))
scenario = cached_simulation(volume_pct / 100.0, active_reps, float(sla_target))
metrics = compute_metrics(frame, float(sla_target))

breach_delta = (scenario["breach_rate"] - baseline["breach_rate"]) * 100
pipeline_delta = scenario["at_risk_pipeline"] - baseline["at_risk_pipeline"]
response_delta = scenario["median_response_hours"] - baseline["median_response_hours"]

col1, col2, col3 = st.columns(3)
col1.metric(
    "Breach Rate %",
    f"{scenario['breach_rate'] * 100:.1f}",
    f"{breach_delta:+.1f} pts vs baseline",
    delta_color="inverse",
)
col2.metric(
    "At-Risk Pipeline $",
    f"{scenario['at_risk_pipeline']:,.0f}",
    f"{pipeline_delta:+,.0f} vs baseline",
    delta_color="inverse",
)
col3.metric(
    "Median Response Time",
    f"{scenario['median_response_hours']:.2f} h",
    f"{response_delta:+.2f} h vs baseline",
    delta_color="inverse",
)

st.caption(
    f"What-if uses {scenario['lead_count']:,} leads, {active_reps} reps, "
    f"and a {sla_target}-hour target. Baseline is 100% volume, {GENERATED_REPS} reps, "
    f"and {int(DEFAULT_SLA_HOURS)} business hours. "
    f"Projected backlog is {scenario['backlog_hours']:,.1f} business hours."
)

st.subheader("Stage bottlenecks")
st.caption("Median business hours in each stage, from the generated events. The sliders do not rewrite those stage times.")
stage_time = metrics["stage_time"].copy()
stage_order = ["New", "Discovery", "Demo", "Proposal", "Closed Won", "Closed Lost"]
stage_time["stage"] = pd.Categorical(stage_time["stage"], stage_order, ordered=True)
stage_time = stage_time.sort_values("stage")
st.bar_chart(stage_time, x="stage", y="median_business_hours")

st.subheader("Breached leads")
breached = scenario["leads"].copy()
breached = breached[breached["breached"]].copy()
segments = ["All", *sorted(scenario["leads"]["segment"].dropna().unique())]
assignment = st.selectbox("Assignment", ["All", "Assigned", "Unassigned"])
filter_segment = st.selectbox("Segment", segments, key="segment_filter")
if filter_segment != "All":
    breached = breached[breached["segment"] == filter_segment]
if assignment == "Assigned":
    breached = breached[breached["assigned"]]
elif assignment == "Unassigned":
    breached = breached[~breached["assigned"]]

show = breached[
    [
        "lead_id",
        "segment",
        "amount",
        "created_ts",
        "first_response_ts",
        "business_response_hours",
        "assigned",
    ]
].sort_values(["business_response_hours", "lead_id"], ascending=[False, True])
st.dataframe(show, use_container_width=True, hide_index=True)
st.caption(
    f"{len(show):,} leads miss the what-if SLA under the current sliders."
)
