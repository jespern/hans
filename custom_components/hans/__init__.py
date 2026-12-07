"""HANS — Home Assistant Nevada Sierra integration."""

from __future__ import annotations

import asyncio
import logging

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ConfigEntryNotReady

from .const import DOMAIN, SERVICE_REFRESH_ROUTE
from .coordinator import (
    ForecastCoordinator,
    HansConfigEntry,
    HansRuntimeData,
    ResortCoordinator,
    RouteCoordinator,
    SkipassCoordinator,
    TrafficCoordinator,
)
from .frontend import async_register_frontend

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.WEATHER,
    Platform.CAMERA,
    Platform.BUTTON,
]


async def async_setup_entry(hass: HomeAssistant, entry: HansConfigEntry) -> bool:
    """Set up HANS from a config entry."""
    await async_register_frontend(hass)

    resort = ResortCoordinator(hass, entry)
    skipass = SkipassCoordinator(hass, entry, resort_coordinator=resort)
    route = RouteCoordinator(hass, entry)
    traffic = TrafficCoordinator(hass, entry, route)
    forecast = ForecastCoordinator(hass, entry)

    # Load any cached route polyline before the first DGT refresh so DGT can
    # project incidents immediately without waiting for Google Routes.
    if route.is_enabled:
        await route.async_load_cached()
        if route.data is None and route.update_interval is not None:
            await route.async_refresh()

    # Fault-isolated parallel startup: refresh all 4 free coordinators independently.
    # Only fail setup (ConfigEntryNotReady) if EVERY upstream is unreachable.
    await asyncio.gather(
        resort.async_refresh(),
        skipass.async_refresh(),
        traffic.async_refresh(),
        forecast.async_refresh(),
    )

    core_coordinators = (resort, skipass, traffic, forecast)
    if not any(c.last_update_success for c in core_coordinators):
        raise ConfigEntryNotReady("All HANS upstream feeds failed on initial refresh")

    for coord in core_coordinators:
        if not coord.last_update_success:
            _LOGGER.warning(
                "HANS coordinator %s failed initial refresh (isolated; will retry): %s",
                coord.name,
                coord.last_exception,
            )

    entry.runtime_data = HansRuntimeData(
        resort=resort,
        skipass=skipass,
        traffic=traffic,
        route=route,
        forecast=forecast,
    )

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    if not hass.services.has_service(DOMAIN, SERVICE_REFRESH_ROUTE):
        async def _handle_refresh_route(call: ServiceCall) -> None:
            for cfg_entry in hass.config_entries.async_entries(DOMAIN):
                runtime: HansRuntimeData | None = getattr(cfg_entry, "runtime_data", None)
                if runtime is None:
                    continue
                if runtime.route.is_enabled:
                    await runtime.route.async_request_refresh()
                    await runtime.traffic.async_request_refresh()

        hass.services.async_register(DOMAIN, SERVICE_REFRESH_ROUTE, _handle_refresh_route)

    return True


async def _async_update_listener(hass: HomeAssistant, entry: HansConfigEntry) -> None:
    """Reload HANS when options are updated."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: HansConfigEntry) -> bool:
    """Unload a HANS config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok and not hass.config_entries.async_entries(DOMAIN):
        hass.services.async_remove(DOMAIN, SERVICE_REFRESH_ROUTE)
    return unload_ok
