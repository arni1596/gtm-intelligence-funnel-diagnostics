# Funnel SLA

This repo has two separate studies.

The older study is a PostgreSQL replay of 12,000 synthetic leads. `run.py` writes the CSV exports and `outputs/gtm_intelligence.xlsx`. Those files, and `tests/test_pipeline.py`, are unchanged.

The newer path builds 50,000 CRM stage events, scores a business-hours SLA in DuckDB, and publishes an Evidence report.

## Run the report

```bash
python -m pip install -r requirements.txt
python src/generate_events.py
python -m src.export_report
cd reports
npm ci
npm run sources
npm run dev
```

`npm run dev` serves the report locally. `npm run build` writes the static site to `reports/build`.

The precomputed scenario table must be regenerated with the export command after model changes; committed CSVs from earlier revisions are not validation evidence.

The report dropdowns change inbound volume from 50% to 200% in steps of 10, active reps from 2 to 25, and the SLA target from 1 to 24 business hours. Those choices read a precomputed scenario table. The stage chart and the breached-lead table come from the generated event file.

## What the generator writes

`data/funnel_events.parquet` has 50,000 rows and 16,258 leads. Seed `20261220`.

Each row is one stage event: lead id, created time, event time, from stage, to stage, rep, segment, amount, and whether a rep was assigned.

The file includes:

- 75 leads created on Friday at 16:55. Only five business minutes remain that day.
- 1,075 skips from `New` to `Demo`.
- 922 moves from `Proposal` back to `Discovery`.
- 7,402 leads that never get a rep. Each rep can take 8 new leads a day, and a lead is tried on its creation day and the next business day only.

Stages are `New`, `Discovery`, `Demo`, `Proposal`, `Closed Won`, and `Closed Lost`. Segments are SMB, Midmarket, and Enterprise. Amounts are synthetic.

## SLA clock

Business hours are Monday to Friday, 09:00 to 17:00. Nights and weekends do not count.

Friday 16:30 to Monday 09:30 is 1.0 business hour. The raw gap is 65 hours.

Historical response means the first recorded assigned stage event, not the actual assignment instant. For unassigned leads the historical wait runs through the last event in the file. The breach measure includes unassigned leads and leads with a recorded wait strictly above the target. Historical at-risk pipeline includes open leads only.

Modeled assignment time is separate. Scenarios allocate leads in chronological order to daily capacity, with no service-time constraint within the day. Unassigned leads are included in scenario failures; median assignment time includes assigned leads only. Scenario breached lead value includes all breached synthetic leads and is not expected loss or open pipeline.

Volume scenarios sample evenly across the chronological arrival cohort to preserve its time horizon rather than truncating the observation window. Increasing volume repeats selected arrivals with new unique synthetic lead IDs and sorts the combined cohort before allocation. The model retains the observed seasonality approximately and does not predict real arrivals.

Run the export command to compute current values. Earlier published scenario values are superseded by this sampling correction.

## Earlier query-time measurements

Previously timed on the migration checkout with DuckDB 2.0.1, after one warmup, median of five runs:

| Query | Median |
| --- | ---: |
| `count(*)` on `data/funnel_events.parquet` | 0.6 ms |
| Lead SLA view, including business hours, median response, and breach rate | 33.8 ms |
| `compute_metrics()` for the report tables | 168.1 ms |
| Capacity what-if at 100% volume, 12 reps, 4-hour target | 334.5 ms |

`python -m src.export_report` writes the Evidence CSV files, including 9,216 what-if rows.

## Tests

```bash
ruff check .
sqlfluff lint sql/ --dialect duckdb
pytest
```

`tests/test_sla.py` checks the weekend clock, capacity monotonicity, invalid timestamps and parameters, deterministic volume scaling across the original time horizon, unique synthetic lead IDs, chronological processing, and scenario reconciliation to lead-level records.

`tests/test_pipeline.py` still reads the committed PostgreSQL exports. It does not call `psql`.

GitHub Actions runs the generator, the Evidence export, Ruff, SQLFluff, pytest, and `evidence build` on every push and pull request. SQLFluff lints the DuckDB files. The older PostgreSQL files `sql/schema.sql` and `sql/analysis.sql` are listed in `.sqlfluffignore`.

## Limits

The rows are generated. They are not a CRM extract.

The clock uses one timezone and does not model holidays, lunch, or partial rep calendars.

A skip does not count as reaching the skipped stage. A backward move does not erase an earlier stage.

The what-if reassigns leads in arrival order. It does not replay the stage path, and it does not model deal size when choosing who gets the next free slot.

The daily quota is a simplified capacity constraint: assignments can occur immediately while quota remains. There is no per-rep service-time model. A zero estimated breach rate should not be interpreted as a staffing guarantee.

The volume dropdown moves in steps of 10 because each volume and rep pair is simulated ahead of time. The breached-lead table does not change when volume or reps change.
