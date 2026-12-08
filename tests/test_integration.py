"""End-to-end Home Assistant integration tests for HANS."""

from __future__ import annotations

from dataclasses import replace
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hans.api.models import (
    DgtIncident,
    ForecastSnapshot,
    ResortSnapshot,
    RoutePolyline,
    SkipassSnapshot,
)
from custom_components.hans.api.skipass import SkipassApiError
from custom_components.hans.const import (
    CONF_GOOGLE_API_KEY,
    CONF_ORIGIN_LAT,
    CONF_ORIGIN_LON,
    CONF_ORIGIN_NAME,
    CONF_ROUTE_DIRECTION,
    CONF_ROUTE_ENABLED,
    CONF_ROUTE_SCAN_INTERVAL,
    DOMAIN,
    EVENT_PRICE_CHANGED,
    ROUTE_DIRECTION_FROM,
    SERVICE_REFRESH_ROUTE,
)


@pytest.mark.asyncio
async def test_full_setup_entities_devices_and_unload(
    hass: HomeAssistant,
    resort_snapshot: ResortSnapshot,
    skipass_snapshot: SkipassSnapshot,
    dgt_parsed: tuple[str | None, list[DgtIncident]],
    forecast_snapshot: ForecastSnapshot,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={CONF_ROUTE_ENABLED: False})
    entry.add_to_hass(hass)

    with (
        patch("custom_components.hans.coordinator.ResortClient.fetch", AsyncMock(return_value=resort_snapshot)),
        patch("custom_components.hans.coordinator.SkipassClient.fetch", AsyncMock(return_value=skipass_snapshot)),
        patch("custom_components.hans.coordinator.DgtClient.fetch_all_incidents", AsyncMock(return_value=dgt_parsed)),
        patch("custom_components.hans.coordinator.ForecastClient.fetch", AsyncMock(return_value=forecast_snapshot)),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    # 5 logical devices created
    dev_reg = dr.async_get(hass)
    devices = dr.async_entries_for_config_entry(dev_reg, entry.entry_id)
    assert len(devices) == 5

    # Check key resort, skipass, traffic, forecast states
    status_state = hass.states.get("sensor.sierra_nevada_resort_status")
    assert status_state is not None
    assert status_state.state == "standby_to_open"
    assert status_state.attributes["lifts_total"] == 23
    assert status_state.attributes["forecast_lifts_open"] == 7
    assert status_state.attributes["forecast_pistes_open"] == 6
    assert status_state.attributes["forecast_skiable_km"] == 4.0
    assert status_state.attributes["activities_open"] == 4

    # Regression: snowfall_24h attributes stay well under HA Recorder's 16 KB cap
    snow_state = hass.states.get("sensor.sierra_nevada_weather_borreguiles_snowfall_24h")
    assert snow_state is not None
    assert "hourly_72h" not in snow_state.attributes
    assert len(str(snow_state.attributes)) < 8000

    today_price = hass.states.get("sensor.sierra_nevada_skipass_today_price")
    assert today_price is not None
    assert float(today_price.state) == 43.0

    today_occ = hass.states.get("sensor.sierra_nevada_skipass_today_occupancy")
    assert today_occ is not None
    assert int(today_occ.state) == 9

    a395_status = hass.states.get("sensor.sierra_nevada_road_traffic_a_395_access_status")
    assert a395_status is not None
    assert a395_status.state == "open"
    assert a395_status.attributes["upper_pass_closed"] is True

    upper_closed = hass.states.get("binary_sensor.sierra_nevada_road_traffic_a_395_upper_pass_closed")
    assert upper_closed is not None
    assert upper_closed.state == "on"

    # All 23 individual lifts registered and enabled
    ent_reg = er.async_get(hass)
    all_ents = er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    lift_ents = [e for e in all_ents if e.unique_id.startswith(f"{entry.entry_id}_lift_")]
    assert len(lift_ents) == 23
    assert all(e.disabled_by is None for e in lift_ents)

    # 22 webcams registered: 5 hero enabled, 17 disabled by default
    cam_ents = [e for e in all_ents if e.domain == "camera"]
    assert len(cam_ents) == 22
    assert sum(1 for e in cam_ents if e.disabled_by is None) == 5
    assert sum(1 for e in cam_ents if e.disabled_by is not None) == 17

    # 3 weather entities exist
    weather_ents = [e for e in all_ents if e.domain == "weather"]
    assert len(weather_ents) == 3

    # Clean unload
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


@pytest.mark.asyncio
async def test_fault_isolation_when_one_upstream_fails(
    hass: HomeAssistant,
    resort_snapshot: ResortSnapshot,
    dgt_parsed: tuple[str | None, list[DgtIncident]],
    forecast_snapshot: ForecastSnapshot,
) -> None:
    """If CentroComercio is down at startup, Resort/DGT/Forecast must still load cleanly."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={CONF_ROUTE_ENABLED: False})
    entry.add_to_hass(hass)

    with (
        patch("custom_components.hans.coordinator.ResortClient.fetch", AsyncMock(return_value=resort_snapshot)),
        patch(
            "custom_components.hans.coordinator.SkipassClient.fetch",
            AsyncMock(side_effect=SkipassApiError("shop down")),
        ),
        patch("custom_components.hans.coordinator.DgtClient.fetch_all_incidents", AsyncMock(return_value=dgt_parsed)),
        patch("custom_components.hans.coordinator.ForecastClient.fetch", AsyncMock(return_value=forecast_snapshot)),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert hass.states.get("sensor.sierra_nevada_resort_status").state == "standby_to_open"  # type: ignore[union-attr]
    assert hass.states.get("sensor.sierra_nevada_road_traffic_a_395_access_status").state == "open"  # type: ignore[union-attr]
    assert hass.states.get("sensor.sierra_nevada_skipass_today_price").state == "unavailable"  # type: ignore[union-attr]


@pytest.mark.asyncio
async def test_skipass_price_change_event_emitted(
    hass: HomeAssistant,
    resort_snapshot: ResortSnapshot,
    skipass_snapshot: SkipassSnapshot,
    dgt_parsed: tuple[str | None, list[DgtIncident]],
    forecast_snapshot: ForecastSnapshot,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={CONF_ROUTE_ENABLED: False})
    entry.add_to_hass(hass)

    # Create a mutated second snapshot where today's price increased from 43.0 -> 49.5
    updated_days = [
        replace(d, price_eur=49.5) if idx == 0 else d
        for idx, d in enumerate(skipass_snapshot.days)
    ]
    updated_snap = replace(skipass_snapshot, days=updated_days, today=updated_days[0])

    fetch_mock = AsyncMock(side_effect=[skipass_snapshot, updated_snap])
    events: list[Event] = []
    hass.bus.async_listen(EVENT_PRICE_CHANGED, events.append)

    with (
        patch("custom_components.hans.coordinator.ResortClient.fetch", AsyncMock(return_value=resort_snapshot)),
        patch("custom_components.hans.coordinator.SkipassClient.fetch", fetch_mock),
        patch("custom_components.hans.coordinator.DgtClient.fetch_all_incidents", AsyncMock(return_value=dgt_parsed)),
        patch("custom_components.hans.coordinator.ForecastClient.fetch", AsyncMock(return_value=forecast_snapshot)),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert len(events) == 0

        await entry.runtime_data.skipass.async_refresh()
        await hass.async_block_till_done()

    assert len(events) == 1
    assert events[0].data["date"] == "2026-12-07"
    assert events[0].data["old_price_eur"] == 43.0
    assert events[0].data["new_price_eur"] == 49.5
    assert events[0].data["delta_eur"] == 6.5


@pytest.mark.asyncio
async def test_bidirectional_route_watch_and_refresh_service(
    hass: HomeAssistant,
    resort_snapshot: ResortSnapshot,
    skipass_snapshot: SkipassSnapshot,
    dgt_parsed: tuple[str | None, list[DgtIncident]],
    forecast_snapshot: ForecastSnapshot,
    sample_route_to: RoutePolyline,
    sample_route_from: RoutePolyline,
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={
            CONF_ROUTE_ENABLED: True,
            CONF_ORIGIN_NAME: "Malaga",
            CONF_ORIGIN_LAT: 36.6749,
            CONF_ORIGIN_LON: -4.4991,
            CONF_GOOGLE_API_KEY: "test-key",
            CONF_ROUTE_SCAN_INTERVAL: 1800,
        },
    )
    entry.add_to_hass(hass)

    route_mock = AsyncMock(
        side_effect=[sample_route_to, sample_route_from, sample_route_to, sample_route_from]
    )

    with (
        patch("custom_components.hans.coordinator.ResortClient.fetch", AsyncMock(return_value=resort_snapshot)),
        patch("custom_components.hans.coordinator.SkipassClient.fetch", AsyncMock(return_value=skipass_snapshot)),
        patch("custom_components.hans.coordinator.DgtClient.fetch_all_incidents", AsyncMock(return_value=dgt_parsed)),
        patch("custom_components.hans.coordinator.ForecastClient.fetch", AsyncMock(return_value=forecast_snapshot)),
        patch("custom_components.hans.coordinator.GoogleRoutesClient.fetch_route", route_mock),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        to_eta = hass.states.get("sensor.sierra_nevada_road_traffic_drive_to_pradollano_eta")
        from_eta = hass.states.get("sensor.sierra_nevada_road_traffic_drive_from_pradollano_eta")
        to_delay = hass.states.get("sensor.sierra_nevada_road_traffic_drive_to_pradollano_traffic_delay")
        from_delay = hass.states.get("sensor.sierra_nevada_road_traffic_drive_from_pradollano_traffic_delay")
        assert to_eta is not None and int(to_eta.state) == 140
        assert from_eta is not None and int(from_eta.state) == 135
        assert to_delay is not None and int(to_delay.state) == 15
        assert from_delay is not None and int(from_delay.state) == 0
        assert to_eta.attributes["route_description"] == "A-92 and A-44"
        assert to_eta.attributes["route_warnings"] == ["This route has tolls."]
        assert to_eta.attributes["estimated_arrival"] is not None

        # Service call triggers refresh cleanly
        await hass.services.async_call(DOMAIN, SERVICE_REFRESH_ROUTE, blocking=True)
        await hass.async_block_till_done()
        assert route_mock.call_count == 4


@pytest.mark.asyncio
async def test_single_direction_route_watch_fetches_only_one_direction(
    hass: HomeAssistant,
    resort_snapshot: ResortSnapshot,
    skipass_snapshot: SkipassSnapshot,
    dgt_parsed: tuple[str | None, list[DgtIncident]],
    forecast_snapshot: ForecastSnapshot,
    sample_route_from: RoutePolyline,
) -> None:
    """Single-direction mode (e.g. snow house -> coast) makes 1 Google call and exposes only that direction."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={
            CONF_ROUTE_ENABLED: True,
            CONF_ROUTE_DIRECTION: ROUTE_DIRECTION_FROM,
            CONF_ORIGIN_NAME: "Malaga",
            CONF_ORIGIN_LAT: 36.6749,
            CONF_ORIGIN_LON: -4.4991,
            CONF_GOOGLE_API_KEY: "test-key",
            CONF_ROUTE_SCAN_INTERVAL: 1800,
        },
    )
    entry.add_to_hass(hass)

    route_mock = AsyncMock(return_value=sample_route_from)

    with (
        patch("custom_components.hans.coordinator.ResortClient.fetch", AsyncMock(return_value=resort_snapshot)),
        patch("custom_components.hans.coordinator.SkipassClient.fetch", AsyncMock(return_value=skipass_snapshot)),
        patch("custom_components.hans.coordinator.DgtClient.fetch_all_incidents", AsyncMock(return_value=dgt_parsed)),
        patch("custom_components.hans.coordinator.ForecastClient.fetch", AsyncMock(return_value=forecast_snapshot)),
        patch("custom_components.hans.coordinator.GoogleRoutesClient.fetch_route", route_mock),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        assert route_mock.call_count == 1
        assert hass.states.get("sensor.sierra_nevada_road_traffic_drive_from_pradollano_eta") is not None
        assert hass.states.get("sensor.sierra_nevada_road_traffic_drive_to_pradollano_eta") is None
