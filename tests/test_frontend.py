"""Verify frontend JS bundle registration and entity ID parity with HA runtime."""

from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
import yaml
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hans.api.models import (
    DgtIncident,
    ForecastSnapshot,
    ResortSnapshot,
    RoutePolyline,
    SkipassSnapshot,
)
from custom_components.hans.const import (
    CONF_GOOGLE_API_KEY,
    CONF_ORIGIN_LAT,
    CONF_ORIGIN_LON,
    CONF_ORIGIN_NAME,
    CONF_ROUTE_ENABLED,
    CONF_ROUTE_SCAN_INTERVAL,
    DOMAIN,
)

REPO_ROOT = Path(__file__).parent.parent
CARDS_JS = REPO_ROOT / "custom_components" / "hans" / "frontend" / "hans-cards.js"
DASHBOARD_YAML = REPO_ROOT / "dashboards" / "snow-house-ipad.yaml"

ENTITY_ID_RE = re.compile(
    r"\b(?:sensor|binary_sensor|weather|camera|button)\.sierra_nevada_[a-z0-9_]+\b"
)


@pytest.mark.asyncio
async def test_all_card_and_dashboard_entity_ids_exist_at_runtime(
    hass: HomeAssistant,
    resort_snapshot: ResortSnapshot,
    skipass_snapshot: SkipassSnapshot,
    dgt_parsed: tuple[str | None, list[DgtIncident]],
    forecast_snapshot: ForecastSnapshot,
    sample_route_to: RoutePolyline,
    sample_route_from: RoutePolyline,
) -> None:
    """Guarantee zero entity_id typos between hans-cards.js, dashboard YAML, and HA."""
    assert CARDS_JS.exists()
    dashboard = yaml.safe_load(DASHBOARD_YAML.read_text(encoding="utf-8"))
    assert dashboard["title"] == "Sierra Nevada"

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

    with (
        patch("custom_components.hans.coordinator.ResortClient.fetch", AsyncMock(return_value=resort_snapshot)),
        patch("custom_components.hans.coordinator.SkipassClient.fetch", AsyncMock(return_value=skipass_snapshot)),
        patch("custom_components.hans.coordinator.DgtClient.fetch_all_incidents", AsyncMock(return_value=dgt_parsed)),
        patch("custom_components.hans.coordinator.ForecastClient.fetch", AsyncMock(return_value=forecast_snapshot)),
        patch(
            "custom_components.hans.coordinator.GoogleRoutesClient.fetch_route",
            AsyncMock(side_effect=[sample_route_to, sample_route_from]),
        ),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    ent_reg = er.async_get(hass)
    actual_ids = {
        e.entity_id for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    }

    js_refs = set(ENTITY_ID_RE.findall(CARDS_JS.read_text(encoding="utf-8")))
    yaml_refs = set(ENTITY_ID_RE.findall(DASHBOARD_YAML.read_text(encoding="utf-8")))

    assert js_refs, "Expected entity IDs in hans-cards.js"
    assert yaml_refs, "Expected entity IDs in snow-house-ipad.yaml"

    missing_js = sorted(js_refs - actual_ids)
    missing_yaml = sorted(yaml_refs - actual_ids)
    assert not missing_js, f"Missing entity IDs referenced in hans-cards.js: {missing_js}"
    assert not missing_yaml, f"Missing entity IDs referenced in dashboard YAML: {missing_yaml}"


@pytest.mark.asyncio
async def test_frontend_registers_and_updates_cache_busted_url(hass: HomeAssistant) -> None:
    from types import SimpleNamespace

    from custom_components.hans.const import DOMAIN, FRONTEND_CARD_URL
    from custom_components.hans.frontend import async_register_frontend

    items: list[dict[str, str]] = []

    class _FakeResources:
        store = object()
        loaded = True

        def async_items(self) -> list[dict[str, str]]:
            return list(items)

        async def async_create_item(self, data: dict[str, str]) -> dict[str, str]:
            entry = {"id": "res-1", **data}
            items.append(entry)
            return entry

        async def async_update_item(self, item_id: str, data: dict[str, str]) -> None:
            for item in items:
                if item["id"] == item_id:
                    item.update(data)

    hass.data.pop(f"{DOMAIN}_frontend_registered", None)
    hass.data["lovelace"] = SimpleNamespace(resources=_FakeResources())
    await async_register_frontend(hass)
    assert len(items) == 1
    assert items[0]["url"].startswith(f"{FRONTEND_CARD_URL}?v=")

    # Simulate an older cached version -> should update in-place without duplicating
    items[0]["url"] = f"{FRONTEND_CARD_URL}?v=00000000"
    hass.data.pop(f"{DOMAIN}_frontend_registered", None)
    await async_register_frontend(hass)
    assert len(items) == 1
    assert items[0]["url"] != f"{FRONTEND_CARD_URL}?v=00000000"
