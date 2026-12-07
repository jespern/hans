"""Unit tests for the booking-curve recorder and empirical pickup forecaster."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from custom_components.hans.api.booking_history import (
    MIN_SAMPLES_FOR_PREDICTION,
    empty_history,
    history_stats,
    predict_final_occupancy,
    record_snapshot,
)
from custom_components.hans.api.models import SkipassDay
from custom_components.hans.api.resort import parse_resort_payload
from custom_components.hans.api.skipass import parse_skipass_table

FIXTURES = Path(__file__).parent / "fixtures"


def _mk_day(day: date, occ: int, price: float = 55.0, cap: int = 8000) -> SkipassDay:
    rem_pct = 100 - occ
    rem = round(cap * rem_pct / 100)
    return SkipassDay(
        day=day,
        price_eur=price,
        remaining=rem,
        remaining_pct=rem_pct,
        occupancy_pct=occ,
        available_code=1,
        is_available=True,
        estimated_capacity=cap,
        estimated_sold=cap - rem,
    )


def test_record_snapshot_tracks_lead_times_and_same_day_extremes() -> None:
    store = empty_history()
    resort = parse_resort_payload(json.loads((FIXTURES / "parte_previsiones.json").read_text()))
    skipass = parse_skipass_table(
        json.loads((FIXTURES / "skipass_table.json").read_text()),
        today=date(2026, 12, 7),
    )

    t1 = datetime(2026, 12, 7, 7, 15, tzinfo=UTC)
    assert record_snapshot(
        store,
        observed_at=t1,
        observed_date=date(2026, 12, 7),
        skipass_days=skipass.days,
        resort=resort,
    )
    tracked, completed = history_stats(store, today=date(2026, 12, 7))
    assert tracked == 30
    assert completed == 0  # today isn't completed yet

    rec_today = store["days"]["2026-12-07"]
    assert "0" in rec_today["observations"]
    assert rec_today["final"]["min_remaining"] == 7289
    assert rec_today["final"]["peak_parking_used"] == 2480
    assert rec_today["final"]["peak_parking_total"] == 2500

    # Later poll on same day with fewer remaining passes updates min_remaining
    t2 = datetime(2026, 12, 7, 11, 30, tzinfo=UTC)
    later_today = _mk_day(date(2026, 12, 7), occ=15, price=43.0)
    assert record_snapshot(
        store,
        observed_at=t2,
        observed_date=date(2026, 12, 7),
        skipass_days=[later_today],
        resort=resort,
    )
    assert store["days"]["2026-12-07"]["final"]["min_remaining"] == 6800
    assert store["days"]["2026-12-07"]["final"]["max_occupancy_pct"] == 15

    # Next day, Dec 7 is counted as a completed past day
    _, completed_next = history_stats(store, today=date(2026, 12, 8))
    assert completed_next == 1


def test_prunes_entries_older_than_retention() -> None:
    store = empty_history()
    store["days"]["2024-01-01"] = {"weekday": 0, "is_weekend": False, "observations": {}, "final": None}
    today = date(2026, 12, 7)
    record_snapshot(
        store,
        observed_at=datetime(2026, 12, 7, 8, 0, tzinfo=UTC),
        observed_date=today,
        skipass_days=[_mk_day(today, occ=10)],
    )
    assert "2024-01-01" not in store["days"]
    assert "2026-12-07" in store["days"]


def test_predict_final_occupancy_requires_min_samples_then_projects_accurately() -> None:
    store = empty_history()
    today = date(2027, 2, 10)  # Wednesday
    target_sat = date(2027, 2, 13)  # Saturday (3 days out)

    # With fewer than MIN_SAMPLES_FOR_PREDICTION completed weekends -> returns None
    assert predict_final_occupancy(store, target_day=_mk_day(target_sat, occ=25), today=today) is None

    # Populate 12 past Saturdays where D-3 occupancy was ~30% and final D-0 occupancy was ~75% (2.5x, +45pp)
    d = date(2026, 11, 7)  # Saturday
    for i in range(MIN_SAMPLES_FOR_PREDICTION + 2):
        sat = d + timedelta(days=7 * i)
        occ_d3 = 28 + (i % 5)  # 28..32%
        occ_final = 72 + (i % 7)  # 72..78%
        store["days"][sat.isoformat()] = {
            "weekday": 5,
            "is_weekend": True,
            "observations": {"3": {"occupancy_pct": occ_d3}},
            "final": {"max_occupancy_pct": occ_final},
        }

    pred = predict_final_occupancy(store, target_day=_mk_day(target_sat, occ=30), today=today)
    assert pred is not None
    assert 70 <= pred <= 80

    # Weekday target still has 0 weekday samples -> must still return None (never mix weekend into weekday)
    target_thu = date(2027, 2, 11)
    assert predict_final_occupancy(store, target_day=_mk_day(target_thu, occ=12), today=today) is None
