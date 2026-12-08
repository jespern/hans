"""Fault-isolated DataUpdateCoordinators for HANS."""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api.booking_history import (
    empty_history,
    history_stats,
    predict_final_occupancy,
    record_snapshot,
)
from .api.dgt import (
    DgtApiError,
    DgtClient,
    GoogleRoutesApiError,
    GoogleRoutesClient,
    assess_a395,
    assess_route,
)
from .api.forecast import ForecastApiError, ForecastClient
from .api.models import (
    ForecastSnapshot,
    ResortSnapshot,
    RoutePair,
    RoutePolyline,
    SkipassSnapshot,
    TrafficSnapshot,
)
from .api.resort import ResortApiError, ResortClient
from .api.skipass import MADRID_TZ, SkipassApiError, SkipassClient, detect_price_changes
from .const import (
    CONF_DEST_LAT,
    CONF_DEST_LON,
    CONF_DEST_NAME,
    CONF_FORECAST_SCAN_INTERVAL,
    CONF_GOOGLE_API_KEY,
    CONF_ORIGIN_LAT,
    CONF_ORIGIN_LON,
    CONF_ORIGIN_NAME,
    CONF_RESORT_SCAN_INTERVAL,
    CONF_ROUTE_DIRECTION,
    CONF_ROUTE_ENABLED,
    CONF_ROUTE_SCAN_INTERVAL,
    CONF_ROUTE_THRESHOLD_M,
    CONF_SKIPASS_SCAN_INTERVAL,
    CONF_TRAFFIC_SCAN_INTERVAL,
    DEFAULT_DEST_NAME,
    DEFAULT_FORECAST_SCAN_INTERVAL,
    DEFAULT_ORIGIN_NAME,
    DEFAULT_RESORT_SCAN_INTERVAL,
    DEFAULT_ROUTE_SCAN_INTERVAL,
    DEFAULT_ROUTE_THRESHOLD_M,
    DEFAULT_SKIPASS_SCAN_INTERVAL,
    DEFAULT_TRAFFIC_SCAN_INTERVAL,
    DOMAIN,
    EVENT_PRICE_CHANGED,
    PRADOLLANO_COORDS,
    ROUTE_DIRECTION_BOTH,
    ROUTE_DIRECTION_FROM,
    ROUTE_DIRECTION_TO,
)

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1


def _opt(entry: ConfigEntry, key: str, default: Any) -> Any:
    if key in entry.options:
        return entry.options[key]
    return entry.data.get(key, default)


class ResortCoordinator(DataUpdateCoordinator[ResortSnapshot]):
    """Polls Cetursa's snow report endpoint using ETag conditional GETs."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        interval = int(_opt(entry, CONF_RESORT_SCAN_INTERVAL, DEFAULT_RESORT_SCAN_INTERVAL))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_resort",
            update_interval=timedelta(seconds=max(60, interval)),
        )
        self._client = ResortClient(async_get_clientsession(hass))

    async def _async_update_data(self) -> ResortSnapshot:
        try:
            snap = await self._client.fetch()
        except ResortApiError as err:
            raise UpdateFailed(str(err)) from err

        if snap is None:
            if self.data is not None:
                return self.data
            raise UpdateFailed("Received 304 Not Modified with no cached snow report")
        return snap


class SkipassCoordinator(DataUpdateCoordinator[SkipassSnapshot]):
    """Polls CentroComercio 30-day skipass pricing & busyness, records booking curves, and emits price-change events."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        resort_coordinator: ResortCoordinator | None = None,
    ) -> None:
        interval = int(_opt(entry, CONF_SKIPASS_SCAN_INTERVAL, DEFAULT_SKIPASS_SCAN_INTERVAL))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_skipass",
            update_interval=timedelta(seconds=max(300, interval)),
        )
        self._client = SkipassClient(async_get_clientsession(hass))
        self._resort_coordinator = resort_coordinator
        self._store: Store[dict[str, float]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.skipass_prices"
        )
        self._history_store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.booking_curve"
        )
        self._last_prices: dict[str, float] | None = None
        self._booking_history: dict[str, Any] | None = None
        self._last_history_save: datetime | None = None

    async def _async_update_data(self) -> SkipassSnapshot:
        if self._last_prices is None:
            stored = await self._store.async_load()
            self._last_prices = (
                {str(k): float(v) for k, v in stored.items()}
                if isinstance(stored, dict)
                else {}
            )
        if self._booking_history is None:
            hist_stored = await self._history_store.async_load()
            self._booking_history = (
                hist_stored if isinstance(hist_stored, dict) else empty_history()
            )

        try:
            snap = await self._client.fetch()
        except SkipassApiError as err:
            raise UpdateFailed(str(err)) from err

        changes = detect_price_changes(self._last_prices, snap.days)
        for ch in changes:
            self.hass.bus.async_fire(EVENT_PRICE_CHANGED, ch.to_event_data())
            _LOGGER.info(
                "Sierra Nevada skipass price changed for %s: %.2f -> %.2f EUR (%+.2f)",
                ch.day.isoformat(),
                ch.old_price_eur,
                ch.new_price_eur,
                ch.delta_eur,
            )

        new_prices = {
            d.day.isoformat(): d.price_eur
            for d in snap.days
            if d.price_eur is not None
        }
        if new_prices != self._last_prices:
            self._last_prices = new_prices
            await self._store.async_save(new_prices)

        # Record booking-curve snapshot for future pickup forecasting
        now_local = datetime.now(MADRID_TZ)
        today_local = now_local.date()
        resort_data = (
            self._resort_coordinator.data if self._resort_coordinator is not None else None
        )
        hist_changed = record_snapshot(
            self._booking_history,
            observed_at=now_local,
            observed_date=today_local,
            skipass_days=snap.days,
            resort=resort_data,
        )
        now_utc = datetime.now(UTC)
        should_flush = hist_changed and (
            bool(changes)
            or self._last_history_save is None
            or (now_utc - self._last_history_save).total_seconds() >= 1800
        )
        if should_flush:
            await self._history_store.async_save(self._booking_history)
            self._last_history_save = now_utc

        tracked_days, completed_days = history_stats(
            self._booking_history, today=today_local
        )
        enriched_days = [
            replace(
                d,
                predicted_occupancy_pct=predict_final_occupancy(
                    self._booking_history, target_day=d, today=today_local
                ),
            )
            for d in snap.days
        ]
        by_date = {d.day: d for d in enriched_days}

        return replace(
            snap,
            days=enriched_days,
            today=by_date.get(snap.today.day) if snap.today else None,
            tomorrow=by_date.get(snap.tomorrow.day) if snap.tomorrow else None,
            next_saturday=by_date.get(snap.next_saturday.day) if snap.next_saturday else None,
            next_sunday=by_date.get(snap.next_sunday.day) if snap.next_sunday else None,
            recent_price_changes=changes,
            history_tracked_days=tracked_days,
            history_completed_days=completed_days,
        )


