"""Typed data models for all HANS upstream feeds."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

# ---------------------------------------------------------------------------
# Resort Snow Report (Cetursa Umbraco API)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ZoneSnow:
    """Snow depth and quality for one resort zone."""

    slug: str
    name: str
    depth_min_cm: int | None
    depth_max_cm: int | None
    quality: str | None
    quality_raw: str | None
    is_closed: bool


@dataclass(frozen=True, slots=True)
class LiftStatus:
    """Status of a single ski lift."""

    slug: str
    name: str
    is_open: bool
    status: str  # open, forecast, closed
    lift_type: str  # gondola, chairlift, drag, carpet, other


@dataclass(frozen=True, slots=True)
class PisteStatus:
    """Status of a single piste within a zone."""

    slug: str
    name: str
    zone: str
    difficulty: str  # green, blue, red, black, snowpark, special
    is_open: bool
    status: str  # open, partial, forecast, closed
    sections_open: int
    sections_total: int


@dataclass(frozen=True, slots=True)
class AltitudeWeather:
    """Live resort observation at one altitude band."""

    slug: str  # pradollano, borreguiles, veleta
    name: str
    elevation_m: int
    temperature_c: float | None
    wind_kmh: float | None
    wind_direction: str | None
    visibility: str | None
    visibility_raw: str | None
    sky: str | None
    sky_raw: str | None
    forecast_min_c: float | None = None
    forecast_max_c: float | None = None


@dataclass(frozen=True, slots=True)
class ParkingStatus:
    """Status and live space availability for a resort car park."""

    slug: str
    name: str
    zone: str | None
    status: str | None  # open, closed, full, unknown
    status_raw: str | None
    hours: str | None
    total_spaces: int | None
    free_spaces: int | None
    has_ev_charging: bool
    ev_spaces: int | None


@dataclass(frozen=True, slots=True)
class ActivityStatus:
    """Status of a non-ski activity (Mirlo Blanco, snowshoeing, etc.)."""

    slug: str
    name: str
    is_open: bool


@dataclass(frozen=True, slots=True)
class ResortReport:
    """Parsed single snow report (either Today or Tomorrow forecast)."""

    name: str  # "Hoy" or "Previsión"
    updated_date: str | None
    updated_time: str | None
    status: str  # open, closed, forecast, partial, unknown
    status_raw: str | None
    opening_message: str | None

    snow_min_cm: int | None
    snow_max_cm: int | None
    snow_quality: str | None
    snow_quality_raw: str | None
    vertical_drop_m: int | None
    skiable_length_m: int | None
    uv_index: int | None
    zones: dict[str, ZoneSnow]

    lifts_open: int | None
    lifts_forecast: int | None
    lifts_total: int | None
    lifts: dict[str, LiftStatus]

    pistes_open: int | None
    pistes_forecast: int | None
    pistes_total: int | None
    skiable_km_open: float | None
    skiable_km_forecast: float | None
    skiable_km_total: float | None
    pistes: list[PisteStatus]
    pistes_by_difficulty: dict[str, dict[str, int]]
    pistes_by_zone: dict[str, dict[str, Any]]

    weather: dict[str, AltitudeWeather]
    avalanche_risk: int | None
    text_forecasts: list[dict[str, str | None]]

    parkings: dict[str, ParkingStatus]
    activities: dict[str, ActivityStatus]
    activities_open: int
    activities_total: int


@dataclass(frozen=True, slots=True)
class ResortSnapshot:
    """Combined Today + Tomorrow resort report snapshot."""

    today: ResortReport
    forecast: ResortReport | None
    etag: str | None = None
    fetched_at: datetime | None = None

    @property
    def active(self) -> ResortReport:
        """Return the active report matching Cetursa's official website logic.

        When Partes[0] (Hoy) is in 'Prevision' (standby_to_open) and Partes[1]
        (Previsión) is present, Cetursa displays Partes[1] as the active report.
        """
        if self.today.status == "standby_to_open" and self.forecast is not None:
            return self.forecast
        return self.today


# ---------------------------------------------------------------------------
# Skipass Busyness & Dynamic Pricing (CentroComercio)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SkipassDay:
    """Dynamic pricing and capacity availability for a single ski date."""

    day: date
    price_eur: float | None
    remaining: int | None
    remaining_pct: int | None
    occupancy_pct: int | None
    available_code: int | None
    is_available: bool
    estimated_capacity: int | None
    estimated_sold: int | None
    predicted_occupancy_pct: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize for HA sensor attributes and storage snapshots."""
        out: dict[str, Any] = {
            "date": self.day.isoformat(),
            "weekday": self.day.strftime("%a"),
            "is_weekend": self.day.weekday() >= 5,
            "price_eur": self.price_eur,
            "remaining": self.remaining,
            "remaining_pct": self.remaining_pct,
            "occupancy_pct": self.occupancy_pct,
            "is_available": self.is_available,
            "estimated_capacity": self.estimated_capacity,
            "estimated_sold": self.estimated_sold,
        }
        if self.predicted_occupancy_pct is not None:
            out["predicted_occupancy_pct"] = self.predicted_occupancy_pct
        return out


