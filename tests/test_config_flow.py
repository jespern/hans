"""Tests for HANS config flow and options flow."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hans.const import (
    CONF_GOOGLE_API_KEY,
    CONF_ORIGIN_LAT,
    CONF_ORIGIN_LON,
    CONF_ORIGIN_NAME,
    CONF_RESORT_SCAN_INTERVAL,
    CONF_ROUTE_ENABLED,
    CONF_ROUTE_SCAN_INTERVAL,
    DOMAIN,
)


@pytest.mark.asyncio
async def test_config_flow_zero_config(hass: HomeAssistant) -> None:
    with patch("custom_components.hans.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "user"

        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ROUTE_ENABLED: False}
        )
        assert result2["type"] is FlowResultType.CREATE_ENTRY
        assert result2["data"] == {CONF_ROUTE_ENABLED: False}


@pytest.mark.asyncio
async def test_config_flow_with_route_validation_and_success(hass: HomeAssistant) -> None:
    with patch("custom_components.hans.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ROUTE_ENABLED: True}
        )
        assert result2["type"] is FlowResultType.FORM
        assert result2["step_id"] == "route"

        # Empty API key -> validation error
        result_err = await hass.config_entries.flow.async_configure(
            result2["flow_id"],
            {
                CONF_ORIGIN_NAME: "Malaga",
                CONF_ORIGIN_LAT: 36.6749,
                CONF_ORIGIN_LON: -4.4991,
                CONF_GOOGLE_API_KEY: "",
                CONF_ROUTE_SCAN_INTERVAL: 1800,
            },
        )
        assert result_err["type"] is FlowResultType.FORM
        assert result_err["errors"] == {CONF_GOOGLE_API_KEY: "api_key_required"}

        # Valid submission -> creates entry
        result_ok = await hass.config_entries.flow.async_configure(
            result_err["flow_id"],
            {
                CONF_ORIGIN_NAME: "Malaga",
                CONF_ORIGIN_LAT: 36.6749,
                CONF_ORIGIN_LON: -4.4991,
                CONF_GOOGLE_API_KEY: "secret-key",
                CONF_ROUTE_SCAN_INTERVAL: 0,
            },
        )
        assert result_ok["type"] is FlowResultType.CREATE_ENTRY
        assert result_ok["data"][CONF_ORIGIN_NAME] == "Malaga"
        assert result_ok["data"][CONF_ROUTE_ENABLED] is True


@pytest.mark.asyncio
async def test_config_flow_single_instance_abort(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={CONF_ROUTE_ENABLED: False})
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


@pytest.mark.asyncio
async def test_options_flow_updates_intervals(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={CONF_ROUTE_ENABLED: False})
    entry.add_to_hass(hass)

    with patch("custom_components.hans.async_setup_entry", return_value=True):
        result = await hass.config_entries.options.async_init(entry.entry_id)
        assert result["type"] is FlowResultType.FORM

        result2 = await hass.config_entries.options.async_configure(
            result["flow_id"],
            user_input={
                CONF_RESORT_SCAN_INTERVAL: 600,
                CONF_ROUTE_ENABLED: False,
            },
        )
        assert result2["type"] is FlowResultType.CREATE_ENTRY
        assert entry.options[CONF_RESORT_SCAN_INTERVAL] == 600
