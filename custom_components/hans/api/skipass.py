"""Async client and pure parser for Sierra Nevada skipass busyness & dynamic pricing."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import aiohttp

from ..const import (
    SHOP_BASE_URL,
    SHOP_DAYS_TO_SHOW,
    SHOP_DEFAULT_ADULT_ID,
    SHOP_DEFAULT_PRODUCT_ID,
    SHOP_DEFAULT_PRODUCT_NAME,
    SHOP_SKIPASS_SEO_PATH,
    USER_AGENT,
)
from .models import PriceChange, SkipassDay, SkipassSnapshot

MADRID_TZ = ZoneInfo("Europe/Madrid")


class SkipassApiError(Exception):
    """Raised when the CentroComercio skipass pricing API fails."""


def estimate_capacity_and_sold(
    remaining: int | None, remaining_pct: int | None
) -> tuple[int | None, int | None]:
    """Conservatively estimate total daily capacity and sold passes.

    CentroComercio reports exact `Remaining` and integer-floored
    `RemainingPercentage = floor(100 * remaining / capacity)`.
    When percentage is 0 or 100 (or either value is missing), capacity cannot
    be inferred accurately, so we return (None, None) rather than guessing.
    """
    if remaining is None or remaining_pct is None:
        return (None, None)
    if remaining < 0 or remaining_pct <= 0 or remaining_pct >= 100:
        return (None, None)
    # Midpoint of [remaining_pct, remaining_pct + 1) is the unbiased estimator for floor()
    midpoint_ratio = (remaining_pct + 0.5) / 100.0
    est_cap = round(remaining / midpoint_ratio)
    if est_cap < remaining:
        est_cap = remaining
    est_sold = max(0, est_cap - remaining)
    return (est_cap, est_sold)


def parse_skipass_table(
    raw: dict[str, Any] | str,
    *,
    today: date | None = None,
) -> SkipassSnapshot:
    """Parse `/api/becarttable/fetchTasksTableData` JSON into a SkipassSnapshot."""
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except ValueError as err:
            raise SkipassApiError(f"Invalid double-encoded JSON: {err}") from err
    else:
        data = raw

    if not isinstance(data, dict):
        raise SkipassApiError("Skipass response is not a JSON object")

    ref_today = today or datetime.now(MADRID_TZ).date()
    tables = data.get("SplittedTasksTables")
    if not isinstance(tables, list) or not tables:
        raise SkipassApiError("Skipass response missing 'SplittedTasksTables'")

    spot_models = tables[0].get("SpotModels") if isinstance(tables[0], dict) else None
    if not isinstance(spot_models, dict):
        raise SkipassApiError("Skipass response missing 'SpotModels'")

    # 1-day pass lives under key "1" (fallback to first available duration bucket)
    day_spots: dict[str, Any] = spot_models.get("1") or (
        next(iter(spot_models.values())) if spot_models else {}
    )
    if not isinstance(day_spots, dict):
        raise SkipassApiError("Skipass SpotModels duration bucket is invalid")

    days: list[SkipassDay] = []
    for iso_day in sorted(day_spots.keys()):
        spot = day_spots.get(iso_day)
        if not isinstance(spot, dict):
            continue
        try:
            d = date.fromisoformat(iso_day[:10])
        except ValueError:
            continue

        price_raw = spot.get("Price")
        price_eur = round(float(price_raw), 2) if price_raw is not None else None

        rem_raw = spot.get("Remaining")
        remaining = int(rem_raw) if rem_raw is not None else None

        rem_pct_raw = spot.get("RemainingPercentage")
        remaining_pct = int(rem_pct_raw) if rem_pct_raw is not None else None
        occupancy_pct = (
            max(0, min(100, 100 - remaining_pct)) if remaining_pct is not None else None
        )

        avail_raw = spot.get("Available")
        avail_code = int(avail_raw) if isinstance(avail_raw, int) else None
        # In Signum's CartTasksTableSpotAvailable enum: 1 = Yes/Available, 2 = LastSeats
        is_available = avail_code in (1, 2) and (remaining is None or remaining > 0)

        est_cap, est_sold = estimate_capacity_and_sold(remaining, remaining_pct)
        days.append(
            SkipassDay(
                day=d,
                price_eur=price_eur,
                remaining=remaining,
                remaining_pct=remaining_pct,
                occupancy_pct=occupancy_pct,
                available_code=avail_code,
                is_available=is_available,
                estimated_capacity=est_cap,
                estimated_sold=est_sold,
            )
        )

    low_map = data.get("LowestPricesLimits") or {}
    high_map = data.get("HighestPricesLimits") or {}
    lowest_raw = low_map.get("1") if isinstance(low_map, dict) else None
    highest_raw = high_map.get("1") if isinstance(high_map, dict) else None

    by_date = {entry.day: entry for entry in days}
    tomorrow_date = ref_today + timedelta(days=1)

    next_sat = next(
        (entry for entry in days if entry.day >= ref_today and entry.day.weekday() == 5),
        None,
    )
    next_sun = next(
        (entry for entry in days if entry.day >= ref_today and entry.day.weekday() == 6),
        None,
    )

    return SkipassSnapshot(
        days=days,
        lowest_price_eur=round(float(lowest_raw), 2) if lowest_raw is not None else None,
        highest_price_eur=round(float(highest_raw), 2) if highest_raw is not None else None,
        has_last_seats=bool(data.get("HasAnySpotWithLastSeats", False)),
        today=by_date.get(ref_today),
        tomorrow=by_date.get(tomorrow_date),
        next_saturday=next_sat,
        next_sunday=next_sun,
        fetched_at=datetime.now(UTC),
    )


def detect_price_changes(
    previous_prices: dict[str, float], current_days: list[SkipassDay]
) -> list[PriceChange]:
    """Compare previous `{iso_date: price_eur}` map against fresh SkipassDays."""
    changes: list[PriceChange] = []
    for entry in current_days:
        if entry.price_eur is None:
            continue
        iso = entry.day.isoformat()
        old = previous_prices.get(iso)
        if old is None:
            continue
        delta = round(entry.price_eur - old, 2)
        if abs(delta) >= 0.01:
            changes.append(
                PriceChange(
                    day=entry.day,
                    old_price_eur=round(old, 2),
                    new_price_eur=entry.price_eur,
                    delta_eur=delta,
                    remaining=entry.remaining,
                    occupancy_pct=entry.occupancy_pct,
                )
            )
    return changes


class SkipassClient:
    """Async client for CentroComercio with self-healing product discovery."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        *,
        base_url: str = SHOP_BASE_URL,
        days_to_show: int = SHOP_DAYS_TO_SHOW,
    ) -> None:
        self._session = session
        self._base_url = base_url.rstrip("/")
        self._days_to_show = days_to_show
        self._product_lite: dict[str, Any] | None = None
        self._filters_template: dict[str, Any] | None = None

    async def _post_json(self, path: str, body: dict[str, Any]) -> Any:
        headers = {
            "User-Agent": USER_AGENT,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        try:
            async with self._session.post(
                f"{self._base_url}{path}",
                json=body,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status != 200:
                    raise SkipassApiError(
                        f"CentroComercio {path} returned HTTP {resp.status}"
                    )
                return await resp.json(content_type=None)
        except SkipassApiError:
            raise
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise SkipassApiError(f"CentroComercio {path} failed: {err}") from err

    async def _discover_metadata(self) -> None:
        """Resolve skipass product lite & Adult beneficiary filter definition."""
        url_info = await self._post_json(
            "/api/bhps/getRegisteredCompleteUrl",
            {"path": SHOP_SKIPASS_SEO_PATH},
        )
        product = (
            url_info.get("relatedLite")
            if isinstance(url_info, dict) and isinstance(url_info.get("relatedLite"), dict)
            else {
                "EntityType": "Product",
                "id": SHOP_DEFAULT_PRODUCT_ID,
                "model": SHOP_DEFAULT_PRODUCT_NAME,
            }
        )

        prod_model = await self._post_json(
            "/api/becat/fetchCatalogProductModel",
            {"relatedLite": product},
        )
        ppcf = (
            (prod_model.get("productPriceCalculatorDefinition") or {}).get(
                "productPriceCalculatorFilters"
            )
            if isinstance(prod_model, dict)
            else None
        )
        if not isinstance(ppcf, dict):
            raise SkipassApiError("Product model missing productPriceCalculatorFilters")

        raw_bts = ppcf.get("beneficiaryTypes") or []
        bts: list[dict[str, Any]] = []
        adult_selected = False
        for idx, b in enumerate(raw_bts):
            el = b.get("element") if isinstance(b, dict) else None
            if not isinstance(el, dict):
                continue
            bt = el.get("beneficiaryType") or {}
            bt_id = str(bt.get("id", ""))
            bt_model = str(bt.get("model", "")).lower()
            is_adult = (
                bt_id == SHOP_DEFAULT_ADULT_ID
                or ("adult" in bt_model and not adult_selected)
                or (idx == 0 and not any("adult" in str((x.get("element") or {}).get("beneficiaryType", {}).get("model", "")).lower() for x in raw_bts if isinstance(x, dict)))
            )
            if is_adult and not adult_selected:
                adult_selected = True
                qty = 1
                checked = True
            else:
                qty = 0
                checked = False
            bts.append(
                {
                    "rowId": None,
                    "element": {
                        "Type": "BeneficiaryTypeFilterModel",
                        "beneficiaryType": bt,
                        "alwaysVisible": bool(el.get("alwaysVisible", False)),
                        "checked": checked,
                        "quantity": qty,
                        "default": bool(el.get("default", False)),
                    },
                }
            )

        if not bts:
            raise SkipassApiError("No beneficiaryTypes found in skipass product model")

        self._product_lite = product
        self._filters_template = {
            "Type": "CatalogFiltersDefinitionModel",
            "showDates": True,
            "availableDates": ppcf.get("availableDates"),
            "showNumDays": ppcf.get("showNumDays"),
            "numDays": 1,
            "minDays": ppcf.get("minDays"),
            "maxDays": ppcf.get("maxDays"),
            "showNumPeople": False,
            "numPeople": None,
            "minPeople": ppcf.get("minPeople"),
            "maxPeople": ppcf.get("maxPeople"),
            "beneficiaryTypes": bts,
            "allowMultipleBeneficiaries": True,
            "characteristicValues": ppcf.get("characteristicValues") or [],
            "numDaysFilterIsMandatory": ppcf.get("numDaysFilterIsMandatory"),
        }

    async def fetch(self, *, today: date | None = None) -> SkipassSnapshot:
        """Fetch 30-day Adult 1-day skipass prices and availability."""
        ref_today = today or datetime.now(MADRID_TZ).date()

        for attempt in range(2):
            if self._product_lite is None or self._filters_template is None:
                await self._discover_metadata()

            assert self._product_lite is not None
            assert self._filters_template is not None
            filters = dict(self._filters_template)
            filters["startDate"] = ref_today.isoformat()

            body = {
                "Type": "CartTasksTableDefinitionModel",
                "product": self._product_lite,
                "daysToShow": self._days_to_show,
                "filtersDefinition": filters,
            }
            try:
                raw = await self._post_json("/api/becarttable/fetchTasksTableData", body)
                return parse_skipass_table(raw, today=ref_today)
            except SkipassApiError:
                # Invalidate cached GUIDs and re-discover once before failing
                self._product_lite = None
                self._filters_template = None
                if attempt == 1:
                    raise

        raise SkipassApiError("Skipass fetch exhausted retries")