@dataclass(frozen=True, slots=True)
class PriceChange:
    """Detected dynamic price movement for an upcoming ski date."""

    day: date
    old_price_eur: float
    new_price_eur: float
    delta_eur: float
    remaining: int | None
    occupancy_pct: int | None

    def to_event_data(self) -> dict[str, Any]:
        """Return payload suitable for Home Assistant event bus."""
        return {
            "date": self.day.isoformat(),
            "old_price_eur": self.old_price_eur,
            "new_price_eur": self.new_price_eur,
            "delta_eur": self.delta_eur,
            "remaining": self.remaining,
            "occupancy_pct": self.occupancy_pct,
        }


@dataclass(frozen=True, slots=True)
class SkipassSnapshot:
    """30-day skipass pricing & busyness snapshot."""

    days: list[SkipassDay]
    lowest_price_eur: float | None
    highest_price_eur: float | None
    has_last_seats: bool
    today: SkipassDay | None
    tomorrow: SkipassDay | None
    next_saturday: SkipassDay | None
    next_sunday: SkipassDay | None
    recent_price_changes: list[PriceChange] = field(default_factory=list)
    history_tracked_days: int = 0
    history_completed_days: int = 0
    fetched_at: datetime | None = None


# ---------------------------------------------------------------------------
# DGT Traffic & Bidirectional Route Watch
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DgtEndpoint:
    """One endpoint of a linear DGT incident."""

    lat: float | None
    lon: float | None
    km: float | None
    km_raw: str | None
    municipality: str | None


@dataclass(slots=True)
class DgtIncident:
    """Parsed active situationRecord from DGT DATEX II v3.6."""

    situation_id: str | None
    record_id: str | None
    road: str
    road_name: str
    location_description: str | None
    from_end: DgtEndpoint
    to_end: DgtEndpoint
    km_min: float | None
    km_max: float | None
    km_label: str | None
    municipality: str | None
    management_type: str | None
    winter_equipment_type: str | None
    speed_management_type: str | None
    record_kind: str | None
    severity: str | None
    cause: str | None
    poor_environment_type: str | None
    vehicle_types: tuple[str, ...]
    compliance_option: str | None
    since: str | None
    unrecognized: bool
    # Route projection annotations (populated when matched to a route)
    dist_m: int | None = None
    on_route: bool = False
    pos_m: int | None = None
    route_len_m: int | None = None


@dataclass(frozen=True, slots=True)
class DisruptionGroup:
    """Clustered disruption (DGT-style same road + overlapping PK)."""

    road: str
    kind: str  # closed, chains, detour, restriction
    pk_min: float | None
    pk_max: float | None
    km_in: float | None
    min_in: int | None
    where: str | None
    off_route_m: int | None
    types: list[str]
    cause: str | None
    vehicle_types: list[str]
    record_count: int
    since: str | None

    def to_dict(self) -> dict[str, Any]:
        """Serialize for HA sensor attributes."""
        return {
            "road": self.road,
            "kind": self.kind,
            "pk_min": self.pk_min,
            "pk_max": self.pk_max,
            "km_in": self.km_in,
            "min_in": self.min_in,
            "where": self.where,
            "off_route_m": self.off_route_m,
            "types": self.types,
            "cause": self.cause,
            "vehicle_types": self.vehicle_types,
            "record_count": self.record_count,
            "since": self.since,
        }


@dataclass(frozen=True, slots=True)
class RoadAssessment:
    """Driving verdict for a corridor (A-395) or directional route."""

    name: str
    status: str  # open, chains, restricted, closed, unknown
    is_closed: bool
    chains_required: bool
    winter_level: str  # none, green, yellow, red, black
    detour_available: bool
    verify: bool
    summary: str
    incident_count: int
    feed_time: str | None
    disruptions: list[DisruptionGroup]
    near_route: list[DisruptionGroup] = field(default_factory=list)
    upper_pass_closed: bool = False
    upper_pass_disruptions: list[DisruptionGroup] = field(default_factory=list)
    eta_min: int | None = None
    static_eta_min: int | None = None
    traffic_delay_min: int | None = None
    distance_km: float | None = None
    route_description: str | None = None
    route_warnings: list[str] = field(default_factory=list)
    route_generated_at: str | None = None


