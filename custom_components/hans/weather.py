"""Multi-altitude Weather platform for HANS (Pradollano, Borreguiles, Veleta)."""

from __future__ import annotations

from homeassistant.components.weather import (
    Forecast,
    WeatherEntity,
    WeatherEntityFeature,
)
from homeassistant.const import UnitOfLength, UnitOfSpeed, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api.forecast import ALTITUDE_SPECS
from .api.models import AltitudeForecast
from .const import DEVICE_WEATHER
from .coordinator import ForecastCoordinator, HansConfigEntry
from .entity import HansEntity


class HansAltitudeWeather(HansEntity[ForecastCoordinator], WeatherEntity):
    """Native HA weather entity for a Sierra Nevada elevation band."""

    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_native_wind_speed_unit = UnitOfSpeed.KILOMETERS_PER_HOUR
    _attr_native_precipitation_unit = UnitOfLength.MILLIMETERS
    _attr_supported_features = (
        WeatherEntityFeature.FORECAST_DAILY | WeatherEntityFeature.FORECAST_HOURLY
    )

    def __init__(
        self,
        coordinator: ForecastCoordinator,
        entry_id: str,
        alt_slug: str,
        alt_name: str,
        elevation_m: int,
    ) -> None:
        super().__init__(coordinator, entry_id, DEVICE_WEATHER, f"weather_{alt_slug}")
        self._alt_slug = alt_slug
        self._elevation_m = elevation_m
        self._attr_name = f"{alt_name} ({elevation_m:,} m)"

    def _current(self) -> AltitudeForecast | None:
        snap = self.coordinator.data
        if snap is None:
            return None
        return snap.altitudes.get(self._alt_slug)

    @property
    def condition(self) -> str | None:
        cur = self._current()
        return cur.condition if cur else None

    @property
    def native_temperature(self) -> float | None:
        cur = self._current()
        return cur.temperature_c if cur else None

    @property
    def native_apparent_temperature(self) -> float | None:
        cur = self._current()
        return cur.apparent_temperature_c if cur else None

    @property
    def native_wind_speed(self) -> float | None:
        cur = self._current()
        return cur.wind_speed_kmh if cur else None

    @property
    def native_wind_gust_speed(self) -> float | None:
        cur = self._current()
        return cur.wind_gusts_kmh if cur else None

    @property
    def wind_bearing(self) -> float | None:
        cur = self._current()
        return cur.wind_direction_deg if cur else None

    @property
    def cloud_coverage(self) -> int | None:
        cur = self._current()
        return cur.cloud_cover_pct if cur else None

    async def async_forecast_daily(self) -> list[Forecast] | None:
        cur = self._current()
        if cur is None:
            return None
        out: list[Forecast] = []
        for pt in cur.daily:
            out.append(
                Forecast(
                    datetime=pt.day,
                    condition=pt.condition,
                    native_temperature=pt.temp_max_c,
                    native_templow=pt.temp_min_c,
                    native_precipitation=pt.precipitation_mm,
                    precipitation_probability=pt.precipitation_probability_max,
                    native_wind_speed=pt.wind_speed_max_kmh,
                    native_wind_gust_speed=pt.wind_gusts_max_kmh,
                )
            )
        return out

    async def async_forecast_hourly(self) -> list[Forecast] | None:
        cur = self._current()
        if cur is None:
            return None
        out: list[Forecast] = []
        for pt in cur.hourly[:72]:
            out.append(
                Forecast(
                    datetime=pt.time,
                    condition=pt.condition,
                    native_temperature=pt.temperature_c,
                    native_precipitation=pt.precipitation_mm,
                    precipitation_probability=pt.precipitation_probability,
                    native_wind_speed=pt.wind_speed_kmh,
                    native_wind_gust_speed=pt.wind_gusts_kmh,
                    wind_bearing=pt.wind_direction_deg,
                )
            )
        return out


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HansConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the 3 multi-altitude weather entities."""
    rt = entry.runtime_data
    async_add_entities(
        [
            HansAltitudeWeather(rt.forecast, entry.entry_id, slug, name, elev)
            for slug, name, elev, _coords in ALTITUDE_SPECS
        ]
    )
