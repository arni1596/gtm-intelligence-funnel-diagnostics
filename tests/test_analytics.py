"""Checks that scenario totals, lead amounts, and the SLA clock agree."""

from datetime import datetime

import duckdb
import pandas as pd
import pytest

from src.sla_engine import (
    DEFAULT_PARQUET,
    business_hours,
    compute_metrics,
    load_events,
    simulate_capacity,
)

ROOT = DEFAULT_PARQUET.parents[1]
SCENARIOS = ROOT / "reports" / "sources" / "funnel" / "scenarios.csv"
LEADS = ROOT / "reports" / "sources" / "model" / "scenario_leads.parquet"


def _scenario_leads():
    con = duckdb.connect()
    con.execute(f"CREATE VIEW scenario_leads AS SELECT * FROM read_parquet('{LEADS}')")
    return con


def _tiny_day() -> pd.DataFrame:
    created = datetime(2026, 1, 5, 9, 0)
    rows = []
    event_id = 1
    for lead_id in range(1, 21):
        rows.append(
            {
                "event_id": event_id,
                "lead_id": lead_id,
                "created_ts": created,
                "event_ts": created,
                "from_stage": None,
                "to_stage": "New",
                "rep_id": pd.NA,
                "segment": "SMB",
                "amount": 1000.0 * lead_id,
                "assigned": False,
            }
        )
        event_id += 1
    return pd.DataFrame(rows)


def test_weekend_clock_matches_duckdb_macro():
    start = datetime(2026, 1, 2, 16, 30)
    end = datetime(2026, 1, 5, 9, 30)
    con = duckdb.connect()
    con.execute((ROOT / "sql" / "business_hours.sql").read_text(encoding="utf-8"))
    sql_hours = con.execute(
        "SELECT business_hours(?, ?)",
        [start, end],
    ).fetchone()[0]
    assert business_hours(start, end) == 1.0
    assert sql_hours == pytest.approx(1.0)


def test_committed_batch_is_one_amount_per_lead():
    frame = load_events()
    assert len(frame) == 50_000
    assert frame["lead_id"].nunique() == 16_258
    amounts = frame.groupby("lead_id")["amount"].nunique()
    assert int(amounts.max()) == 1
    lead_total = float(frame.groupby("lead_id")["amount"].first().sum())
    event_total = float(frame["amount"].sum())
    assert event_total > lead_total
    assert lead_total == pytest.approx(239_072_142.19, abs=0.02)


def test_generated_file_exposure_is_not_an_event_sum():
    metrics = compute_metrics(load_events(), 4.0)
    leads = metrics["leads"]
    assert leads["lead_id"].is_unique
    open_exposure = float(leads.loc[leads["is_open"] & leads["breached"], "amount"].sum())
    assert open_exposure == pytest.approx(157_976_558.23, abs=0.02)
    assert metrics["at_risk_pipeline"] == pytest.approx(open_exposure)


def test_baseline_scenario_matches_its_lead_rows():
    scenarios = pd.read_csv(SCENARIOS)
    row = scenarios[
        (scenarios["volume_pct"] == 100)
        & (scenarios["active_reps"] == 12)
        & (scenarios["sla_hours"] == 4)
    ]
    assert len(row) == 1
    published = row.iloc[0]
    assert published["breach_rate"] == pytest.approx(0.9354164103825808)
    assert published["pipeline_exposure"] == pytest.approx(224_388_404.83, abs=0.02)
    assert published["median_response_hours"] == pytest.approx(5.833333333333333)
    assert published["lead_count"] == 16_258

    con = _scenario_leads()
    detail = con.execute(
        """
        SELECT
            count(*) AS leads,
            count(DISTINCT lead_id) AS unique_leads,
            sum(amount) AS pipeline,
            avg(CASE WHEN NOT assigned OR business_response_hours > 4 THEN 1.0 ELSE 0.0 END) AS breach_rate,
            sum(CASE WHEN NOT assigned OR business_response_hours > 4 THEN amount ELSE 0 END) AS exposure
        FROM scenario_leads
        WHERE volume_pct = 100 AND active_reps = 12
        """
    ).fetchdf().iloc[0]
    assert int(detail["leads"]) == int(detail["unique_leads"]) == int(published["lead_count"])
    assert detail["breach_rate"] == pytest.approx(published["breach_rate"])
    assert detail["exposure"] == pytest.approx(published["pipeline_exposure"])
    assert detail["pipeline"] > detail["exposure"]


