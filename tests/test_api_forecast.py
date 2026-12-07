"""Unit and fixture tests for multi-altitude Open-Meteo forecast client."""

from __future__ import annotations

import json
from pathlib import Path
from typing import cast

import aiohttp
import pytest

from custom_components.hans.api.forecast import (
    ForecastApiError,
    ForecastClient,
    parse_open_meteo,
    wmo_to_condition,
)
from custom_components.hans.const import OPEN_METEO_URL
from tests.helpers import FakeResponse, FakeSession

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "open_meteo.json"


def _load_fixture() -> list[dict]:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def test_parse_live_open_meteo_three_altitudes() -> None:
    snap = parse_open_meteo(_load_fixture())
    assert set(snap.altitudes.keys()) == {"pradollano", "borreguiles", "veleta"}

    prad = snap.altitudes["pradollano"]
    borr = snap.altitudes["borreguiles"]
    vel = snap.altitudes["veleta"]

    assert prad.elevation_m == 2100
    assert borr.elevation_m == 2650
    assert vel.elevation_m == 3300

    assert prad.temperature_c is not None
    assert vel.temperature_c is not None
    # Higher altitude should generally be colder in standard atmosphere
    assert vel.temperature_c <= prad.temperature_c + 2.0

    assert len(borr.hourly) == 168
    assert len(borr.daily) == 7
    assert borr.snowfall_24h_cm >= 0.0
    assert borr.snowfall_72h_cm >= borr.snowfall_24h_cm
    assert borr.snowfall_7d_cm >= borr.snowfall_72h_cm
    assert borr.freezing_level_m is not None
    assert borr.max_gust_24h_kmh is not None


def test_wmo_mapping() -> None:
    assert wmo_to_condition(0) == "sunny"
    assert wmo_to_condition(73) == "snowy"
    assert wmo_to_condition(45) == "fog"
    assert wmo_to_condition(None) is None


@pytest.mark.asyncio
async def test_forecast_client_success_and_error() -> None:
    payload = _load_fixture()
    session = FakeSession()
    session.add("GET", OPEN_METEO_URL, FakeResponse(status=200, payload=payload))
    session.add("GET", OPEN_METEO_URL, FakeResponse(status=500))

    client = ForecastClient(cast(aiohttp.ClientSession, session))
    snap = await client.fetch()
    assert "borreguiles" in snap.altitudes

    with pytest.raises(ForecastApiError):
        await client.fetch()