@dataclass(frozen=True, slots=True)
class RoutePolyline:
    """Cached Google Routes v2 polyline + traffic-aware ETA for one direction."""

    origin_name: str
    dest_name: str
    coords: list[tuple[float, float]]  # (lon, lat)
    duration_s: int | None
    distance_m: int | None
    generated_at: str
    static_duration_s: int | None = None
    description: str | None = None
    warnings: tuple[str, ...] = ()
    source: str = "google-routes-v2-traffic-aware"

    def to_dict(self) -> dict[str, Any]:
        """Serialize for HA storage."""
        return {
            "origin_name": self.origin_name,
            "dest_name": self.dest_name,
            "coords": [[lon, lat] for lon, lat in self.coords],
            "duration_s": self.duration_s,
            "static_duration_s": self.static_duration_s,
            "distance_m": self.distance_m,
            "description": self.description,
            "warnings": list(self.warnings),
            "generated_at": self.generated_at,
            "source": self.source,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RoutePolyline:
        """Deserialize from HA storage."""
        raw_warnings = data.get("warnings") or []
        return cls(
            origin_name=str(data.get("origin_name", "")),
            dest_name=str(data.get("dest_name", "")),
            coords=[(float(c[0]), float(c[1])) for c in data.get("coords", [])],
            duration_s=int(data["duration_s"]) if data.get("duration_s") is not None else None,
            static_duration_s=(
                int(data["static_duration_s"])
                if data.get("static_duration_s") is not None
                else None
            ),
            distance_m=int(data["distance_m"]) if data.get("distance_m") is not None else None,
            description=str(data["description"]) if data.get("description") else None,
            warnings=tuple(str(w) for w in raw_warnings if w),
            generated_at=str(data.get("generated_at", "")),
            source=str(data.get("source", "unknown")),
        )


@dataclass(frozen=True, slots=True)
class RoutePair:
    """Cached route polylines for one or both directions (Origin <-> Destination)."""

    to_resort: RoutePolyline | None = None
    from_resort: RoutePolyline | None = None


@dataclass(frozen=True, slots=True)
class TrafficSnapshot:
    """Complete DGT traffic snapshot: A-395 corridor + optional bidirectional routes."""

    feed_time: str | None
    a395: RoadAssessment
    route_to_resort: RoadAssessment | None = None
    route_from_resort: RoadAssessment | None = None
    fetched_at: datetime | None = None


# ---------------------------------------------------------------------------
# Multi-Altitude Weather & Snowfall Forecast (Open-Meteo)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HourlyForecastPoint:
    """Single hourly point from Open-Meteo."""

    time: str
    temperature_c: float | None
    precipitation_mm: float | None
    snowfall_cm: float | None
    snow_depth_m: float | None
    weather_code: int | None
    condition: str | None
    wind_speed_kmh: float | None
    wind_gusts_kmh: float | None
    wind_direction_deg: float | None
    freezing_level_m: float | None
    precipitation_probability: int | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "datetime": self.time,
            "temperature": self.temperature_c,
            "precipitation": self.precipitation_mm,
            "snowfall_cm": self.snowfall_cm,
            "condition": self.condition,
            "wind_speed": self.wind_speed_kmh,
            "wind_gust_speed": self.wind_gusts_kmh,
            "wind_bearing": self.wind_direction_deg,
            "freezing_level_m": self.freezing_level_m,
            "precipitation_probability": self.precipitation_probability,
        }


@dataclass(frozen=True, slots=True)
class DailyForecastPoint:
    """Single daily summary from Open-Meteo."""

    day: str
    weather_code: int | None
    condition: str | None
    temp_max_c: float | None
    temp_min_c: float | None
    precipitation_mm: float | None
    snowfall_cm: float | None
    precipitation_probability_max: int | None
    wind_speed_max_kmh: float | None
    wind_gusts_max_kmh: float | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "datetime": self.day,
            "condition": self.condition,
            "native_temperature": self.temp_max_c,
            "native_templow": self.temp_min_c,
            "native_precipitation": self.precipitation_mm,
            "snowfall_cm": self.snowfall_cm,
            "precipitation_probability": self.precipitation_probability_max,
            "native_wind_speed": self.wind_speed_max_kmh,
            "native_wind_gust_speed": self.wind_gusts_max_kmh,
        }


@dataclass(frozen=True, slots=True)
class AltitudeForecast:
    """Open-Meteo forecast for one altitude band."""

    slug: str  # pradollano, borreguiles, veleta
    name: str
    elevation_m: int
    temperature_c: float | None
    apparent_temperature_c: float | None
    weather_code: int | None
    condition: str | None
    wind_speed_kmh: float | None
    wind_gusts_kmh: float | None
    wind_direction_deg: float | None
    cloud_cover_pct: int | None
    current_snowfall_cm: float | None
    freezing_level_m: float | None
    snowfall_24h_cm: float
    snowfall_72h_cm: float
    snowfall_7d_cm: float
    max_gust_24h_kmh: float | None
    hourly: list[HourlyForecastPoint]
    daily: list[DailyForecastPoint]


@dataclass(frozen=True, slots=True)
class ForecastSnapshot:
    """Batched 3-altitude Open-Meteo snapshot."""

    altitudes: dict[str, AltitudeForecast]
    fetched_at: datetime | None = None