def test_scenario_grid_has_one_row_per_filter():
    scenarios = pd.read_csv(SCENARIOS)
    keys = ["volume_pct", "active_reps", "sla_hours"]
    assert scenarios.duplicated(keys).sum() == 0
    assert set(scenarios["volume_pct"]) == set(range(50, 201, 10))
    assert set(scenarios["active_reps"]) == set(range(2, 26))
    assert set(scenarios["sla_hours"]) == set(range(1, 25))


def test_baseline_metrics_are_reproducible():
    frame = load_events()
    first = compute_metrics(frame, 4.0)
    second = compute_metrics(load_events(), 4.0)
    assert first["breach_rate"] == second["breach_rate"]
    assert first["median_response_hours"] == second["median_response_hours"]
    assert first["at_risk_pipeline"] == second["at_risk_pipeline"]
    assert first["lead_count"] == second["lead_count"] == 16_258
    again = simulate_capacity(frame, 1.0, 12, 4.0)
    repeat = simulate_capacity(load_events(), 1.0, 12, 4.0)
    assert again["breach_rate"] == repeat["breach_rate"]
    assert again["at_risk_pipeline"] == repeat["at_risk_pipeline"]


def test_scenario_filters_select_one_published_row():
    scenarios = pd.read_csv(SCENARIOS)
    for volume_pct, reps, sla in ((100, 12, 4), (50, 2, 1), (200, 25, 24), (80, 23, 4)):
        matched = scenarios[
            (scenarios["volume_pct"] == volume_pct)
            & (scenarios["active_reps"] == reps)
            & (scenarios["sla_hours"] == sla)
        ]
        assert len(matched) == 1


def test_scenario_lead_rows_are_unique():
    con = _scenario_leads()
    duplicates = con.execute(
        """
        SELECT count(*) FROM (
            SELECT volume_pct, active_reps, lead_id
            FROM scenario_leads
            GROUP BY 1, 2, 3
            HAVING count(*) > 1
        )
        """
    ).fetchone()[0]
    assert duplicates == 0
    baseline = con.execute(
        """
        SELECT count(*) AS rows, count(DISTINCT lead_id) AS leads, sum(amount) AS pipeline
        FROM scenario_leads
        WHERE volume_pct = 100 AND active_reps = 12
        """
    ).fetchdf().iloc[0]
    assert int(baseline["rows"]) == int(baseline["leads"]) == 16_258
    assert baseline["pipeline"] == pytest.approx(239_072_142.19, abs=0.02)


def test_more_volume_does_not_lower_the_breach_rate():
    frame = _tiny_day()
    low = simulate_capacity(frame, 0.5, 1, 4.0)["breach_rate"]
    high = simulate_capacity(frame, 1.0, 1, 4.0)["breach_rate"]
    assert high >= low


def test_published_volume_increases_leads_and_exposure():
    scenarios = pd.read_csv(SCENARIOS)
    rows = scenarios[(scenarios["active_reps"] == 12) & (scenarios["sla_hours"] == 4)].sort_values(
        "volume_pct"
    )
    assert rows["lead_count"].is_monotonic_increasing
    assert rows["pipeline_exposure"].is_monotonic_increasing
    assert rows.iloc[-1]["breach_rate"] >= rows.iloc[0]["breach_rate"]


def test_more_reps_do_not_raise_the_breach_rate():
    frame = _tiny_day()
    rates = [simulate_capacity(frame, 1.0, reps, 4.0)["breach_rate"] for reps in (1, 2, 4)]
    assert rates == sorted(rates, reverse=True)


