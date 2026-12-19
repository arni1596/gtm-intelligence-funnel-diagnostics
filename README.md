# GTM Intelligence & Funnel Diagnostics

Where should a GTM team intervene when sellers fall behind on first touches?

![At 25% FIFO capacity, 1,195 synthetic leads remain open and five seller queues hold 57.1% of that backlog](assets/study.svg)

PostgreSQL analyzes a 90-day replay of 12,000 leads across 600 synthetic accounts and 30 sellers. The Excel workbook brings the funnel, capacity, and SLA results together.

At 25% capacity, two policies leave the same backlog. Intent priority lowers overall SLA breaches while the lowest-intent cohort fares worse.

![Open backlog and assessed SLA breach rates for FIFO and intent priority across the published capacity settings](assets/detail.svg)

## Reproduce

Use Python 3 and PostgreSQL's `psql`. The workbook writer uses Python's standard library. Point the runner at a PostgreSQL database where the account can create temporary objects. The reports use session-scoped tables and views.

```text
python run.py --psql "<path-to-psql>" --dsn "<postgres-connection-string>"
```

With `initdb` and `pg_ctl` installed alongside `psql`, the runner can start and stop a temporary loopback database:

```text
python run.py --psql "<path-to-psql>" --local
python -m unittest discover -s tests -v
python scripts/render_figure.py
```

`render_figure.py` redraws `assets/study.svg` and `assets/detail.svg` from `outputs/scenario_summary.csv` and `outputs/seller_capacity.csv`.

The staged run used PostgreSQL 18.1 and passed 11 SQL checks and five Python tests.

## Read the outputs

| File | Business question |
| --- | --- |
| [Excel workbook](outputs/gtm_intelligence.xlsx) | Where should an operations reviewer start? Open Overview for formula-linked metrics, then follow the scenario, funnel, capacity, SLA, and quality-check tabs. |
| [Funnel](outputs/funnel.csv) and [weekly funnel](outputs/funnel_weekly.csv) | Where do leads drop out, and how does conversion vary by segment and week? |
| [Seller capacity](outputs/seller_capacity.csv) | Which queues need attention and where is capacity available? |
| [Daily SLA](outputs/sla_daily.csv) and [SLA by segment](outputs/sla_segments.csv) | Which first-touch commitments are being missed? |
| [Scenario comparison](outputs/scenario_summary.csv) | How do capacity and lead ordering change the results on the same cohort? |
| [Validation](outputs/validation.csv) and [findings](outputs/findings.md) | Do the totals reconcile, and which actions follow from the replay? |

[The runner](run.py) replays the source queues before PostgreSQL loads the outcomes into [temporary tables](sql/schema.sql) with primary keys and stage constraints. [The analysis SQL](sql/analysis.sql) uses grouping sets for funnel rollups, window functions for prior-stage conversion and rolling SLA signals, and percentiles for touch delays.

## Findings

- **Investigate concentrated backlog first.** FIFO with full capacity touched all 12,000 leads. At 25% capacity it left 1,195 open and triggered 84 daily SLA alerts. Five sellers held 682 of those open leads (57.1%). Use the seller ranking to identify queues for a shared-capacity pilot and monitor the backlog each day. [Seller capacity](outputs/seller_capacity.csv) · [Daily SLA](outputs/sla_daily.csv)
- **Pair intent priority with a deadline rule.** At 25% capacity, intent ordering reduced the assessed breach rate from 45.73% to 19.98% without changing the 1,195-lead backlog. The lowest intent band’s breach rate rose from 46.42% to 53.53%. Pilot an overdue-first override and monitor SLA separately by intent band. [Scenario and cohort results](outputs/sla_segments.csv)
- **Separate capacity and ordering decisions.** Raising the test capacity from 25% to 50% under FIFO reduced open backlog from 1,195 to nine. This comparison can guide which capacity levels to test in a pilot. The synthetic replay does not identify headcount or cost. [Scenario comparison](outputs/scenario_summary.csv)

## Assumptions

- The replay compares FIFO with intent ordering at 15%, 25%, 50%, 100%, and 125% of seller capacity. The lead cohort and outcome draws are shared across all ten scenarios.
- The first-touch SLA is same-calendar-day for Enterprise and by the end of the next calendar day for other segments. An unworked lead is breached if its deadline passed by the end of the replay and pending otherwise. Breach rate divides breached leads by assessed leads, excluding pending deadlines.
- Funnel conversion is relative to the prior stage. Lead-to-win conversion uses all arrivals. Wait time summarizes touched leads and should be read alongside backlog.
- The monitor raises a signal when a full trailing seven-day window contains at least 30 due leads and at least 15% miss the deadline. That is an illustrative alert threshold.
- Sales outcomes come from illustrative probabilities rather than a model fitted to production data. The replay supports operational hypotheses. It cannot estimate a causal change in revenue or establish production staffing targets.

## Contribution and data disclosure

Ishani Talukder selected the business question, defined the deliverables, and approved this release. AI assistants helped implement and document the project, execute checks, and verify outputs. The synthetic data and scenarios do not represent Salesforce or any employer.

## Operational decision

Start with the five sellers holding 57.1% of the FIFO backlog with 25% of baseline capacity. Review the oldest overdue leads, actual capacity and assignment patterns with those sellers. Intent priority lowered the aggregate SLA breach rate (45.73% to 19.98%) while increasing the low-intent rate (46.42% to 53.53%). Set an aging guardrail before proposing an intent-based routing policy. All results are simulated.
