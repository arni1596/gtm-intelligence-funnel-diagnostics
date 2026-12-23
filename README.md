# Sales queue simulator

[Live calendar-day replay](https://ishani-sales-queue.streamlit.app/)

This project takes a 90-day file of 12,000 synthetic leads, 600 accounts, and 30 sellers and replays first-touch queues under FIFO and intent priority at several capacity levels. It writes funnel, SLA, and seller-capacity tables plus an Excel workbook so a GTM team can see which queues stay open and which first-touch deadlines break.

![At 25% FIFO capacity, 1,195 synthetic leads remain open and five seller queues hold 57.1% of that backlog](assets/study.svg)

![Open backlog and assessed SLA breach rates for FIFO and intent priority across the published capacity settings](assets/detail.svg)

## Interactive replay

Run the Streamlit app locally to compare FIFO and intent priority at capacity levels from 15% to 125%. It replays the committed inputs rather than interpolating the SQL exports. The app reports queue size, SLA misses by intent band, and seller backlog; it does not predict real conversion or staffing needs.

```bash
python -m pip install -r requirements.txt
python -m streamlit run streamlit_app.py
```

## Rebuild the PostgreSQL reports

Python 3 writes the workbook. The replay starts a temporary PostgreSQL cluster, so `psql`, `initdb`, and `pg_ctl` must sit in the same directory. On Debian or Ubuntu:

```bash
git clone https://github.com/arni1596/sales-queue-simulator.git
cd sales-queue-simulator && sudo apt-get update && sudo apt-get install -y postgresql
python3 -m pip install -r requirements.txt
python3 run.py --psql "$(ls /usr/lib/postgresql/*/bin/psql | sort | tail -1)" --local && python3 -m unittest discover -s tests -v
```

`python3 scripts/render_figure.py` redraws the two figures from the CSV exports. That step is optional and is not part of the checks above.

## How It Works & Trade-offs

- Queue replay is plain Python with seed 42. Each lead keeps the same qualification draws in every scenario, so capacity and ordering are the only things that change.
- Stage flags use hand-set probabilities, not a model fit to production CRM data. Win counts are simulated and cannot support a revenue or headcount decision.
- PostgreSQL loads the replay into temporary tables. Funnel rollups use grouping sets, conversion uses window functions, and wait uses percentiles on touched leads only.
- The first-touch SLA is the same calendar day for Enterprise and the next calendar day otherwise. Untouched leads whose deadline is still in the future stay pending and drop out of the breach rate.
- A daily monitor flags a full trailing seven-day window with at least 30 due leads and a 15% miss rate. That threshold is an illustration.
- At 25% capacity, FIFO and intent priority leave the same 1,195-lead backlog. Intent priority cuts the assessed breach rate from 45.73% to 19.98% and raises the lowest-intent band's breach rate from 46.42% to 53.53%. Five sellers hold 57.1% of the FIFO backlog.
- The seller, scenario, and 90-day cross join is small here: 30 sellers and 10 scenarios. It grows with every extra seller and scenario, and the Excel writer rebuilds the whole workbook in memory.
- `--local` starts a throwaway loopback cluster with trust auth. It is not a shared production database, and it does not model multi-user load.

## Verification

The original SQL report was generated with Python 3.12.3 and PostgreSQL 16.16. The interactive replay tests compare queue totals and SLA counts against all ten committed SQL reference scenarios. The Streamlit smoke test changes capacity and policy.

```bash
python -m unittest discover -s tests -v
```

## Staffing sensitivity with business-hour deadlines

The original PostgreSQL tables answer a calendar-day question. The staffing explorer uses a separate representative 90-day calendar with day zero as Monday. It retains each synthetic lead's assigned seller, arrival day and intent. Two arrival peaks, 8% unavailable seller-days and triangular handling time are explicit scenario inputs. Sellers work weekdays from 09:00 to 17:00; below baseline, reduce available minutes, and above baseline, reduce handling time as an equivalent effort assumption. A response counts at completion. Enterprise gets four business hours and other segments get eight. Unanswered leads with future deadlines remain pending.

Run `python business_hours.py` to regenerate [80 paired seed and policy results](outputs/business_hours_sensitivity.csv). The Streamlit explorer compares the mean and a 95% t interval across ten seeds. The intervals describe Monte Carlo variation conditional on the same lead roster and assumptions. The median uses touched leads and includes elapsed nights and weekends. The replay does not shift leads across sellers or preempt long tasks.

At 50% nominal effort, the mean assessed miss rate was 38.1% for FIFO and 25.0% for intent priority. At baseline effort, 6.7% and 7.3%, respectively. The policy effect depends on the capacity setting; the explorer shows paired percentage-point differences by seed.

A queue can meet the overall service target while low-priority work waits. Compare overdue and open work, investigate where coverage disappears, and test a deadline safeguard before using intent to prioritize. Before estimating paid staffing, obtain timestamped arrivals, actual handling durations, working schedules, reassignment rules and contractual SLA definitions. No commercial impact is estimated.

[Interview walkthrough](docs/interview.md)
