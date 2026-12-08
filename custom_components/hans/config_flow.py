"""Config flow and Options flow for HANS (Home Assistant Nevada Sierra)."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback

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
    NAME,
    PRADOLLANO_COORDS,
    ROUTE_DIRECTION_BOTH,
    ROUTE_DIRECTION_FROM,
    ROUTE_DIRECTION_TO,
)

ROUTE_DIRECTION_OPTIONS = {
    ROUTE_DIRECTION_TO: "Origin → Destination only",
    ROUTE_DIRECTION_FROM: "Destination → Origin only",
    ROUTE_DIRECTION_BOTH: "Both directions",
}


def _validate_route_fields(data: dict[str, Any]) -> dict[str, str]:
    errors: dict[str, str] = {}
    if data.get(CONF_ROUTE_ENABLED):
        if not str(data.get(CONF_GOOGLE_API_KEY, "")).strip():
            errors[CONF_GOOGLE_API_KEY] = "api_key_required"
        lat = data.get(CONF_ORIGIN_LAT)
        lon = data.get(CONF_ORIGIN_LON)
        if lat is None or not (-90.0 <= float(lat) <= 90.0):
            errors[CONF_ORIGIN_LAT] = "invalid_coordinates"
        if lon is None or not (-180.0 <= float(lon) <= 180.0):
            errors[CONF_ORIGIN_LON] = "invalid_coordinates"
        dlat = data.get(CONF_DEST_LAT, PRADOLLANO_COORDS[0])
        dlon = data.get(CONF_DEST_LON, PRADOLLANO_COORDS[1])
        if dlat is None or not (-90.0 <= float(dlat) <= 90.0):
            errors[CONF_DEST_LAT] = "invalid_coordinates"
        if dlon is None or not (-180.0 <= float(dlon) <= 180.0):
            errors[CONF_DEST_LON] = "invalid_coordinates"
    return errors


class HansConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for HANS."""

    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Initial zero-config step with optional route-watch toggle."""
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()

        if user_input is not None:
            self._data.update(user_input)
            if user_input.get(CONF_ROUTE_ENABLED):
                return await self.async_step_route()
            return self.async_create_entry(title=NAME, data=self._data)

        schema = vol.Schema(
            {
                vol.Optional(CONF_ROUTE_ENABLED, default=False): bool,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)  # type: ignore[arg-type]

    async def async_step_route(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Optional bidirectional route watch configuration (Origin <-> Pradollano)."""
        errors: dict[str, str] = {}
        if user_input is not None:
            merged = {**self._data, **user_input, CONF_ROUTE_ENABLED: True}
            errors = _validate_route_fields(merged)
            if not errors:
                return self.async_create_entry(title=NAME, data=merged)

        default_lat = self.hass.config.latitude
        default_lon = self.hass.config.longitude
        schema = vol.Schema(
            {
                vol.Required(CONF_ORIGIN_NAME, default=DEFAULT_ORIGIN_NAME): str,
                vol.Required(CONF_ORIGIN_LAT, default=default_lat): vol.Coerce(float),
                vol.Required(CONF_ORIGIN_LON, default=default_lon): vol.Coerce(float),
                vol.Optional(CONF_DEST_NAME, default=DEFAULT_DEST_NAME): str,
                vol.Optional(CONF_DEST_LAT, default=PRADOLLANO_COORDS[0]): vol.Coerce(float),
                vol.Optional(CONF_DEST_LON, default=PRADOLLANO_COORDS[1]): vol.Coerce(float),
                vol.Optional(
                    CONF_ROUTE_DIRECTION, default=ROUTE_DIRECTION_BOTH
                ): vol.In(ROUTE_DIRECTION_OPTIONS),
                vol.Required(CONF_GOOGLE_API_KEY, default=""): str,
                vol.Optional(
                    CONF_ROUTE_SCAN_INTERVAL, default=DEFAULT_ROUTE_SCAN_INTERVAL
                ): vol.All(vol.Coerce(int), vol.Range(min=0, max=86400)),
                vol.Optional(
                    CONF_ROUTE_THRESHOLD_M, default=DEFAULT_ROUTE_THRESHOLD_M
                ): vol.All(vol.Coerce(int), vol.Range(min=50, max=2000)),
            }
        )
        return self.async_show_form(step_id="route", data_schema=schema, errors=errors)  # type: ignore[arg-type]

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return HansOptionsFlow()


