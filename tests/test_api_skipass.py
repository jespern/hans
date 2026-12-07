"""Unit and fixture tests for CentroComercio skipass busyness & pricing client."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import cast

import aiohttp
import pytest

from custom_components.hans.api.skipass import (
    SkipassApiError,
    SkipassClient,
    detect_price_changes,
    estimate_capacity_and_sold,
    parse_skipass_table,
)
from custom_components.hans.const import SHOP_BASE_URL
from tests.helpers import FakeResponse, FakeSession

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "skipass_table.json"


def _load_fixture() -> dict:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def test_parse_live_30d_skipass_fixture() -> None:
    snap = parse_skipass_table(_load_fixture(), today=date(2026, 12, 7))
    assert len(snap.days) == 30
    assert snap.lowest_price_eur == 43.0
    assert snap.highest_price_eur is not None and snap.highest_price_eur >= 64.12

    assert snap.today is not None
    assert snap.today.day == date(2026, 12, 7)
    assert snap.today.price_eur == 43.0
    assert snap.today.remaining == 7289
    assert snap.today.remaining_pct == 91
    assert snap.today.occupancy_pct == 9
    assert snap.today.is_available is True
    assert snap.today.estimated_capacity is not None
    assert 7900 <= snap.today.estimated_capacity <= 8050
    assert snap.today.estimated_sold is not None and snap.today.estimated_sold > 600

    assert snap.tomorrow is not None
    assert snap.tomorrow.day == date(2026, 12, 8)

    assert snap.next_saturday is not None
    assert snap.next_saturday.day == date(2026, 12, 12)
    assert snap.next_saturday.price_eur == 59.17

    assert snap.next_sunday is not None
    assert snap.next_sunday.day == date(2026, 12, 13)
    assert snap.next_sunday.price_eur == 59.17


def test_parse_double_encoded_json_string() -> None:
    raw_str = json.dumps(_load_fixture())
    snap = parse_skipass_table(raw_str, today=date(2026, 12, 7))
    assert len(snap.days) == 30
    assert snap.today is not None and snap.today.price_eur == 43.0


def test_estimate_capacity_conservative_bounds() -> None:
    assert estimate_capacity_and_sold(8000, 100) == (None, None)
    assert estimate_capacity_and_sold(0, 0) == (None, None)
    assert estimate_capacity_and_sold(None, 91) == (None, None)
    cap, sold = estimate_capacity_and_sold(7289, 91)
    assert cap is not None and sold is not None
    assert cap - sold == 7289


def test_detect_price_changes() -> None:
    snap = parse_skipass_table(_load_fixture(), today=date(2026, 12, 7))
    prev = {
        "2026-12-07": 43.0,  # unchanged
        "2026-12-12": 55.0,  # increased to 59.17 (+4.17)
        "2026-12-19": 68.0,  # dropped to 64.12 (-3.88)
    }
    changes = detect_price_changes(prev, snap.days)
    assert len(changes) == 2
    by_day = {c.day.isoformat(): c for c in changes}
    assert by_day["2026-12-12"].delta_eur == 4.17
    assert by_day["2026-12-19"].delta_eur == -3.88
    assert by_day["2026-12-12"].to_event_data()["new_price_eur"] == 59.17


@pytest.mark.asyncio
async def test_skipass_client_discovers_and_self_heals_on_error() -> None:
    table = _load_fixture()
    url_info = {
        "relatedLite": {
            "EntityType": "Product",
            "id": "prod-1",
            "model": "Forfait 1 día",
        }
    }
    prod_model = {
        "productPriceCalculatorDefinition": {
            "productPriceCalculatorFilters": {
                "showNumDays": True,
                "minDays": 1,
                "maxDays": 7,
                "beneficiaryTypes": [
                    {
                        "element": {
                            "beneficiaryType": {
                                "EntityType": "BeneficiaryType",
                                "id": "adult-1",
                                "model": "Adulto (16-64)",
                            },
                            "alwaysVisible": True,
                            "default": True,
                        }
                    }
                ],
            }
        }
    }

    session = FakeSession()
    session.add("POST", f"{SHOP_BASE_URL}/api/bhps/getRegisteredCompleteUrl", FakeResponse(payload=url_info))
    session.add("POST", f"{SHOP_BASE_URL}/api/becat/fetchCatalogProductModel", FakeResponse(payload=prod_model))
    session.add("POST", f"{SHOP_BASE_URL}/api/becarttable/fetchTasksTableData", FakeResponse(status=500))

    session.add("POST", f"{SHOP_BASE_URL}/api/bhps/getRegisteredCompleteUrl", FakeResponse(payload=url_info))
    session.add("POST", f"{SHOP_BASE_URL}/api/becat/fetchCatalogProductModel", FakeResponse(payload=prod_model))
    session.add("POST", f"{SHOP_BASE_URL}/api/becarttable/fetchTasksTableData", FakeResponse(payload=json.dumps(table)))

    client = SkipassClient(cast(aiohttp.ClientSession, session))
    snap = await client.fetch(today=date(2026, 12, 7))
    assert snap.today is not None
    assert snap.today.price_eur == 43.0


@pytest.mark.asyncio
async def test_skipass_client_raises_after_retry_exhausted() -> None:
    session = FakeSession()
    session.add("POST", f"{SHOP_BASE_URL}/api/bhps/getRegisteredCompleteUrl", FakeResponse(status=503))
    client = SkipassClient(cast(aiohttp.ClientSession, session))
    with pytest.raises(SkipassApiError):
        await client.fetch(today=date(2026, 12, 7))