def test_published_capacity_does_not_raise_breach_rate_or_exposure():
    scenarios = pd.read_csv(SCENARIOS)
    rows = scenarios[(scenarios["volume_pct"] == 100) & (scenarios["sla_hours"] == 4)].sort_values(
        "active_reps"
    )
    assert rows["breach_rate"].is_monotonic_decreasing
    assert rows["pipeline_exposure"].is_monotonic_decreasing
    top = rows[rows["active_reps"] == 25].iloc[0]
    assert top["breach_rate"] == 0
    assert top["pipeline_exposure"] == 0


def test_revenue_exposure_reconciles_to_breached_lead_amounts():
    scenarios = pd.read_csv(SCENARIOS)
    published = scenarios[
        (scenarios["volume_pct"] == 100)
        & (scenarios["active_reps"] == 12)
        & (scenarios["sla_hours"] == 4)
    ].iloc[0]
    con = _scenario_leads()
    totals = con.execute(
        """
        SELECT
            sum(amount) AS pipeline,
            sum(CASE WHEN NOT assigned OR business_response_hours > 4 THEN amount ELSE 0 END) AS exposure,
            count(*) FILTER (WHERE NOT assigned OR business_response_hours > 4) AS breaches
        FROM scenario_leads
        WHERE volume_pct = 100 AND active_reps = 12
        """
    ).fetchdf().iloc[0]
    assert totals["exposure"] == pytest.approx(published["pipeline_exposure"])
    assert int(totals["breaches"]) == int(published["breaches"])
    assert totals["exposure"] < totals["pipeline"]
    assert published["pipeline_exposure"] == pytest.approx(224_388_404.83, abs=0.02)


def test_headline_rows_match_detail_for_several_filters():
    scenarios = pd.read_csv(SCENARIOS)
    con = _scenario_leads()
    for volume_pct, reps, sla in ((100, 12, 4), (100, 25, 4), (150, 12, 8), (50, 20, 2)):
        published = scenarios[
            (scenarios["volume_pct"] == volume_pct)
            & (scenarios["active_reps"] == reps)
            & (scenarios["sla_hours"] == sla)
        ].iloc[0]
        detail = con.execute(
            f"""
            SELECT
                count(*) AS leads,
                avg(CASE WHEN NOT assigned OR business_response_hours > {sla} THEN 1.0 ELSE 0.0 END) AS breach_rate,
                sum(CASE WHEN NOT assigned OR business_response_hours > {sla} THEN amount ELSE 0 END) AS exposure
            FROM scenario_leads
            WHERE volume_pct = {volume_pct} AND active_reps = {reps}
            """
        ).fetchdf().iloc[0]
        assert int(detail["leads"]) == int(published["lead_count"])
        assert detail["breach_rate"] == pytest.approx(published["breach_rate"])
        assert detail["exposure"] == pytest.approx(published["pipeline_exposure"])


def test_zero_volume_and_zero_capacity_are_rejected():
    frame = _tiny_day()
    with pytest.raises(ValueError, match="lead_volume_multiplier"):
        simulate_capacity(frame, 0, 2, 4.0)
    with pytest.raises(ValueError, match="active_reps"):
        simulate_capacity(frame, 1.0, 0, 4.0)
    with pytest.raises(ValueError, match="sla_target_hours"):
        simulate_capacity(frame, 1.0, 2, 0)


def test_empty_event_file_has_no_scenario_leads():
    empty = _tiny_day().iloc[0:0]
    result = simulate_capacity(empty, 1.0, 2, 4.0, include_leads=True)
    assert result["lead_count"] == 0
    assert result["breach_rate"] == 0.0
    assert result["at_risk_pipeline"] == 0.0
    assert result["leads"].empty


def test_headline_totals_match_the_lead_detail():
    frame = _tiny_day()
    result = simulate_capacity(frame, 1.0, 1, 4.0, include_leads=True)
    detail = result["leads"]
    assert detail["lead_id"].is_unique
    assert len(detail) == result["lead_count"]
    assert detail["breached"].mean() == pytest.approx(result["breach_rate"])
    assert detail.loc[detail["breached"], "amount"].sum() == pytest.approx(result["at_risk_pipeline"])