class HansOptionsFlow(OptionsFlow):
    """Configure polling intervals and optional Route Watch settings."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        cur = {**self.config_entry.data, **self.config_entry.options}

        if user_input is not None:
            errors = _validate_route_fields(user_input)
            if not errors:
                return self.async_create_entry(title="", data=user_input)

        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_RESORT_SCAN_INTERVAL,
                    default=cur.get(CONF_RESORT_SCAN_INTERVAL, DEFAULT_RESORT_SCAN_INTERVAL),
                ): vol.All(vol.Coerce(int), vol.Range(min=60, max=3600)),
                vol.Optional(
                    CONF_SKIPASS_SCAN_INTERVAL,
                    default=cur.get(CONF_SKIPASS_SCAN_INTERVAL, DEFAULT_SKIPASS_SCAN_INTERVAL),
                ): vol.All(vol.Coerce(int), vol.Range(min=300, max=7200)),
                vol.Optional(
                    CONF_TRAFFIC_SCAN_INTERVAL,
                    default=cur.get(CONF_TRAFFIC_SCAN_INTERVAL, DEFAULT_TRAFFIC_SCAN_INTERVAL),
                ): vol.All(vol.Coerce(int), vol.Range(min=60, max=3600)),
                vol.Optional(
                    CONF_FORECAST_SCAN_INTERVAL,
                    default=cur.get(CONF_FORECAST_SCAN_INTERVAL, DEFAULT_FORECAST_SCAN_INTERVAL),
                ): vol.All(vol.Coerce(int), vol.Range(min=300, max=7200)),
                vol.Optional(
                    CONF_ROUTE_ENABLED,
                    default=bool(cur.get(CONF_ROUTE_ENABLED, False)),
                ): bool,
                vol.Optional(
                    CONF_ORIGIN_NAME,
                    default=cur.get(CONF_ORIGIN_NAME, DEFAULT_ORIGIN_NAME),
                ): str,
                vol.Optional(
                    CONF_ORIGIN_LAT,
                    default=cur.get(CONF_ORIGIN_LAT, self.hass.config.latitude),
                ): vol.Coerce(float),
                vol.Optional(
                    CONF_ORIGIN_LON,
                    default=cur.get(CONF_ORIGIN_LON, self.hass.config.longitude),
                ): vol.Coerce(float),
                vol.Optional(
                    CONF_DEST_NAME,
                    default=cur.get(CONF_DEST_NAME, DEFAULT_DEST_NAME),
                ): str,
                vol.Optional(
                    CONF_DEST_LAT,
                    default=cur.get(CONF_DEST_LAT, PRADOLLANO_COORDS[0]),
                ): vol.Coerce(float),
                vol.Optional(
                    CONF_DEST_LON,
                    default=cur.get(CONF_DEST_LON, PRADOLLANO_COORDS[1]),
                ): vol.Coerce(float),
                vol.Optional(
                    CONF_ROUTE_DIRECTION,
                    default=cur.get(CONF_ROUTE_DIRECTION, ROUTE_DIRECTION_BOTH),
                ): vol.In(ROUTE_DIRECTION_OPTIONS),
                vol.Optional(
                    CONF_GOOGLE_API_KEY,
                    default=cur.get(CONF_GOOGLE_API_KEY, ""),
                ): str,
                vol.Optional(
                    CONF_ROUTE_SCAN_INTERVAL,
                    default=cur.get(CONF_ROUTE_SCAN_INTERVAL, DEFAULT_ROUTE_SCAN_INTERVAL),
                ): vol.All(vol.Coerce(int), vol.Range(min=0, max=86400)),
                vol.Optional(
                    CONF_ROUTE_THRESHOLD_M,
                    default=cur.get(CONF_ROUTE_THRESHOLD_M, DEFAULT_ROUTE_THRESHOLD_M),
                ): vol.All(vol.Coerce(int), vol.Range(min=50, max=2000)),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)  # type: ignore[arg-type]
