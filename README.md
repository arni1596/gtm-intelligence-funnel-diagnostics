# Sales queue simulator

[![Checks](https://github.com/arni1596/sales-queue-simulator/actions/workflows/check.yml/badge.svg)](https://github.com/arni1596/sales-queue-simulator/actions/workflows/check.yml)

**[Live Demo →](https://ishani-sales-queue.streamlit.app/)** Move the capacity slider and compare FIFO with intent priority. At 25% capacity both policies leave 1,195 leads open, and the assessed SLA miss rate falls from 45.7% to 20.0%.

This project takes a 90-day file of 12,000 synthetic leads, 600 accounts, and 30 sellers and replays first-touch queues under FIFO and intent priority at several capacity levels. It writes funnel, SLA, and seller-capacity tables plus an Excel workbook so a GTM team can see which queues stay open and which first-touch deadlines break.

![Hosted Streamlit replay at 25% capacity: both policies leave 1,195 leads open, while assessed SLA misses are 45.7% and 20.0%](assets/streamlit-replay.png)

![At 25% FIFO capacity, 1,195 synthetic leads remain open and five seller queues hold 57.1% of that backlog](assets/study.svg)

![Open backlog and assessed SLA breach rates for FIFO and intent priority across the published capacity settings](assets/detail.svg)

## Run It Locally

```bash
git clone https://github.com/arni1596/sales-queue-simulator.git
cd sales-queue-simulator && python3 -m pip install -r requirements.txt
python3 -m streamlit run streamlit_app.py
```

The Streamlit app replays the committed inputs. It reports queue size, SLA misses by intent band, and seller backlog. It does not predict conversion or staffing.

Rebuilding the PostgreSQL workbook needs `psql`, `initdb`, and `pg_ctl` in the same directory:

```bash
sudo apt-get update && sudo apt-get install -y postgresql
python3 run.py --psql "$(ls /usr/lib/postgresql/*/bin/psql | sort | tail -1)" --local
python3 -m unittest discover -s tests -v
```

`python3 scripts/render_figure.py` redraws the two SVG figures from the CSV exports. That step is optional.

## How It Works & Trade-offs

```mermaid
flowchart LR
  inputs[12,000 synthetic leads] --> replay[FIFO or intent replay]
  replay --> sql[PostgreSQL funnel and SLA]
  replay --> app[Streamlit capacity slider]
  sql --> workbook[Excel workbook]
```

- Queue replay is plain Python with seed 42. Each lead keeps the same qualification draws in every scenario, so capacity and ordering are the only things that change.
- Stage flags use hand-set probabilities, not a model fit to production CRM data. Win counts are simulated and cannot support a revenue or headcount decision.
- PostgreSQL loads the replay into temporary tables. Funnel rollups use grouping sets, conversion uses window functions, and wait uses percentiles on touched leads only.
- The first-touch SLA is the same calendar day for Enterprise and the next calendar day otherwise. Untouched leads whose deadline is still in the future stay pending and drop out of the breach rate.
- A daily monitor flags a full trailing seven-day window with at least 30 due leads and a 15% miss rate. That threshold is an illustration.
- At 25% capacity, intent priority raises the lowest-intent band's breach rate from 46.42% to 53.53%. Five sellers hold 57.1% of the FIFO backlog.
- The seller, scenario, and 90-day cross join is small here: 30 sellers and 10 scenarios. It grows with every extra seller and scenario, and the Excel writer rebuilds the whole workbook in memory.
- `--local` starts a throwaway loopback cluster with trust auth. It is not a shared production database, and it does not model multi-user load.

## Verification

The interactive tests compare queue totals and SLA counts against all ten committed SQL reference scenarios. The Streamlit smoke test changes capacity and policy. Original SQL generation used Python 3.12.3 and PostgreSQL 16.16.

```text
$ python3 -m unittest discover -s tests -v
----------------------------------------------------------------------
Ran 8 tests in 1.534s

OK

$ python3 run.py --psql /usr/lib/postgresql/16/bin/psql --local
11 PostgreSQL assertions passed. Reports saved to outputs/
```

GitHub Actions runs the 8 unit tests on every push. The PostgreSQL rebuild stays a local command because it installs a database server.