class RouteCoordinator(DataUpdateCoordinator[RoutePair | None]):
    """Manages optional Google Routes v2 bidirectional polylines + live traffic ETA."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        interval_s = int(_opt(entry, CONF_ROUTE_SCAN_INTERVAL, DEFAULT_ROUTE_SCAN_INTERVAL))
        update_interval = timedelta(seconds=interval_s) if interval_s > 0 else None
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_route",
            update_interval=update_interval,
        )
        self._entry = entry
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.routes"
        )
        self._loaded_from_store = False

    @property
    def is_enabled(self) -> bool:
        return bool(
            _opt(self._entry, CONF_ROUTE_ENABLED, False)
            and _opt(self._entry, CONF_GOOGLE_API_KEY, "")
            and _opt(self._entry, CONF_ORIGIN_LAT, None) is not None
            and _opt(self._entry, CONF_ORIGIN_LON, None) is not None
        )

    @property
    def direction(self) -> str:
        val = str(_opt(self._entry, CONF_ROUTE_DIRECTION, ROUTE_DIRECTION_BOTH))
        if val in (ROUTE_DIRECTION_TO, ROUTE_DIRECTION_FROM, ROUTE_DIRECTION_BOTH):
            return val
        return ROUTE_DIRECTION_BOTH

    @property
    def tracks_to(self) -> bool:
        return self.is_enabled and self.direction in (ROUTE_DIRECTION_TO, ROUTE_DIRECTION_BOTH)

    @property
    def tracks_from(self) -> bool:
        return self.is_enabled and self.direction in (ROUTE_DIRECTION_FROM, ROUTE_DIRECTION_BOTH)

    async def async_load_cached(self) -> RoutePair | None:
        """Load previously persisted route polylines without calling Google."""
        if self._loaded_from_store:
            return self.data
        self._loaded_from_store = True
        stored = await self._store.async_load()
        if isinstance(stored, dict):
            try:
                to_r = (
                    RoutePolyline.from_dict(stored["to_resort"])
                    if self.tracks_to and isinstance(stored.get("to_resort"), dict)
                    else None
                )
                from_r = (
                    RoutePolyline.from_dict(stored["from_resort"])
                    if self.tracks_from and isinstance(stored.get("from_resort"), dict)
                    else None
                )
                if to_r is not None or from_r is not None:
                    pair = RoutePair(to_resort=to_r, from_resort=from_r)
                    self.async_set_updated_data(pair)
                    return pair
            except (KeyError, TypeError, ValueError) as err:
                _LOGGER.warning("Ignoring corrupt cached HANS route data: %s", err)
        return None

    async def _async_update_data(self) -> RoutePair | None:
        if not self.is_enabled:
            return None

        api_key = str(_opt(self._entry, CONF_GOOGLE_API_KEY, ""))
        origin_name = str(_opt(self._entry, CONF_ORIGIN_NAME, DEFAULT_ORIGIN_NAME))
        origin = (
            float(_opt(self._entry, CONF_ORIGIN_LAT, 0.0)),
            float(_opt(self._entry, CONF_ORIGIN_LON, 0.0)),
        )
        dest_name = str(_opt(self._entry, CONF_DEST_NAME, DEFAULT_DEST_NAME))
        dest = (
            float(_opt(self._entry, CONF_DEST_LAT, PRADOLLANO_COORDS[0])),
            float(_opt(self._entry, CONF_DEST_LON, PRADOLLANO_COORDS[1])),
        )
        client = GoogleRoutesClient(async_get_clientsession(self.hass), api_key=api_key)
        try:
            to_resort = (
                await client.fetch_route(
                    origin=origin,
                    dest=dest,
                    origin_name=origin_name,
                    dest_name=dest_name,
                )
                if self.tracks_to
                else None
            )
            from_resort = (
                await client.fetch_route(
                    origin=dest,
                    dest=origin,
                    origin_name=dest_name,
                    dest_name=origin_name,
                )
                if self.tracks_from
                else None
            )
        except GoogleRoutesApiError as err:
            raise UpdateFailed(str(err)) from err

        pair = RoutePair(to_resort=to_resort, from_resort=from_resort)
        await self._store.async_save(
            {
                "to_resort": to_resort.to_dict() if to_resort else None,
                "from_resort": from_resort.to_dict() if from_resort else None,
            }
        )
        return pair


class TrafficCoordinator(DataUpdateCoordinator[TrafficSnapshot]):
    """Polls DGT DATEX II v3.6 for A-395 access and projects onto cached routes."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        route_coordinator: RouteCoordinator,
    ) -> None:
        interval = int(_opt(entry, CONF_TRAFFIC_SCAN_INTERVAL, DEFAULT_TRAFFIC_SCAN_INTERVAL))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_traffic",
            update_interval=timedelta(seconds=max(60, interval)),
        )
        self._entry = entry
        self._route_coordinator = route_coordinator
        self._client = DgtClient(async_get_clientsession(hass))

    async def _async_update_data(self) -> TrafficSnapshot:
        try:
            feed_time, all_hits = await self._client.fetch_all_incidents()
        except DgtApiError as err:
            raise UpdateFailed(str(err)) from err

        a395 = assess_a395(feed_time, all_hits)
        threshold = int(_opt(self._entry, CONF_ROUTE_THRESHOLD_M, DEFAULT_ROUTE_THRESHOLD_M))

        route_to = None
        route_from = None
        pair = self._route_coordinator.data
        if pair is not None:
            if pair.to_resort is not None:
                route_to = assess_route(
                    f"{pair.to_resort.origin_name} → {pair.to_resort.dest_name}",
                    pair.to_resort,
                    feed_time,
                    all_hits,
                    threshold_m=threshold,
                )
            if pair.from_resort is not None:
                route_from = assess_route(
                    f"{pair.from_resort.origin_name} → {pair.from_resort.dest_name}",
                    pair.from_resort,
                    feed_time,
                    all_hits,
                    threshold_m=threshold,
                )

        return TrafficSnapshot(
            feed_time=feed_time,
            a395=a395,
            route_to_resort=route_to,
            route_from_resort=route_from,
            fetched_at=datetime.now(UTC),
        )


class ForecastCoordinator(DataUpdateCoordinator[ForecastSnapshot]):
    """Polls Open-Meteo multi-altitude forecasts (Pradollano, Borreguiles, Veleta)."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        interval = int(
            _opt(entry, CONF_FORECAST_SCAN_INTERVAL, DEFAULT_FORECAST_SCAN_INTERVAL)
        )
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_forecast",
            update_interval=timedelta(seconds=max(300, interval)),
        )
        self._client = ForecastClient(async_get_clientsession(hass))

    async def _async_update_data(self) -> ForecastSnapshot:
        try:
            return await self._client.fetch()
        except ForecastApiError as err:
            raise UpdateFailed(str(err)) from err


@dataclass(slots=True)
class HansRuntimeData:
    """Container stored on ConfigEntry.runtime_data."""

    resort: ResortCoordinator
    skipass: SkipassCoordinator
    traffic: TrafficCoordinator
    route: RouteCoordinator
    forecast: ForecastCoordinator


type HansConfigEntry = ConfigEntry[HansRuntimeData]
