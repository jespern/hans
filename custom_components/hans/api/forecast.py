"""Async client and pure parser for multi-altitude Open-Meteo snow forecasts."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import aiohttp

from ..const import (
    BORREGUILES_COORDS,
    OPEN_METEO_URL,
    PRADOLLANO_COORDS,
    USER_AGENT,
    VELETA_COORDS,
)
from .models import (
    AltitudeForecast,
    DailyForecastPoint,
    ForecastSnapshot,
    HourlyForecastPoint,
)


class ForecastApiError(Exception):
    """Raised when Open-Meteo fails or returns unexpected data."""


ALTITUDE_SPECS: tuple[tuple[str, str, int, tuple[float, float]], ...] = (
    ("pradollano", "Pradollano", 2100, PRADOLLANO_COORDS),
    ("borreguiles", "Borreguiles", 2650, BORREGUILES_COORDS),
    ("veleta", "Veleta", 3300, VELETA_COORDS),
)

# WMO Weather interpretation codes -> Home Assistant standard weather conditions
WMO_TO_HA_CONDITION: dict[int, str] = {
    0: "sunny",
    1: "partlycloudy",
    2: "partlycloudy",
    3: "cloudy",
    45: "fog",
    48: "fog",
    51: "rainy",
    53: "rainy",
    55: "rainy",
    56: "snowy-rainy",
    57: "snowy-rainy",
    61: "rainy",
    63: "rainy",
    65: "pouring",
    66: "snowy-rainy",
    67: "snowy-rainy",
    71: "snowy",
    73: "snowy",
    75: "snowy",
    77: "snowy",
    80: "rainy",
    81: "rainy",
    82: "pouring",
    85: "snowy",
    86: "snowy",
    95: "lightning-rainy",
    96: "hail",
    99: "hail",
}


def wmo_to_condition(code: int | None) -> str | None:
    """Convert WMO code to Home Assistant weather condition string."""
    if code is None:
        return None
    return WMO_TO_HA_CONDITION.get(code, "cloudy")


def _get_at(seq: list[Any] | None, idx: int) -> Any:
    if not seq or idx < 0 or idx >= len(seq):
        return None
    return seq[idx]


def _f(val: Any) -> float | None:
    if val is None:
        return None
    return float(val)


def _i(val: Any) -> int | None:
    if val is None:
        return None
    return round(float(val))


def _parse_single_altitude(
    slug: str, name: str, elevation_m: int, item: dict[str, Any]
) -> AltitudeForecast:
    cur = item.get("current") or {}
    hourly_raw = item.get("hourly") or {}
    daily_raw = item.get("daily") or {}

    h_times: list[str] = hourly_raw.get("time") or []
    hourly: list[HourlyForecastPoint] = []
    for idx, ts in enumerate(h_times):
        wcode = _i(_get_at(hourly_raw.get("weather_code"), idx))
        hourly.append(
            HourlyForecastPoint(
                time=str(ts),
                temperature_c=_f(_get_at(hourly_raw.get("temperature_2m"), idx)),
                precipitation_mm=_f(_get_at(hourly_raw.get("precipitation"), idx)),
                snowfall_cm=_f(_get_at(hourly_raw.get("snowfall"), idx)),
                snow_depth_m=_f(_get_at(hourly_raw.get("snow_depth"), idx)),
                weather_code=wcode,
                condition=wmo_to_condition(wcode),
                wind_speed_kmh=_f(_get_at(hourly_raw.get("wind_speed_10m"), idx)),
                wind_gusts_kmh=_f(_get_at(hourly_raw.get("wind_gusts_10m"), idx)),
                wind_direction_deg=_f(_get_at(hourly_raw.get("wind_direction_10m"), idx)),
                freezing_level_m=_f(_get_at(hourly_raw.get("freezing_level_height"), idx)),
                precipitation_probability=_i(
                    _get_at(hourly_raw.get("precipitation_probability"), idx)
                ),
            )
        )

    d_times: list[str] = daily_raw.get("time") or []
    daily: list[DailyForecastPoint] = []
    for idx, day_str in enumerate(d_times):
        wcode = _i(_get_at(daily_raw.get("weather_code"), idx))
        daily.append(
            DailyForecastPoint(
                day=str(day_str),
                weather_code=wcode,
                condition=wmo_to_condition(wcode),
                temp_max_c=_f(_get_at(daily_raw.get("temperature_2m_max"), idx)),
                temp_min_c=_f(_get_at(daily_raw.get("temperature_2m_min"), idx)),
                precipitation_mm=_f(_get_at(daily_raw.get("precipitation_sum"), idx)),
                snowfall_cm=_f(_get_at(daily_raw.get("snowfall_sum"), idx)),
                precipitation_probability_max=_i(
                    _get_at(daily_raw.get("precipitation_probability_max"), idx)
                ),
                wind_speed_max_kmh=_f(_get_at(daily_raw.get("wind_speed_10m_max"), idx)),
                wind_gusts_max_kmh=_f(_get_at(daily_raw.get("wind_gusts_10m_max"), idx)),
            )
        )

    # Locate the hourly slice starting at the current observation hour
    cur_time = str(cur.get("time") or "")
    cur_hour_prefix = cur_time[:13]  # "YYYY-MM-DDTHH"
    start_idx = 0
    if cur_hour_prefix:
        for i, pt in enumerate(hourly):
            if pt.time[:13] >= cur_hour_prefix:
                start_idx = i
                break

    window_24 = hourly[start_idx : start_idx + 24]
    window_72 = hourly[start_idx : start_idx + 72]
    window_7d = hourly[start_idx : start_idx + 168]

    snow_24 = round(sum(pt.snowfall_cm or 0.0 for pt in window_24), 1)
    snow_72 = round(sum(pt.snowfall_cm or 0.0 for pt in window_72), 1)
    snow_7d = round(sum(pt.snowfall_cm or 0.0 for pt in window_7d), 1)

    gusts_24 = [pt.wind_gusts_kmh for pt in window_24 if pt.wind_gusts_kmh is not None]
    max_gust_24 = round(max(gusts_24), 1) if gusts_24 else None

    freezing_now = hourly[start_idx].freezing_level_m if start_idx < len(hourly) else None
    cur_wcode = _i(cur.get("weather_code"))

    return AltitudeForecast(
        slug=slug,
        name=name,
        elevation_m=elevation_m,
        temperature_c=_f(cur.get("temperature_2m")),
        apparent_temperature_c=_f(cur.get("apparent_temperature")),
        weather_code=cur_wcode,
        condition=wmo_to_condition(cur_wcode),
        wind_speed_kmh=_f(cur.get("wind_speed_10m")),
        wind_gusts_kmh=_f(cur.get("wind_gusts_10m")),
        wind_direction_deg=_f(cur.get("wind_direction_10m")),
        cloud_cover_pct=_i(cur.get("cloud_cover")),
        current_snowfall_cm=_f(cur.get("snowfall")),
        freezing_level_m=round(freezing_now) if freezing_now is not None else None,
        snowfall_24h_cm=snow_24,
        snowfall_72h_cm=snow_72,
        snowfall_7d_cm=snow_7d,
        max_gust_24h_kmh=max_gust_24,
        hourly=hourly,
        daily=daily,
    )


def parse_open_meteo(payload: list[dict[str, Any]] | dict[str, Any]) -> ForecastSnapshot:
    """Parse Open-Meteo batched 3-location response into a ForecastSnapshot."""
    items = [payload] if isinstance(payload, dict) else payload
    if not isinstance(items, list) or len(items) != len(ALTITUDE_SPECS):
        raise ForecastApiError(
            f"Expected {len(ALTITUDE_SPECS)} Open-Meteo altitude entries, got {len(items) if isinstance(items, list) else type(items)}"
        )

    altitudes: dict[str, AltitudeForecast] = {}
    for (slug, name, elev, _coords), item in zip(ALTITUDE_SPECS, items, strict=True):
        if not isinstance(item, dict):
            raise ForecastApiError(f"Invalid Open-Meteo entry for {slug}")
        altitudes[slug] = _parse_single_altitude(slug, name, elev, item)

    return ForecastSnapshot(altitudes=altitudes, fetched_at=datetime.now(UTC))


class ForecastClient:
    """Async Open-Meteo client fetching all 3 Sierra Nevada altitudes in 1 call."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        url: str = OPEN_METEO_URL,
    ) -> None:
        self._session = session
        self._url = url

    async def fetch(self) -> ForecastSnapshot:
        """Fetch batched multi-altitude forecast from Open-Meteo."""
        params = {
            "latitude": ",".join(str(c[0]) for _, _, _, c in ALTITUDE_SPECS),
            "longitude": ",".join(str(c[1]) for _, _, _, c in ALTITUDE_SPECS),
            "elevation": ",".join(str(e) for _, _, e, _ in ALTITUDE_SPECS),
            "current": (
                "temperature_2m,apparent_temperature,weather_code,"
                "wind_speed_10m,wind_gusts_10m,wind_direction_10m,"
                "snowfall,precipitation,cloud_cover"
            ),
            "hourly": (
                "temperature_2m,precipitation,snowfall,snow_depth,weather_code,"
                "wind_speed_10m,wind_gusts_10m,wind_direction_10m,"
                "freezing_level_height,precipitation_probability"
            ),
            "daily": (
                "weather_code,temperature_2m_max,temperature_2m_min,"
                "precipitation_sum,snowfall_sum,precipitation_probability_max,"
                "wind_speed_10m_max,wind_gusts_10m_max"
            ),
            "timezone": "Europe/Madrid",
            "forecast_days": "7",
        }
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        try:
            async with self._session.get(
                self._url,
                params=params,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status != 200:
                    raise ForecastApiError(f"Open-Meteo returned HTTP {resp.status}")
                data = await resp.json()
        except ForecastApiError:
            raise
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise ForecastApiError(f"Failed fetching Open-Meteo forecast: {err}") from err

        return parse_open_meteo(data)
