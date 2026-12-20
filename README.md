# Funnel SLA

## What it does

Models first-touch delays and staffing scenarios on 50,000 generated CRM stage events. Outputs a DuckDB/Evidence report with SLA, assignment time and staffing sensitivity.

## Quickstart

```sh
python -m pip install -r requirements.txt
python src/generate_events.py && python -m src.export_report && (cd reports && npm ci && npm run sources && npm run build)
python -m pytest && ruff check . && sqlfluff lint sql/ --dialect duckdb
```

## Architecture & trade-offs

Python generates Parquet events; DuckDB aggregates lead history; Python reassigns chronologically ordered arrivals across a daily quota of eight leads per rep. Scenario CSVs must be regenerated after model changes. Historical first recorded assigned stage is not modeled assignment time; historical open pipeline is not modeled breached lead value. The simulation uses weekday 9–5 business hours, not holidays or individual service times. All records are synthetic. The separate [PostgreSQL replay](outputs/scenario_summary.csv) remains intact; its published workbook is [here](outputs/gtm_intelligence.xlsx).

## Live demo / proof

Build creates `reports/build`; use `cd reports && npm run dev` for interactive exploration. [Scenario engine](src/sla_engine.py) · [Regression tests](tests/test_sla.py).
