"""Lightweight booking-curve recorder and empirical pickup forecaster.

Captures compact `(target_date, days_out)` snapshots of Sierra Nevada skipass
remaining capacity and dynamic prices, paired with same-day ground truth
(min remaining passes, peak Plaza Andalucía parking occupancy, resort state).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from statistics import median
from typing import Any

from .models import ResortSnapshot, SkipassDay

HISTORY_VERSION = 1
MAX_RETENTION_DAYS = 400  # ~2 full ski seasons
MIN_SAMPLES_FOR_PREDICTION = 10


def empty_history() -> dict[str, Any]:
    """Return a fresh empty booking-curve store structure."""
    return {"version": HISTORY_VERSION, "days": {}}


def record_snapshot(
    store: dict[str, Any],
    *,
    observed_at: datetime,
    observed_date: date,
    skipass_days: list[SkipassDay],
    resort: ResortSnapshot | None = None,
) -> bool:
    """Merge a fresh 30-day skipass observation into `store` in place.

    Returns True if the store changed meaningfully (worth persisting to disk).
    """
    days_map: dict[str, Any] = store.setdefault("days", {})
    store["version"] = HISTORY_VERSION
    iso_ts = observed_at.isoformat(timespec="seconds")
    changed = False

    # Extract today's resort ground truth (parking fill + skiable state)
    parking_used: int | None = None
    parking_total: int | None = None
    resort_status: str | None = None
    lifts_open: int | None = None
    skiable_km: float | None = None
    snow_max_cm: int | None = None

    if resort is not None:
        act = resort.active
        resort_status = act.status
        lifts_open = act.lifts_open
        skiable_km = act.skiable_km_open
        snow_max_cm = act.snow_max_cm
        plaza = act.parkings.get("parkingsubterraneo")
        if plaza and plaza.total_spaces is not None and plaza.free_spaces is not None:
            parking_total = plaza.total_spaces
            parking_used = max(0, plaza.total_spaces - plaza.free_spaces)

    for entry in skipass_days:
        days_out = (entry.day - observed_date).days
        if days_out < 0 or days_out > 60:
            continue

        iso_day = entry.day.isoformat()
        rec = days_map.get(iso_day)
        if not isinstance(rec, dict):
            rec = {
                "weekday": entry.day.weekday(),
                "is_weekend": entry.day.weekday() >= 5,
                "observations": {},
                "final": None,
            }
            days_map[iso_day] = rec
            changed = True

        obs_map: dict[str, Any] = rec.setdefault("observations", {})
        lead_key = str(days_out)
        prev_obs = obs_map.get(lead_key)

        new_obs = {
            "ts": iso_ts,
            "remaining": entry.remaining,
            "remaining_pct": entry.remaining_pct,
            "occupancy_pct": entry.occupancy_pct,
            "price_eur": entry.price_eur,
            "estimated_sold": entry.estimated_sold,
        }

        if prev_obs is None:
            obs_map[lead_key] = new_obs
            changed = True
        else:
            # Update bucket if price moved, remaining dropped meaningfully, or >=6h elapsed
            price_changed = prev_obs.get("price_eur") != entry.price_eur
            rem_dropped = (
                prev_obs.get("remaining") is not None
                and entry.remaining is not None
                and entry.remaining < prev_obs["remaining"]
            )
            stale = _hours_since(prev_obs.get("ts"), observed_at) >= 6.0
            if price_changed or (days_out == 0 and rem_dropped) or stale:
                obs_map[lead_key] = new_obs
                changed = True

        # Track same-day ground truth (min remaining + peak parking used)
        if days_out == 0:
            fin = rec.get("final")
            if not isinstance(fin, dict):
                fin = {
                    "ts": iso_ts,
                    "min_remaining": entry.remaining,
                    "max_occupancy_pct": entry.occupancy_pct,
                    "max_estimated_sold": entry.estimated_sold,
                    "final_price_eur": entry.price_eur,
                    "peak_parking_used": parking_used,
                    "peak_parking_total": parking_total,
                    "resort_status": resort_status,
                    "max_lifts_open": lifts_open,
                    "max_skiable_km": skiable_km,
                    "snow_max_cm": snow_max_cm,
                }
                rec["final"] = fin
                changed = True
            else:
                fin_changed = False
                if entry.remaining is not None and (
                    fin.get("min_remaining") is None or entry.remaining < fin["min_remaining"]
                ):
                    fin["min_remaining"] = entry.remaining
                    fin_changed = True
                if entry.occupancy_pct is not None and (
                    fin.get("max_occupancy_pct") is None
                    or entry.occupancy_pct > fin["max_occupancy_pct"]
                ):
                    fin["max_occupancy_pct"] = entry.occupancy_pct
                    fin_changed = True
                if entry.estimated_sold is not None and (
                    fin.get("max_estimated_sold") is None
                    or entry.estimated_sold > fin["max_estimated_sold"]
                ):
                    fin["max_estimated_sold"] = entry.estimated_sold
                    fin_changed = True
                if entry.price_eur is not None and fin.get("final_price_eur") != entry.price_eur:
                    fin["final_price_eur"] = entry.price_eur
                    fin_changed = True
                if parking_used is not None and (
                    fin.get("peak_parking_used") is None
                    or parking_used > fin["peak_parking_used"]
                ):
                    fin["peak_parking_used"] = parking_used
                    fin["peak_parking_total"] = parking_total
                    fin_changed = True
                if lifts_open is not None and (
                    fin.get("max_lifts_open") is None or lifts_open > fin["max_lifts_open"]
                ):
                    fin["max_lifts_open"] = lifts_open
                    fin_changed = True
                if skiable_km is not None and (
                    fin.get("max_skiable_km") is None or skiable_km > fin["max_skiable_km"]
                ):
                    fin["max_skiable_km"] = skiable_km
                    fin_changed = True
                if resort_status and fin.get("resort_status") != resort_status:
                    fin["resort_status"] = resort_status
                    fin_changed = True
                if snow_max_cm is not None and fin.get("snow_max_cm") != snow_max_cm:
                    fin["snow_max_cm"] = snow_max_cm
                    fin_changed = True
                if fin_changed:
                    fin["ts"] = iso_ts
                    changed = True

    # Prune entries older than MAX_RETENTION_DAYS
    cutoff = (observed_date - timedelta(days=MAX_RETENTION_DAYS)).isoformat()
    stale_keys = [k for k in days_map if k < cutoff]
    for k in stale_keys:
        del days_map[k]
        changed = True

    return changed


def _hours_since(prev_ts: str | None, now: datetime) -> float:
    if not prev_ts:
        return 999.0
    try:
        prev = datetime.fromisoformat(prev_ts)
    except ValueError:
        return 999.0
    return abs((now - prev).total_seconds()) / 3600.0


def history_stats(store: dict[str, Any], *, today: date) -> tuple[int, int]:
    """Return (total_tracked_dates, completed_past_dates_with_ground_truth)."""
    days_map = store.get("days") or {}
    if not isinstance(days_map, dict):
        return (0, 0)
    today_iso = today.isoformat()
    completed = sum(
        1
        for iso_day, rec in days_map.items()
        if iso_day < today_iso
        and isinstance(rec, dict)
        and isinstance(rec.get("final"), dict)
        and rec["final"].get("max_occupancy_pct") is not None
    )
    return (len(days_map), completed)


def predict_final_occupancy(
    store: dict[str, Any],
    *,
    target_day: SkipassDay,
    today: date,
) -> int | None:
    """Predict final day-of occupancy % using empirical pickup curves.

    Returns None until at least MIN_SAMPLES_FOR_PREDICTION completed days of the
    same day-type (weekday vs. weekend) have observations at this lead time.
    """
    days_out = (target_day.day - today).days
    if days_out <= 0 or target_day.occupancy_pct is None:
        return None

    days_map = store.get("days")
    if not isinstance(days_map, dict):
        return None

    is_weekend = target_day.day.weekday() >= 5
    today_iso = today.isoformat()
    lead_key = str(days_out)

    ratios: list[float] = []
    additives: list[float] = []

    for iso_day, rec in days_map.items():
        if iso_day >= today_iso or not isinstance(rec, dict):
            continue
        if bool(rec.get("is_weekend")) != is_weekend:
            continue
        fin = rec.get("final")
        obs = (rec.get("observations") or {}).get(lead_key)
        if not isinstance(fin, dict) or not isinstance(obs, dict):
            continue
        final_occ = fin.get("max_occupancy_pct")
        obs_occ = obs.get("occupancy_pct")
        if final_occ is None or obs_occ is None:
            continue
        additives.append(float(final_occ - obs_occ))
        if obs_occ > 0 and final_occ >= obs_occ:
            ratios.append(float(final_occ) / float(obs_occ))

    if len(additives) < MIN_SAMPLES_FOR_PREDICTION:
        return None

    cur = float(target_day.occupancy_pct)
    add_pred = cur + median(additives)
    if cur > 0 and len(ratios) >= MIN_SAMPLES_FOR_PREDICTION:
        mult_pred = cur * median(ratios)
        # Blend multiplicative and additive pickup (more additive further out)
        mult_weight = max(0.25, min(0.85, 1.0 - days_out / 14.0))
        blended = mult_weight * mult_pred + (1.0 - mult_weight) * add_pred
    else:
        blended = add_pred

    return max(target_day.occupancy_pct, min(100, round(blended)))
