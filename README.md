# Funnel SLA

This repo has two separate studies.

The older study is a PostgreSQL replay of 12,000 synthetic leads. `run.py` writes the CSV exports and `outputs/gtm_intelligence.xlsx`. Those files, and `tests/test_pipeline.py`, are unchanged.

The newer path builds 50,000 CRM stage events, scores a business-hours SLA in DuckDB, and publishes an Evidence report. The rows are generated. They are not a Salesforce extract, and the dollar figures are not actual revenue.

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

`python -m src.export_report` writes the CSV sources, `reports/sources/model/scenario_leads.parquet`, and `reports/sources/model/model.duckdb`. The DuckDB file is written in the storage format Evidence can read. It is generated locally and is not committed.

The report dropdowns change inbound volume from 50% to 200% in steps of 10, active reps from 2 to 25, and the SLA target from 1 to 24 business hours. Those choices read a precomputed scenario table. The lead table uses the same assignment pass as the scenario totals. The file baseline above the dropdowns ignores those controls.

## What the generator writes

`data/funnel_events.parquet` has 50,000 rows and 16,258 leads. Seed `20261220`. This audit kept that file.

Each row is one stage event: lead id, created time, event time, from stage, to stage, rep, segment, amount, and whether a rep was assigned.

The file includes:

- 75 leads created on Friday at 16:55. Only five business minutes remain that day.
- 1,075 skips from `New` to `Demo`.
- 922 moves from `Proposal` back to `Discovery`.
- 7,402 leads that never get a rep. Each rep can take 8 new leads a day, and a lead is tried on its creation day and the next business day only.

Stages are `New`, `Discovery`, `Demo`, `Proposal`, `Closed Won`, and `Closed Lost`. Segments are SMB, Midmarket, and Enterprise. Amounts are synthetic. Across the 16,258 leads they run from $2,310.74 to $62,695.10. One amount belongs to one lead. Summing the event file counts that amount once per stage event and produces about $737 million. The report does not use that event sum.

## SLA clock

Business hours are Monday to Friday, 09:00 to 17:00. Nights and weekends do not count.

Friday 16:30 to Monday 09:30 is 1.0 business hour. The raw gap is 65 hours.

A response is the first assigned event. Business hours from creation to that event are compared with the SLA target. An unassigned lead uses the wait through the next business day, or through the last event in the file if that comes first. A lead breaches when that wait is longer than the target.

## Two different baselines

On the generated file, with a 4-hour target:

- breach rate: 99.45%
- median response: 9.90 business hours
- open pipeline exposure: $157,976,558.23

Open exposure counts a lead only when it is still open and either breached the target or never got a rep. Closed leads are left out even if the first response was late.

The staffing scenario at 100% volume, 12 reps, and 4 business hours is a separate assignment pass:

- breach rate: 93.54%
- median response: 5.83 business hours
- pipeline exposure: $224,388,404.83
- breached or unassigned leads: 15,208 of 16,258
- synthetic pipeline on those leads: $239,072,142.19

That $224 million figure is lead-level pipeline exposure. It is not expected revenue loss. It is large because almost every lead misses the modeled clock, and the sum is close to the full synthetic pipeline. It is not an event-level double count.

## Why 25 reps clears a 4-hour clock

Twelve reps provide 96 new-lead slots a day. The file has 92 business days. The median day has 180 new leads, and 91 days have more than 96 arrivals.

Twenty-five reps provide 200 slots a day. Twenty days still exceed 200 arrivals, but a lead that misses the creation day can be taken the next morning. At 25 reps and a 4-hour target, the modeled breach rate, median response, and pipeline exposure are all zero. The longest assigned wait in that replay is under 1 business hour. The same replay first reaches a 0% breach rate at 23 reps.

That zero is a hypothetical model result. It depends on 8 slots per rep, a next-morning pickup, and a 4-hour target. It is not a hiring recommendation and not a Salesforce result.

Volume below 100% keeps the earliest leads in arrival order. Volume above 100% repeats leads with new ids. Nearby volume steps can therefore show a small breach-rate dip even while lead count and exposure rise.

## Measured query time

Timed on this checkout with DuckDB 2.0.1, after one warmup, median of five runs:

| Query | Median |
| --- | ---: |
| `count(*)` on `data/funnel_events.parquet` | 0.6 ms |
| Lead SLA view, including business hours, median response, and breach rate | 33.8 ms |
| `compute_metrics()` for the report tables | 168.1 ms |
| Capacity what-if at 100% volume, 12 reps, 4-hour target | 334.5 ms |

`python -m src.export_report` writes 9,216 scenario rows and one lead row per volume and rep count.

## Tests

```bash
ruff check .
sqlfluff lint sql/ --dialect duckdb
pytest
```

`tests/test_sla.py` checks the weekend clock, checks that adding reps does not raise the simulated breach rate, and checks that null or malformed timestamps raise `ValueError`.

`tests/test_analytics.py` checks baseline reproducibility, one published row per filter, unique lead amounts, business-hour agreement with the DuckDB clock, zero-volume and zero-capacity errors, an empty event file, volume and capacity direction on the published grid, pipeline-exposure reconciliation, and agreement between scenario headlines and lead rows.

`tests/test_pipeline.py` still reads the committed PostgreSQL exports. It does not call `psql`.

GitHub Actions runs the generator, the Evidence export, Ruff, SQLFluff, pytest, and `evidence build` on every push and pull request. SQLFluff lints the DuckDB files. The older PostgreSQL files `sql/schema.sql` and `sql/analysis.sql` are listed in `.sqlfluffignore`.

## GitHub Pages

`.github/workflows/pages.yml` can publish the static Evidence build. It runs only when started by hand, and only after GitHub Pages is enabled for the repository. The workflow sets `deployment.basePath` to the repository name so asset paths match a project site. This checkout has not been published, and there is no live Pages URL from this work.

## Limits

The rows are generated. They are not a CRM extract.

The clock uses one timezone and does not model holidays, lunch, or partial rep calendars.

A skip does not count as reaching the skipped stage. A backward move does not erase an earlier stage.

The what-if reassigns leads in arrival order. It does not replay the stage path, and it does not model deal size when choosing who gets the next free slot.

Pipeline exposure is the synthetic amount on late or unassigned leads. It is not a win-rate-adjusted revenue forecast.

The volume dropdown moves in steps of 10 because each volume and rep pair is simulated ahead of time.
