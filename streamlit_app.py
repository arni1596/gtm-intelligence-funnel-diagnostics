import pandas as pd
import streamlit as st

from business_hours import ROOT, interval
from queue_report import load_inputs, simulate

st.set_page_config(page_title="Sales queue simulator", layout="wide")


@st.cache_data
def compare(capacity):
    leads, capacities = load_inputs()
    return {name: simulate(leads, capacities, capacity, priority)
            for name, priority in [("FIFO", False), ("Intent", True)]}


def pct(value):
    return "—" if value is None else f"{value:.1%}"


st.title("Sales queue simulator")
st.caption("90-day replay · 12,000 synthetic leads · 30 sellers")
st.write("Compare first-come, first-served routing with high-intent priority when seller capacity is constrained.")
capacity = st.slider("Daily seller capacity (% of nominal)", 15, 125, 25, step=5)
st.caption("Daily slots are rounded down, with a minimum of one per seller. No cross-seller reassignment.")
results = compare(capacity)
fifo, intent = (results[name][0] for name in ("FIFO", "Intent"))

for column, name, result in zip(st.columns(2), ("FIFO", "Intent priority"), (fifo, intent)):
    with column:
        st.subheader(name)
        a, b = st.columns(2)
        a.metric("Open at day 90", f'{result["backlog"]:,}')
        b.metric("Assessed SLA missed", pct(result["breach_rate"]))
        st.caption(f'{result["pending"]:,} pending deadlines excluded from the breach rate.')

st.subheader("Open queues over time")
daily = pd.DataFrame({name: [r["Open"] for r in result[1]] for name, result in results.items()},
                     index=range(1, 91))
daily.index.name = "Day"
st.line_chart(daily)
st.caption("Open leads include overdue and not-yet-due leads.")

st.subheader("Who misses their deadline?")
bands = pd.concat([pd.DataFrame(result[2]).assign(Policy=name) for name, result in results.items()])
st.bar_chart(bands.pivot(index="Intent band", columns="Policy", values="Breach rate") * 100,
             y_label="Assessed SLA missed (%)")
st.dataframe(bands[["Policy", "Intent band", "Leads", "Breached", "Pending", "Breach rate"]],
             hide_index=True, column_config={"Breach rate": st.column_config.NumberColumn(format="percent")})
st.caption("Q1: intent below 0.25; Q4: intent at least 0.75. Lower-intent leads can wait longer under priority routing.")

st.subheader("Seller queues")
policy = st.radio("Policy", ["FIFO", "Intent"], horizontal=True)
queues = pd.DataFrame(results[policy][3])
st.dataframe(queues, hide_index=True,
             column_config={"Breach rate": st.column_config.NumberColumn(format="percent")})
st.download_button("Download seller queue CSV", queues.to_csv(index=False), "seller_queues.csv", "text/csv")

with st.expander("Assumptions and limits"):
    st.write("Enterprise leads are due on arrival day; all others are due the next calendar day. "
             "A lead is pending if it remains untouched and its due day is beyond day 90. "
             "This uses the original Python replay and the synthetic inputs in the repository. "
             "It does not connect to Salesforce, estimate actual staffing needs, or measure revenue impact.")
    st.markdown("[Source and PostgreSQL reference outputs](https://github.com/arni1596/sales-queue-simulator)")

st.subheader("Business-hours staffing sensitivity")
st.write("Compare ten workload and seller-availability draws per capacity setting. This model uses business-hour deadlines and variable handling times.")
sensitivity = pd.read_csv(ROOT / "outputs" / "business_hours_sensitivity.csv")
effort = st.select_slider("Available seller effort (% of nominal)", [50, 75, 100, 125], 75)
subset = sensitivity[sensitivity["effort"].eq(effort / 100)]
summary = []
for policy_name, group in subset.groupby("policy"):
    for metric, label in [("open", "Open leads"), ("breach_rate", "Assessed SLA miss share"),
                          ("median_wait_hours", "Seed median response hours")]:
        mean, low, high = interval(group[metric])
        summary.append({"Policy": policy_name, "Metric": label, "Mean": mean, "95% lower": low, "95% upper": high})
st.dataframe(pd.DataFrame(summary), hide_index=True)
paired = subset.pivot(index="seed", columns="policy", values="breach_rate")
mean, low, high = interval((paired["Intent"] - paired["FIFO"]) * 100)
st.write(f"Intent minus FIFO: {mean:+.1f} percentage points (95% simulation interval {low:+.1f} to {high:+.1f}).")
st.caption("Intervals describe variation in this simulated workload. Response hours include nights and weekends and cover touched leads.")
st.download_button("Download the displayed seed results", subset.to_csv(index=False), "staffing_sensitivity.csv", "text/csv")
