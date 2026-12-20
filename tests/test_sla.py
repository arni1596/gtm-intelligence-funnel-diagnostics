from datetime import datetime

import pandas as pd
import pytest

from src.generate_events import generate_events
from src.sla_engine import business_hours, scale_arrivals, simulate_capacity, validate_events


def _events() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "event_id": [1, 2, 3, 4],
            "lead_id": [1, 1, 2, 2],
            "created_ts": [
                datetime(2026, 1, 2, 16, 30),
                datetime(2026, 1, 2, 16, 30),
                datetime(2026, 1, 5, 10, 0),
                datetime(2026, 1, 5, 10, 0),
            ],
            "event_ts": [
                datetime(2026, 1, 2, 16, 30),
                datetime(2026, 1, 5, 9, 30),
                datetime(2026, 1, 5, 10, 0),
                datetime(2026, 1, 5, 11, 0),
            ],
            "from_stage": [None, "New", None, "New"],
            "to_stage": ["New", "Discovery", "New", "Discovery"],
            "rep_id": [pd.NA, 1, pd.NA, 2],
            "segment": ["SMB", "SMB", "Enterprise", "Enterprise"],
            "amount": [1000.0, 1000.0, 2000.0, 2000.0],
            "assigned": [False, True, False, True],
        }
    )


def test_weekend_pause_counts_one_business_hour():
    start = datetime(2026, 1, 2, 16, 30)  # Friday
    end = datetime(2026, 1, 5, 9, 30)  # Monday
    raw_hours = (end - start).total_seconds() / 3600
    assert raw_hours == 65
    assert business_hours(start, end) == 1.0


def test_capacity_simulator_does_not_worsen_when_reps_increase():
    frame = generate_events(n_events=4000, seed=7)
    rates = [
        simulate_capacity(frame, 1.0, reps, 4.0)["breach_rate"]
        for reps in (2, 6, 12, 25)
    ]
    assert rates == sorted(rates, reverse=True)


def test_null_timestamp_raises_validation_error():
    frame = _events()
    frame.loc[1, "event_ts"] = None
    with pytest.raises(ValueError, match="event_ts is null or malformed at row 1"):
        validate_events(frame)


def test_malformed_timestamp_raises_validation_error():
    frame = _events()
    frame["created_ts"] = frame["created_ts"].astype(object)
    frame.loc[2, "created_ts"] = "not-a-timestamp"
    with pytest.raises(ValueError, match="created_ts is null or malformed at row 2"):
        validate_events(frame)


@pytest.mark.parametrize("multiplier,expected", [(0.5, 4), (1.0, 8), (1.5, 12), (2.0, 16)])
def test_volume_preserves_horizon_order_and_unique_ids(multiplier, expected):
    arrivals = pd.DataFrame({
        "lead_id": range(1, 9),
        "created_ts": pd.date_range("2026-01-05 09:00", periods=8, freq="D"),
        "amount": [100.0] * 8,
    })
    result = scale_arrivals(arrivals, multiplier)
    assert len(result) == expected
    assert result["lead_id"].is_unique
    assert result["created_ts"].is_monotonic_increasing
    assert result["created_ts"].min() == arrivals["created_ts"].min()
    assert result["created_ts"].max() == arrivals["created_ts"].max()
    assert result.equals(scale_arrivals(arrivals, multiplier))


def test_scenario_totals_reconcile_to_lead_rows():
    frame = generate_events(n_events=4000, seed=7)
    result = simulate_capacity(frame, 1.5, 6, 4.0)
    leads = result["leads"]
    breached = (~leads["assigned"]) | (leads["business_response_hours"] > 4.0)
    assert leads["lead_id"].is_unique
    assert leads["created_ts"].is_monotonic_increasing
    assert result["breaches"] == breached.sum()
    assert result["breach_rate"] == pytest.approx(breached.mean())
    assert result["at_risk_pipeline"] == pytest.approx(leads.loc[breached, "amount"].sum())


@pytest.mark.parametrize("volume,reps,sla", [(0, 12, 4), (1, 0, 4), (1, 12, 0)])
def test_invalid_capacity_inputs_rejected(volume, reps, sla):
    with pytest.raises(ValueError):
        simulate_capacity(_events(), volume, reps, sla)
