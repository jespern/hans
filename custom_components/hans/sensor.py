"""Sensor platform for HANS (Resort, Skipass, Traffic, and Multi-Altitude Forecast)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    UnitOfLength,
    UnitOfSpeed,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .api.models import (
    ForecastSnapshot,
    ParkingStatus,
    ResortSnapshot,
    RoadAssessment,
    SkipassDay,
    SkipassSnapshot,
    TrafficSnapshot,
)
from .const import DEVICE_RESORT, DEVICE_SKIPASS, DEVICE_TRAFFIC, DEVICE_WEATHER
from .coordinator import HansConfigEntry
from .entity import HansEntity


@dataclass(frozen=True, kw_only=True)
class HansSensorDescription[DataT](SensorEntityDescription):
    """Sensor description with value and optional extra-attribute extractors."""

    value_fn: Callable[[DataT], Any]
    attrs_fn: Callable[[DataT], dict[str, Any]] | None = None


class HansSensor[CoordT: DataUpdateCoordinator[Any], DataT](
    HansEntity[CoordT], SensorEntity
):
    """Generic HANS coordinator-backed sensor."""

    entity_description: HansSensorDescription[DataT]

    def __init__(
        self,
        coordinator: CoordT,
        entry_id: str,
        device_key: str,
        description: HansSensorDescription[DataT],
    ) -> None:
        super().__init__(coordinator, entry_id, device_key, f"sensor_{description.key}")
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        data: DataT | None = self.coordinator.data
        if data is None:
            return None
        return self.entity_description.value_fn(data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        data: DataT | None = self.coordinator.data
        if data is None or self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(data)


# ---------------------------------------------------------------------------
# Helpers for Resort sensors
# ---------------------------------------------------------------------------


def _parking(snap: ResortSnapshot, slug: str) -> ParkingStatus | None:
    return snap.active.parkings.get(slug)


def _parking_attrs(snap: ResortSnapshot, slug: str) -> dict[str, Any]:
    pk = _parking(snap, slug)
    if pk is None:
        return {}
    return {
        "name": pk.name,
        "zone": pk.zone,
        "status": pk.status,
        "status_raw": pk.status_raw,
        "hours": pk.hours,
        "total_spaces": pk.total_spaces,
        "has_ev_charging": pk.has_ev_charging,
        "ev_spaces": pk.ev_spaces,
    }


def _resort_status_attrs(snap: ResortSnapshot) -> dict[str, Any]:
    a = snap.active
    f = snap.forecast
    return {
        "report_source": a.name,
        "status_raw": a.status_raw,
        "updated_date": a.updated_date,
        "updated_time": a.updated_time,
        "opening_message": a.opening_message,
        "lifts_total": a.lifts_total,
        "pistes_total": a.pistes_total,
        "skiable_km_total": a.skiable_km_total,
        "activities_open": a.activities_open,
        "activities_total": a.activities_total,
        "forecast_status": f.status if f else a.status,
        "forecast_lifts_open": f.lifts_forecast if f and f.lifts_forecast is not None else a.lifts_forecast,
        "forecast_pistes_open": f.pistes_forecast if f and f.pistes_forecast is not None else a.pistes_forecast,
        "forecast_skiable_km": (
            f.skiable_km_forecast
            if f and f.skiable_km_forecast is not None
            else (f.skiable_km_open if f else a.skiable_km_forecast)
        ),
        "zones_snow": {
            slug: {
                "name": z.name,
                "depth_min_cm": z.depth_min_cm,
                "depth_max_cm": z.depth_max_cm,
                "quality": z.quality,
                "is_closed": z.is_closed,
            }
            for slug, z in a.zones.items()
        },
        "activities": {
            slug: {"name": act.name, "is_open": act.is_open}
            for slug, act in a.activities.items()
        },
        "text_forecasts": a.text_forecasts,
    }


def _pistes_attrs(snap: ResortSnapshot) -> dict[str, Any]:
    a = snap.active
    return {
        "pistes_total": a.pistes_total,
        "pistes_forecast": a.pistes_forecast,
        "by_difficulty": a.pistes_by_difficulty,
        "by_zone": a.pistes_by_zone,
    }


def _lifts_attrs(snap: ResortSnapshot) -> dict[str, Any]:
    a = snap.active
    return {
        "lifts_total": a.lifts_total,
        "lifts_forecast": a.lifts_forecast,
        "lifts": [
            {
                "slug": lift.slug,
                "name": lift.name,
                "type": lift.lift_type,
                "is_open": lift.is_open,
                "status": lift.status,
            }
            for lift in a.lifts.values()
        ],
    }


def _alt_weather_attrs(snap: ResortSnapshot, alt_slug: str) -> dict[str, Any]:
    w = snap.active.weather.get(alt_slug)
    if w is None:
        return {}
    return {
        "elevation_m": w.elevation_m,
        "wind_kmh": w.wind_kmh,
        "wind_direction": w.wind_direction,
        "visibility": w.visibility,
        "visibility_raw": w.visibility_raw,
        "sky": w.sky,
        "sky_raw": w.sky_raw,
        "forecast_min_c": w.forecast_min_c,
        "forecast_max_c": w.forecast_max_c,
    }


RESORT_SENSORS: tuple[HansSensorDescription[ResortSnapshot], ...] = (
    HansSensorDescription(
        key="resort_status",
        name="Status",
        icon="mdi:ski",
        value_fn=lambda d: d.active.status,
        attrs_fn=_resort_status_attrs,
    ),
    HansSensorDescription(
        key="lifts_open",
        name="Lifts Open",
        icon="mdi:gondola",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.active.lifts_open,
        attrs_fn=_lifts_attrs,
    ),
    HansSensorDescription(
        key="lifts_forecast",
        name="Lifts Tomorrow Forecast",
        icon="mdi:gondola",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: (
            d.forecast.lifts_forecast
            if d.forecast and d.forecast.lifts_forecast is not None
            else d.active.lifts_forecast
        ),
    ),
    HansSensorDescription(
        key="pistes_open",
        name="Pistes Open",
        icon="mdi:slope-downhill",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.active.pistes_open,
        attrs_fn=_pistes_attrs,
    ),
    HansSensorDescription(
        key="pistes_forecast",
        name="Pistes Tomorrow Forecast",
        icon="mdi:slope-downhill",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: (
            d.forecast.pistes_forecast
            if d.forecast and d.forecast.pistes_forecast is not None
            else d.active.pistes_forecast
        ),
    ),
    HansSensorDescription(
        key="skiable_km_open",
        name="Skiable Distance",
        icon="mdi:map-marker-distance",
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.active.skiable_km_open,
        attrs_fn=lambda d: {
            "total_km": d.active.skiable_km_total,
            "forecast_km": (
                d.forecast.skiable_km_forecast
                if d.forecast and d.forecast.skiable_km_forecast is not None
                else d.active.skiable_km_forecast
            ),
        },
    ),
    HansSensorDescription(
        key="skiable_km_forecast",
        name="Skiable Distance Tomorrow",
        icon="mdi:map-marker-distance",
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: (
            d.forecast.skiable_km_forecast
            if d.forecast and d.forecast.skiable_km_forecast is not None
            else (d.forecast.skiable_km_open if d.forecast else d.active.skiable_km_forecast)
        ),
    ),
    HansSensorDescription(
        key="activities_open",
        name="Activities Open",
        icon="mdi:sledding",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.active.activities_open,
        attrs_fn=lambda d: {"total": d.active.activities_total},
    ),
    HansSensorDescription(
        key="snow_depth_min",
        name="Snow Depth Min",
        icon="mdi:snowflake",
        native_unit_of_measurement=UnitOfLength.CENTIMETERS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.active.snow_min_cm,
    ),
    HansSensorDescription(
        key="snow_depth_max",
        name="Snow Depth Max",
        icon="mdi:snowflake",
        native_unit_of_measurement=UnitOfLength.CENTIMETERS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.active.snow_max_cm,
    ),
    HansSensorDescription(
        key="snow_quality",
        name="Snow Quality",
        icon="mdi:snowflake-thermometer",
        value_fn=lambda d: d.active.snow_quality,
        attrs_fn=lambda d: {"raw": d.active.snow_quality_raw},
    ),
    HansSensorDescription(
        key="avalanche_risk",
        name="Avalanche Risk",
        icon="mdi:landslide",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.active.avalanche_risk,
        attrs_fn=lambda d: {"scale_max": 5},
    ),
    HansSensorDescription(
        key="uv_index",
        name="UV Index",
        icon="mdi:weather-sunny-alert",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.active.uv_index,
    ),
    # Live 3-altitude station observations from Cetursa
    HansSensorDescription(
        key="live_veleta_temp",
        name="Veleta Temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.active.weather["veleta"].temperature_c if "veleta" in d.active.weather else None,
        attrs_fn=lambda d: _alt_weather_attrs(d, "veleta"),
    ),
    HansSensorDescription(
        key="live_veleta_wind",
        name="Veleta Wind Speed",
        device_class=SensorDeviceClass.WIND_SPEED,
        native_unit_of_measurement=UnitOfSpeed.KILOMETERS_PER_HOUR,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.active.weather["veleta"].wind_kmh if "veleta" in d.active.weather else None,
    ),
    HansSensorDescription(
        key="live_borreguiles_temp",
        name="Borreguiles Temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.active.weather["borreguiles"].temperature_c if "borreguiles" in d.active.weather else None,
        attrs_fn=lambda d: _alt_weather_attrs(d, "borreguiles"),
    ),
    HansSensorDescription(
        key="live_borreguiles_wind",
        name="Borreguiles Wind Speed",
        device_class=SensorDeviceClass.WIND_SPEED,
        native_unit_of_measurement=UnitOfSpeed.KILOMETERS_PER_HOUR,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.active.weather["borreguiles"].wind_kmh if "borreguiles" in d.active.weather else None,
    ),
    HansSensorDescription(
        key="live_pradollano_temp",
        name="Pradollano Temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.active.weather["pradollano"].temperature_c if "pradollano" in d.active.weather else None,
        attrs_fn=lambda d: _alt_weather_attrs(d, "pradollano"),
    ),
    HansSensorDescription(
        key="live_pradollano_wind",
        name="Pradollano Wind Speed",
        device_class=SensorDeviceClass.WIND_SPEED,
        native_unit_of_measurement=UnitOfSpeed.KILOMETERS_PER_HOUR,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.active.weather["pradollano"].wind_kmh if "pradollano" in d.active.weather else None,
    ),
    # 4 Resort Parkings
    HansSensorDescription(
        key="parking_plaza_andalucia",
        name="Parking Plaza Andalucía Free Spaces",
        icon="mdi:parking",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: pk.free_spaces if (pk := _parking(d, "parkingsubterraneo")) else None,
        attrs_fn=lambda d: _parking_attrs(d, "parkingsubterraneo"),
    ),
    HansSensorDescription(
        key="parking_los_penones",
        name="Parking Los Peñones Free Spaces",
        icon="mdi:parking",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: pk.free_spaces if (pk := _parking(d, "parkinglospenones")) else None,
        attrs_fn=lambda d: _parking_attrs(d, "parkinglospenones"),
    ),
    HansSensorDescription(
        key="parking_la_sabina",
        name="Parking La Sabina Free Spaces",
        icon="mdi:parking",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: pk.free_spaces if (pk := _parking(d, "parkingsabina")) else None,
        attrs_fn=lambda d: _parking_attrs(d, "parkingsabina"),
    ),
    HansSensorDescription(
        key="parking_autobuses",
        name="Parking Autobuses Free Spaces",
        icon="mdi:bus-stop",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: pk.free_spaces if (pk := _parking(d, "parkingautobuses")) else None,
        attrs_fn=lambda d: _parking_attrs(d, "parkingautobuses"),
    ),
)


# ---------------------------------------------------------------------------
# Skipass Busyness & Dynamic Pricing sensors
# ---------------------------------------------------------------------------


def _day_attrs(day: SkipassDay | None) -> dict[str, Any]:
    return day.to_dict() if day is not None else {}


def _skipass_day_sensors(
    prefix: str, label: str, getter: Callable[[SkipassSnapshot], SkipassDay | None]
) -> tuple[HansSensorDescription[SkipassSnapshot], ...]:
    return (
        HansSensorDescription(
            key=f"skipass_{prefix}_price",
            name=f"{label} Price",
            icon="mdi:ticket-percent",
            native_unit_of_measurement="EUR",
            state_class=SensorStateClass.MEASUREMENT,
            value_fn=lambda d, g=getter: (day := g(d)) and day.price_eur,  # type: ignore[misc]
            attrs_fn=lambda d, g=getter: _day_attrs(g(d)),  # type: ignore[misc]
        ),
        HansSensorDescription(
            key=f"skipass_{prefix}_occupancy",
            name=f"{label} Occupancy",
            icon="mdi:account-group",
            native_unit_of_measurement=PERCENTAGE,
            state_class=SensorStateClass.MEASUREMENT,
            value_fn=lambda d, g=getter: (day := g(d)) and day.occupancy_pct,  # type: ignore[misc]
            attrs_fn=lambda d, g=getter: _day_attrs(g(d)),  # type: ignore[misc]
        ),
        HansSensorDescription(
            key=f"skipass_{prefix}_remaining",
            name=f"{label} Passes Remaining",
            icon="mdi:ticket-confirmation",
            state_class=SensorStateClass.MEASUREMENT,
            value_fn=lambda d, g=getter: (day := g(d)) and day.remaining,  # type: ignore[misc]
        ),
        HansSensorDescription(
            key=f"skipass_{prefix}_estimated_sold",
            name=f"{label} Estimated Passes Sold",
            icon="mdi:ticket-account",
            state_class=SensorStateClass.MEASUREMENT,
            value_fn=lambda d, g=getter: (day := g(d)) and day.estimated_sold,  # type: ignore[misc]
        ),
    )


SKIPASS_SENSORS: tuple[HansSensorDescription[SkipassSnapshot], ...] = (
    *_skipass_day_sensors("today", "Today", lambda d: d.today),
    *_skipass_day_sensors("tomorrow", "Tomorrow", lambda d: d.tomorrow),
    *_skipass_day_sensors("next_saturday", "Next Saturday", lambda d: d.next_saturday),
    *_skipass_day_sensors("next_sunday", "Next Sunday", lambda d: d.next_sunday),
    HansSensorDescription(
        key="skipass_calendar",
        name="30-Day Price & Busyness Calendar",
        icon="mdi:calendar-month",
        native_unit_of_measurement="EUR",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.lowest_price_eur,
        attrs_fn=lambda d: {
            "lowest_price_eur": d.lowest_price_eur,
            "highest_price_eur": d.highest_price_eur,
            "has_last_seats": d.has_last_seats,
            "days": [day.to_dict() for day in d.days],
            "recent_price_changes": [c.to_event_data() for c in d.recent_price_changes],
            "history_tracked_days": d.history_tracked_days,
            "history_completed_days": d.history_completed_days,
        },
    ),
)


# ---------------------------------------------------------------------------
# DGT Traffic & Route sensors
# ---------------------------------------------------------------------------


_MADRID_TZ = ZoneInfo("Europe/Madrid")


def _road_attrs(assessment: RoadAssessment | None) -> dict[str, Any]:
    if assessment is None:
        return {}
    est_arrival: str | None = None
    if assessment.eta_min is not None:
        est_arrival = (
            datetime.now(_MADRID_TZ) + timedelta(minutes=assessment.eta_min)
        ).strftime("%H:%M")
    return {
        "name": assessment.name,
        "is_closed": assessment.is_closed,
        "chains_required": assessment.chains_required,
        "winter_level": assessment.winter_level,
        "detour_available": assessment.detour_available,
        "verify": assessment.verify,
        "summary": assessment.summary,
        "incident_count": assessment.incident_count,
        "feed_time": assessment.feed_time,
        "upper_pass_closed": assessment.upper_pass_closed,
        "upper_pass_disruptions": [g.to_dict() for g in assessment.upper_pass_disruptions],
        "eta_min": assessment.eta_min,
        "static_eta_min": assessment.static_eta_min,
        "traffic_delay_min": assessment.traffic_delay_min,
        "estimated_arrival": est_arrival,
        "distance_km": assessment.distance_km,
        "route_description": assessment.route_description,
        "route_warnings": assessment.route_warnings,
        "route_generated_at": assessment.route_generated_at,
        "disruptions": [g.to_dict() for g in assessment.disruptions],
        "near_route": [g.to_dict() for g in assessment.near_route],
    }


TRAFFIC_CORE_SENSORS: tuple[HansSensorDescription[TrafficSnapshot], ...] = (
    HansSensorDescription(
        key="a395_status",
        name="A-395 Access Status",
        icon="mdi:road-variant",
        value_fn=lambda d: d.a395.status,
        attrs_fn=lambda d: _road_attrs(d.a395),
    ),
    HansSensorDescription(
        key="a395_winter_level",
        name="A-395 Winter Level",
        icon="mdi:snowflake-alert",
        value_fn=lambda d: d.a395.winter_level,
    ),
    HansSensorDescription(
        key="a395_incidents",
        name="A-395 Active Incidents",
        icon="mdi:alert-outline",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.a395.incident_count,
    ),
)

TRAFFIC_ROUTE_TO_SENSORS: tuple[HansSensorDescription[TrafficSnapshot], ...] = (
    HansSensorDescription(
        key="route_to_resort_eta",
        name="Drive to Pradollano ETA",
        icon="mdi:car-clock",
        native_unit_of_measurement=UnitOfTime.MINUTES,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.route_to_resort.eta_min if d.route_to_resort else None,
        attrs_fn=lambda d: _road_attrs(d.route_to_resort),
    ),
    HansSensorDescription(
        key="route_to_resort_status",
        name="Drive to Pradollano Status",
        icon="mdi:road",
        value_fn=lambda d: d.route_to_resort.status if d.route_to_resort else None,
        attrs_fn=lambda d: _road_attrs(d.route_to_resort),
    ),
    HansSensorDescription(
        key="route_to_resort_traffic_delay",
        name="Drive to Pradollano Traffic Delay",
        icon="mdi:traffic-cone",
        native_unit_of_measurement=UnitOfTime.MINUTES,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.route_to_resort.traffic_delay_min if d.route_to_resort else None,
    ),
)

TRAFFIC_ROUTE_FROM_SENSORS: tuple[HansSensorDescription[TrafficSnapshot], ...] = (
    HansSensorDescription(
        key="route_from_resort_eta",
        name="Drive from Pradollano ETA",
        icon="mdi:car-clock",
        native_unit_of_measurement=UnitOfTime.MINUTES,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.route_from_resort.eta_min if d.route_from_resort else None,
        attrs_fn=lambda d: _road_attrs(d.route_from_resort),
    ),
    HansSensorDescription(
        key="route_from_resort_status",
        name="Drive from Pradollano Status",
        icon="mdi:road",
        value_fn=lambda d: d.route_from_resort.status if d.route_from_resort else None,
        attrs_fn=lambda d: _road_attrs(d.route_from_resort),
    ),
    HansSensorDescription(
        key="route_from_resort_traffic_delay",
        name="Drive from Pradollano Traffic Delay",
        icon="mdi:traffic-cone",
        native_unit_of_measurement=UnitOfTime.MINUTES,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.route_from_resort.traffic_delay_min if d.route_from_resort else None,
    ),
)


# ---------------------------------------------------------------------------
# Multi-Altitude Open-Meteo Forecast sensors
# ---------------------------------------------------------------------------


def _forecast_alt_sensors(
    slug: str, label: str
) -> tuple[HansSensorDescription[ForecastSnapshot], ...]:
    return (
        HansSensorDescription(
            key=f"forecast_{slug}_snowfall_24h",
            name=f"{label} Snowfall 24h",
            icon="mdi:weather-snowy-heavy",
            native_unit_of_measurement=UnitOfLength.CENTIMETERS,
            state_class=SensorStateClass.MEASUREMENT,
            value_fn=lambda d, s=slug: (a := d.altitudes.get(s)) and a.snowfall_24h_cm,  # type: ignore[misc]
            attrs_fn=lambda d, s=slug: (  # type: ignore[misc]
                {
                    "elevation_m": a.elevation_m,
                    "snowfall_72h_cm": a.snowfall_72h_cm,
                    "snowfall_7d_cm": a.snowfall_7d_cm,
                    "freezing_level_m": a.freezing_level_m,
                    "max_gust_24h_kmh": a.max_gust_24h_kmh,
                    "daily_7d": [pt.to_dict() for pt in a.daily],
                }
                if (a := d.altitudes.get(s))
                else {}
            ),
        ),
        HansSensorDescription(
            key=f"forecast_{slug}_snowfall_72h",
            name=f"{label} Snowfall 72h",
            icon="mdi:weather-snowy-heavy",
            native_unit_of_measurement=UnitOfLength.CENTIMETERS,
            state_class=SensorStateClass.MEASUREMENT,
            value_fn=lambda d, s=slug: (a := d.altitudes.get(s)) and a.snowfall_72h_cm,  # type: ignore[misc]
        ),
        HansSensorDescription(
            key=f"forecast_{slug}_snowfall_7d",
            name=f"{label} Snowfall 7d",
            icon="mdi:weather-snowy-heavy",
            native_unit_of_measurement=UnitOfLength.CENTIMETERS,
            state_class=SensorStateClass.MEASUREMENT,
            value_fn=lambda d, s=slug: (a := d.altitudes.get(s)) and a.snowfall_7d_cm,  # type: ignore[misc]
        ),
        HansSensorDescription(
            key=f"forecast_{slug}_max_gust_24h",
            name=f"{label} Max Wind Gust 24h",
            device_class=SensorDeviceClass.WIND_SPEED,
            native_unit_of_measurement=UnitOfSpeed.KILOMETERS_PER_HOUR,
            state_class=SensorStateClass.MEASUREMENT,
            value_fn=lambda d, s=slug: (a := d.altitudes.get(s)) and a.max_gust_24h_kmh,  # type: ignore[misc]
        ),
    )


FORECAST_SENSORS: tuple[HansSensorDescription[ForecastSnapshot], ...] = (
    *_forecast_alt_sensors("pradollano", "Pradollano"),
    *_forecast_alt_sensors("borreguiles", "Borreguiles"),
    *_forecast_alt_sensors("veleta", "Veleta"),
    HansSensorDescription(
        key="forecast_freezing_level",
        name="Freezing Level",
        icon="mdi:thermometer-chevron-down",
        native_unit_of_measurement=UnitOfLength.METERS,
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: (a := d.altitudes.get("borreguiles")) and a.freezing_level_m,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HansConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up HANS sensor entities."""
    rt = entry.runtime_data
    entities: list[SensorEntity] = []

    for r_desc in RESORT_SENSORS:
        entities.append(HansSensor(rt.resort, entry.entry_id, DEVICE_RESORT, r_desc))
    for s_desc in SKIPASS_SENSORS:
        entities.append(HansSensor(rt.skipass, entry.entry_id, DEVICE_SKIPASS, s_desc))
    for t_desc in TRAFFIC_CORE_SENSORS:
        entities.append(HansSensor(rt.traffic, entry.entry_id, DEVICE_TRAFFIC, t_desc))
    if rt.route.tracks_to:
        for rt_to_desc in TRAFFIC_ROUTE_TO_SENSORS:
            entities.append(HansSensor(rt.traffic, entry.entry_id, DEVICE_TRAFFIC, rt_to_desc))
    if rt.route.tracks_from:
        for rt_from_desc in TRAFFIC_ROUTE_FROM_SENSORS:
            entities.append(HansSensor(rt.traffic, entry.entry_id, DEVICE_TRAFFIC, rt_from_desc))
    for f_desc in FORECAST_SENSORS:
        entities.append(HansSensor(rt.forecast, entry.entry_id, DEVICE_WEATHER, f_desc))

    async_add_entities(entities)
