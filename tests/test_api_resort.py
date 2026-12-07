"""Unit and fixture contract tests for the Cetursa resort snow report client."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import cast

import aiohttp
import pytest

from custom_components.hans.api.resort import (
    ResortApiError,
    ResortClient,
    parse_resort_payload,
)
from custom_components.hans.const import RESORT_REPORT_URL
from tests.helpers import FakeResponse, FakeSession

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "parte_previsiones.json"


def _load_fixture() -> dict:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def test_parse_live_fixture_today_and_forecast() -> None:
    snap = parse_resort_payload(_load_fixture(), etag='"abc"')
    assert snap.etag == '"abc"'
    assert snap.today.name == "Hoy"
    assert snap.today.status == "standby_to_open"
    assert snap.today.snow_min_cm == 20
    assert snap.today.snow_max_cm == 40
    assert snap.today.snow_quality == "powder"
    assert snap.today.uv_index == 1

    # Total lifts uses actual element count (23), not stale XML @abiertos (21)
    assert snap.today.lifts_open == 0
    assert snap.today.lifts_total == 23
    assert len(snap.today.lifts) == 23
    assert snap.today.lifts["tcalandalus"].name == "Tc. Al-Andalus"
    assert snap.today.lifts["tcalandalus"].lift_type == "gondola"
    assert snap.today.lifts["tcalandalus"].is_open is False
    assert snap.today.lifts["tcalandalus"].status == "closed"

    # Pistes & distances ("0 m" -> 0.0, " m" -> None, "112.54" -> 112.54)
    assert snap.today.pistes_open == 0
    assert snap.today.pistes_total == 139
    assert snap.today.skiable_km_open == 0.0
    assert snap.today.skiable_km_forecast is None
    assert snap.today.skiable_km_total == 112.54
    assert len(snap.today.pistes) >= 139
    assert "red" in snap.today.pistes_by_difficulty
    assert "snowpark" in snap.today.pistes_by_difficulty

    # Per-zone snow (Borreguiles 20-40 powder; Veleta closed)
    assert snap.today.zones["borreguiles"].depth_min_cm == 20
    assert snap.today.zones["borreguiles"].depth_max_cm == 40
    assert snap.today.zones["borreguiles"].is_closed is False
    assert snap.today.zones["veleta"].is_closed is True
    assert snap.today.zones["veleta"].depth_min_cm is None

    # 3-altitude live weather + avalanche risk
    assert snap.today.weather["veleta"].temperature_c == -5.0
    assert snap.today.weather["borreguiles"].temperature_c == -2.0
    assert snap.today.weather["borreguiles"].wind_kmh == 10.0
    assert snap.today.weather["borreguiles"].wind_direction == "N"
    assert snap.today.weather["borreguiles"].sky == "snowing"
    assert snap.today.weather["pradollano"].temperature_c == 0.0
    assert snap.today.avalanche_risk == 0
    assert len(snap.today.text_forecasts) == 4

    # Parkings (Plaza Andalucía)
    plaza = snap.today.parkings["parkingsubterraneo"]
    assert plaza.total_spaces == 2500
    assert plaza.free_spaces == 20
    assert plaza.has_ev_charging is True
    assert plaza.ev_spaces == 43

    # Regression: Partes[1] (Previsión) is promoted to active when Hoy is standby_to_open,
    # matching Cetursa's official website (7/23 lifts, 6/139 pistes, 4 km, 4/13 activities)
    assert snap.forecast is not None
    assert snap.active is snap.forecast
    assert snap.active.updated_time == "17:10:02"
    assert snap.active.lifts_forecast == 7
    assert snap.active.lifts_total == 23
    assert sum(1 for lf in snap.active.lifts.values() if lf.status == "forecast") == 7
    assert snap.active.lifts["tcalandalus"].status == "forecast"
    assert snap.active.lifts["tcalandalus"].is_open is False
    assert snap.active.pistes_open == 6
    assert snap.active.pistes_forecast == 6
    assert snap.active.skiable_km_open == 3.7
    assert snap.active.skiable_km_forecast == 4.0
    assert snap.active.activities_open == 4
    assert snap.active.activities_total == 13
    perdiz = next(p for p in snap.active.pistes if p.name == "Perdiz")
    assert perdiz.status == "partial" and perdiz.is_open is True


def test_parse_partenieve2025_fallback() -> None:
    data = _load_fixture()
    data["Partes"][0]["Parte"]["partenieve2025"] = data["Partes"][0]["Parte"].pop("partenieve")
    snap = parse_resort_payload(data)
    assert snap.today.snow_min_cm == 20
    assert len(snap.today.lifts) == 23


def test_missing_values_stay_none_not_zero() -> None:
    data = copy.deepcopy(_load_fixture())
    pn = data["Partes"][0]["Parte"]["partenieve"]
    pn["nieve"]["espesorminimo"] = "   "
    pn["meteorologia"]["paginas"]["pagina"][0]["temperaturaveleta"] = ""
    pn["meteorologia"]["paginas"]["pagina"][2]["riesgoavalancha"] = ""
    snap = parse_resort_payload(data)
    assert snap.today.snow_min_cm is None
    assert snap.today.weather["veleta"].temperature_c is None
    assert snap.today.avalanche_risk is None


@pytest.mark.asyncio
async def test_resort_client_etag_304() -> None:
    payload = _load_fixture()
    session = FakeSession()
    session.add("GET", RESORT_REPORT_URL, FakeResponse(status=200, payload=payload, headers={"ETag": '"v1"'}))
    session.add("GET", RESORT_REPORT_URL, FakeResponse(status=304))

    client = ResortClient(cast(aiohttp.ClientSession, session))
    first = await client.fetch()
    assert first is not None
    assert client.etag == '"v1"'

    second = await client.fetch()
    assert second is None
    assert client.etag == '"v1"'
    assert session.calls[1][2]["headers"]["If-None-Match"] == '"v1"'


@pytest.mark.asyncio
async def test_resort_client_http_error() -> None:
    session = FakeSession()
    session.add("GET", RESORT_REPORT_URL, FakeResponse(status=503))
    client = ResortClient(cast(aiohttp.ClientSession, session))
    with pytest.raises(ResortApiError):
        await client.fetch()
