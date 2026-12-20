"""Write the tables the Evidence report reads."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

from src.generate_events import OUTPUT as EVENTS_PATH
from src.generate_events import generate_events
from src.sla_engine import DEFAULT_SLA_HOURS, compute_metrics, load_events, simulate_capacity

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = ROOT / "reports" / "sources" / "funnel"
MODEL_DIR = ROOT / "reports" / "sources" / "model"
VOLUME_PCTS = list(range(50, 201, 10))
REP_COUNTS = list(range(2, 26))
SLA_HOURS = list(range(1, 25))


def _events() -> pd.DataFrame:
    if not EVENTS_PATH.exists():
        EVENTS_PATH.parent.mkdir(parents=True, exist_ok=True)
        generate_events().to_parquet(EVENTS_PATH, index=False)
    return load_events(EVENTS_PATH)


def _write_evidence_database(parquet_path: Path, model_path: Path) -> None:
    """Evidence reads DuckDB 1.4 files. Python DuckDB 2 writes a newer format by default."""
    if model_path.exists():
        model_path.unlink()
    con = duckdb.connect()
    try:
        con.execute(f"ATTACH '{model_path}' AS model (STORAGE_VERSION 'v1.4.2')")
        con.execute(
            f"""
            CREATE TABLE model.scenario_leads AS
            SELECT * FROM read_parquet('{parquet_path}')
            """
        )
        con.execute("DETACH model")
    finally:
        con.close()


def scenario_table(frame: pd.DataFrame, model_path: Path) -> pd.DataFrame:
    """One assignment pass per volume and rep count. SLA is applied afterward."""
    rows = []
    model_path.parent.mkdir(parents=True, exist_ok=True)
    parquet_path = model_path.with_name("scenario_leads.parquet")
    if model_path.exists():
        model_path.unlink()
    store = duckdb.connect()
    store.execute(
        """
        CREATE TABLE scenario_leads (
            volume_pct SMALLINT,
            active_reps SMALLINT,
            lead_id BIGINT,
            segment VARCHAR,
            amount DOUBLE,
            business_response_hours DOUBLE,
            assigned BOOLEAN
        )
        """
    )
    try:
        for volume_pct in VOLUME_PCTS:
            for reps in REP_COUNTS:
                assigned = simulate_capacity(
                    frame,
                    volume_pct / 100.0,
                    reps,
                    DEFAULT_SLA_HOURS,
                    include_leads=True,
                )
                leads = assigned["leads"][
                    ["lead_id", "segment", "amount", "business_response_hours", "assigned"]
                ].copy()
                leads.insert(0, "active_reps", reps)
                leads.insert(0, "volume_pct", volume_pct)
                store.register("chunk", leads)
                store.execute(
                    """
                    INSERT INTO scenario_leads
                    SELECT
                        volume_pct,
                        active_reps,
                        lead_id,
                        segment,
                        amount,
                        business_response_hours,
                        assigned
                    FROM chunk
                    """
                )
                store.unregister("chunk")
                responded = leads.loc[leads["assigned"], "business_response_hours"]
                median_response = float(responded.median()) if len(responded) else 0.0
                for sla in SLA_HOURS:
                    breached = (~leads["assigned"]) | (leads["business_response_hours"] > sla)
                    rows.append(
                        {
                            "volume_pct": volume_pct,
                            "active_reps": reps,
                            "sla_hours": sla,
                            "lead_count": int(assigned["lead_count"]),
                            "breach_rate": float(breached.mean()) if len(leads) else 0.0,
                            "breaches": int(breached.sum()),
                            "pipeline_exposure": float(leads.loc[breached, "amount"].sum()),
                            "median_response_hours": median_response,
                            "backlog_hours": float(assigned["backlog_hours"]),
                        }
                    )
        store.execute(
            f"COPY scenario_leads TO '{parquet_path}' (FORMAT PARQUET, COMPRESSION ZSTD)"
        )
    finally:
        store.close()
    _write_evidence_database(parquet_path, model_path)
    return pd.DataFrame(rows)


def main() -> None:
    frame = _events()
    metrics = compute_metrics(frame, DEFAULT_SLA_HOURS)
    SOURCE_DIR.mkdir(parents=True, exist_ok=True)

    leads = metrics["leads"].copy()
    leads["created_ts"] = pd.to_datetime(leads["created_ts"])
    leads["first_response_ts"] = pd.to_datetime(leads["first_response_ts"])
    leads.to_csv(SOURCE_DIR / "lead_sla.csv", index=False)
    metrics["stage_time"].to_csv(SOURCE_DIR / "stage_time.csv", index=False)
    metrics["conversion"].to_csv(SOURCE_DIR / "conversion.csv", index=False)
    metrics["by_segment"].to_csv(SOURCE_DIR / "segment_sla.csv", index=False)

    scenarios = scenario_table(frame, MODEL_DIR / "model.duckdb")
    scenarios.to_csv(SOURCE_DIR / "scenarios.csv", index=False)
    print(f"wrote Evidence sources to {SOURCE_DIR}")
    print(f"scenario rows: {len(scenarios)}")


if __name__ == "__main__":
    main()
