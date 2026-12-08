"""Shared fixtures for Home Assistant integration tests."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from custom_components.hans.api.dgt import parse_dgt_xml
from custom_components.hans.api.forecast import parse_open_meteo
from custom_components.hans.api.models import (
    DgtIncident,
    ForecastSnapshot,
    ResortSnapshot,
    RoutePolyline,
    SkipassSnapshot,
)
from custom_components.hans.api.resort import parse_resort_payload
from custom_components.hans.api.skipass import parse_skipass_table

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Enable loading custom_components/hans in every HA test."""
    return None


@pytest.fixture
def resort_snapshot() -> ResortSnapshot:
    raw = json.loads((FIXTURES_DIR / "parte_previsiones.json").read_text(encoding="utf-8"))
    return parse_resort_payload(raw, etag='"test-etag"')


@pytest.fixture
def skipass_snapshot() -> SkipassSnapshot:
    raw = json.loads((FIXTURES_DIR / "skipass_table.json").read_text(encoding="utf-8"))
    return parse_skipass_table(raw, today=date(2026, 12, 7))


@pytest.fixture
def dgt_parsed() -> tuple[str | None, list[DgtIncident]]:
    return parse_dgt_xml((FIXTURES_DIR / "dgt_sample.xml").read_bytes())


@pytest.fixture
def forecast_snapshot() -> ForecastSnapshot:
    raw = json.loads((FIXTURES_DIR / "open_meteo.json").read_text(encoding="utf-8"))
    return parse_open_meteo(raw)


@pytest.fixture
def sample_route_to() -> RoutePolyline:
    return RoutePolyline(
        origin_name="Malaga",
        dest_name="Pradollano",
        coords=[(-4.4991, 36.6749), (-3.5986, 37.1773), (-3.3973, 37.0977)],
        duration_s=8400,
        static_duration_s=7500,
        distance_m=172500,
        description="A-92 and A-44",
        warnings=("This route has tolls.",),
        generated_at="2026-12-07T06:00:00+00:00",
    )


@pytest.fixture
def sample_route_from() -> RoutePolyline:
    return RoutePolyline(
        origin_name="Pradollano",
        dest_name="Malaga",
        coords=[(-3.3973, 37.0977), (-3.5986, 37.1773), (-4.4991, 36.6749)],
        duration_s=8100,
        static_duration_s=8100,
        distance_m=172100,
        description="A-44 and A-92",
        warnings=(),
        generated_at="2026-12-07T06:00:00+00:00",
    )
