"""Unit, fixture, and parity tests for DGT DATEX II parser, winter classifier, and route geometry."""

from __future__ import annotations

import re
from pathlib import Path
from typing import cast

import aiohttp
import pytest

from custom_components.hans.api.dgt import (
    DgtClient,
    GoogleRoutesClient,
    annotate_route,
    assess_a395,
    assess_route,
    derive_assessment,
    group_disruptions,
    parse_dgt_xml,
)
from custom_components.hans.api.geometry import decode_polyline, project_route
from custom_components.hans.api.models import RoutePolyline
from custom_components.hans.const import DGT_DATEX2_URL, GOOGLE_ROUTES_URL
from tests.helpers import FakeResponse, FakeSession

DGT_FIXTURE = Path(__file__).parent / "fixtures" / "dgt_sample.xml"


def _rec(
    road: str,
    mtype: str | None,
    *,
    active: bool = True,
    kind: str = "RoadOrCarriagewayOrLaneManagement",
    km: str = "24.5",
    from_km: str | None = None,
    muni: str = "Monachil",
    sev: str = "high",
    cause: str = "roadMaintenance",
    poor_env: str | None = None,
    winter_type: str | None = None,
    vehicle_type: str | None = None,
    flat: str = "37.0958",
    flon: str = "-3.3958",
    tlat: str = "37.1002",
    tlon: str = "-3.4015",
) -> str:
    status = "active" if active else "inactive"
    fkm = from_km or km
    mtype_el = (
        f"<roadOrCarriagewayOrLaneManagementType>{mtype}</roadOrCarriagewayOrLaneManagementType>"
        if mtype
        else ""
    )
    wtype_el = (
        f"<winterEquipmentManagementType>{winter_type}</winterEquipmentManagementType>"
        if winter_type
        else ""
    )
    penv_el = (
        f"<detailedCauseType><poorEnvironmentType>{poor_env}</poorEnvironmentType></detailedCauseType>"
        if poor_env
        else ""
    )
    veh_el = (
        f"<forVehiclesWithCharacteristicsOf><vehicleType>{vehicle_type}</vehicleType></forVehiclesWithCharacteristicsOf>"
        if vehicle_type
        else ""
    )
    return f"""
    <situationRecord type="{kind}">
      <severity>{sev}</severity>
      <validity><validityStatus>{status}</validityStatus>
        <validityTimeSpecification><overallStartTime>2026-01-10T08:00:00+01:00</overallStartTime></validityTimeSpecification>
      </validity>
      <cause><causeType>{cause}</causeType>{penv_el}</cause>
      <locationReference>
        <supplementaryPositionalDescription><roadInformation><roadName>{road}</roadName></roadInformation></supplementaryPositionalDescription>
        <tpegLinearLocation>
          <from><pointCoordinates><latitude>{flat}</latitude><longitude>{flon}</longitude></pointCoordinates>
            <extendedTpegNonJunctionPoint><kilometerPoint>{fkm}</kilometerPoint><municipality>{muni}</municipality><province>Granada</province></extendedTpegNonJunctionPoint>
          </from>
          <to><pointCoordinates><latitude>{tlat}</latitude><longitude>{tlon}</longitude></pointCoordinates>
            <extendedTpegNonJunctionPoint><kilometerPoint>{km}</kilometerPoint><municipality>{muni}</municipality><province>Granada</province></extendedTpegNonJunctionPoint>
          </to>
        </tpegLinearLocation>
      </locationReference>
      {veh_el}
      {mtype_el}
      {wtype_el}
    </situationRecord>"""


def _feed(*records: str, sit_per_record: bool = True) -> bytes:
    if sit_per_record:
        body = "".join(f"<situation>{r}</situation>" for r in records)
    else:
        body = f"<situation>{''.join(records)}</situation>"
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f"<payload><publicationTime>2026-01-10T09:00:00+01:00</publicationTime>{body}</payload>"
    ).encode()


def test_real_dgt_fixture_a395_upper_pass_does_not_false_alarm_pradollano() -> None:
    """Real Dec 7 2026 feed: A-395 PK 36.0-38.54 is above Pradollano (PK 32.5)."""
    feed_time, hits = parse_dgt_xml(DGT_FIXTURE.read_bytes())
    assert feed_time is not None
    a395 = assess_a395(feed_time, hits)

    assert a395.status == "open"
    assert a395.is_closed is False
    assert a395.upper_pass_closed is True
    assert len(a395.upper_pass_disruptions) == 1
    assert a395.upper_pass_disruptions[0].pk_min == 36.0
    assert a395.upper_pass_disruptions[0].pk_max == 38.54


def test_real_dgt_fixture_winter_chains_and_heavy_vehicle_ban() -> None:
    """Real Dec 7 2026 feed: A-337 has mandatory chains (Red) + heavy/bus ban, NOT car closure."""
    feed_time, hits = parse_dgt_xml(DGT_FIXTURE.read_bytes())
    a337_hits = [h for h in hits if h.road_name == "A-337"]
    assert len(a337_hits) == 5

    res = derive_assessment("A-337", feed_time, a337_hits)
    assert res.status == "chains"
    assert res.chains_required is True
    assert res.is_closed is False
    assert res.winter_level == "red"
    assert res.verify is False


@pytest.mark.parametrize(
    ("xml_bytes", "exp_status", "exp_closed", "exp_count", "exp_verify", "exp_detour"),
    [
        (_feed(), "open", False, 0, False, False),
        (_feed(_rec("A-395", "roadClosed", active=False)), "open", False, 0, False, False),
        (_feed(_rec("A-44", "roadClosed")), "open", False, 0, False, False),
        (_feed(_rec("A-395", "narrowLanes")), "restricted", False, 1, False, False),
        (_feed(_rec("A-395", "lanesDeviated")), "restricted", False, 1, False, True),
        (_feed(_rec("A-395", "roadClosed")), "closed", True, 1, True, False),
        (_feed(_rec("A-395", "carriagewayClosures")), "closed", True, 1, True, False),
        (
            _feed(_rec("A-395", None, kind="RoadConditions")),
            "restricted",
            False,
            1,
            True,
            False,
        ),
        (_feed(_rec("A 395", "narrowLanes")), "restricted", False, 1, False, False),
        (
            _feed(_rec("A-395", "narrowLanes"), _rec("A-395", "roadClosed"), sit_per_record=False),
            "closed",
            True,
            2,
            True,
            False,
        ),
        (
            _feed(
                _rec("A-395", "lanesDeviated", km="0.0", cause="infrastructureDamageObstruction"),
                _rec("A-395", "carriagewayClosures", km="0.68", cause="infrastructureDamageObstruction"),
            ),
            "closed",
            True,
            2,
            False,
            True,
        ),
    ],
)
def test_a395_classifier_cases(
    xml_bytes: bytes,
    exp_status: str,
    exp_closed: bool,
    exp_count: int,
    exp_verify: bool,
    exp_detour: bool,
) -> None:
    feed_time, hits = parse_dgt_xml(xml_bytes)
    res = assess_a395(feed_time, hits)
    assert res.status == exp_status
    assert res.is_closed is exp_closed
    assert res.incident_count == exp_count
    assert res.verify is exp_verify
    assert res.detour_available is exp_detour


def test_a395_winter_black_level_on_resort_access() -> None:
    xml = _feed(
        _rec("A-395", "roadClosed", km="22.0", from_km="18.0", cause="poorEnvironment", poor_env="snowfall")
    )
    ft, hits = parse_dgt_xml(xml)
    res = assess_a395(ft, hits)
    assert res.status == "closed"
    assert res.is_closed is True
    assert res.winter_level == "black"
    assert res.upper_pass_closed is False


def test_polyline_decoder_google_canonical() -> None:
    dec = decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@")
    exp = [(-120.2, 38.5), (-120.95, 40.7), (-126.453, 43.252)]
    assert len(dec) == 3
    for (lon, lat), (elon, elat) in zip(dec, exp, strict=True):
        assert abs(lon - elon) < 1e-5
        assert abs(lat - elat) < 1e-5


def test_route_geometry_mirroring_and_pk_clustering() -> None:
    coords_to = [(-4.00, 36.80), (-3.40, 37.10)]
    coords_from = list(reversed(coords_to))
    inc = _feed(
        _rec("A-44", "roadClosed", tlat="37.085", tlon="-3.43", flat="37.085", flon="-3.43")
    )
    _, hits = parse_dgt_xml(inc)
    h_to, total_to = annotate_route(hits, coords_to)
    h_from, total_from = annotate_route(hits, coords_from)

    assert h_to[0].on_route and h_from[0].on_route
    fa = (h_to[0].pos_m or 0) / total_to
    fb = (h_from[0].pos_m or 0) / total_from
    assert fa > 0.8
    assert fb < 0.2
    assert abs(fa + fb - 1.0) < 0.05

    # Grouping: A-92 closed + laneClosures same PK, dup narrowLanes, far narrowLanes
    feed = _feed(
        _rec("A-92", "carriagewayClosures", km="157.0", from_km="156.2", tlat="36.95", tlon="-3.70", flat="36.95", flon="-3.70"),
        _rec("A-92", "laneClosures", km="157.0", from_km="156.2", tlat="36.95", tlon="-3.70", flat="36.95", flon="-3.70"),
        _rec("A-44", "narrowLanes", km="139", tlat="36.89", tlon="-3.82", flat="36.89", flon="-3.82"),
        _rec("A-44", "narrowLanes", km="139", tlat="36.89", tlon="-3.82", flat="36.89", flon="-3.82"),
        _rec("A-44", "narrowLanes", km="160", tlat="37.01", tlon="-3.58", flat="37.01", flon="-3.58"),
    )
    ft, h2 = parse_dgt_xml(feed)
    route = RoutePolyline(
        origin_name="Malaga",
        dest_name="Pradollano",
        coords=coords_to,
        duration_s=8880,
        distance_m=round(total_to),
        generated_at="2026-12-07T05:00:00+00:00",
    )
    assessment = assess_route("Malaga -> Pradollano", route, ft, h2)
    assert assessment.status == "closed"
    assert len(assessment.disruptions) == 3
    a92 = [g for g in assessment.disruptions if g.road == "A-92"]
    assert len(a92) == 1
    assert a92[0].kind == "closed"
    assert a92[0].record_count == 2
    assert a92[0].pk_min == 156.2 and a92[0].pk_max == 157.0

    # Same road + same PK projected far apart -> still 1 disruption keeping both records
    feed3 = _feed(
        _rec("A-7", None, kind="GeneralObstruction", km="1014.0", from_km="1012.0", muni="Fuengirola", tlat="36.83", tlon="-3.94", flat="36.83", flon="-3.94"),
        _rec("A-7", None, kind="GeneralObstruction", km="1014.0", from_km="1012.0", muni="Mijas", tlat="36.86", tlon="-3.88", flat="36.86", flon="-3.88"),
    )
    _, h3 = parse_dgt_xml(feed3)
    h3_ann, tot3 = annotate_route(h3, coords_to)
    g3 = group_disruptions([h for h in h3_ann if h.on_route], duration_s=8880, total_m=tot3)
    a7 = [g for g in g3 if g.road == "A-7"]
    assert len(a7) == 1 and a7[0].record_count == 2


def test_geometry_off_route_and_far() -> None:
    route = [(-3.60, 37.18), (-3.52, 37.15), (-3.45, 37.12), (-3.40, 37.10)]
    proj = project_route(route)
    assert proj.total_length_m > 18_000

    d_on, _ = proj.distance_and_position(-3.45, 37.12)
    assert d_on < 5.0
    d_off, _ = proj.distance_and_position(-3.45, 37.145)
    assert 2000 < d_off < 3200
    assert proj.in_bbox(-1.50, 38.50) is False


@pytest.mark.asyncio
async def test_dgt_and_google_routes_clients() -> None:
    session = FakeSession()
    session.add("GET", DGT_DATEX2_URL, FakeResponse(status=200, body=DGT_FIXTURE.read_bytes()))
    session.add(
        "POST",
        GOOGLE_ROUTES_URL,
        FakeResponse(
            status=200,
            payload={
                "routes": [
                    {
                        "polyline": {"encodedPolyline": "_p~iF~ps|U_ulLnnqC_mqNvxq`@"},
                        "duration": "7200s",
                        "staticDuration": "6600s",
                        "distanceMeters": 192400,
                        "description": "A-92 and A-44",
                        "warnings": [
                            "This route has tolls.",
                            "Esta ruta incluye una autopista.",
                            "Hay peajes",
                            "Road may have winter closures.",
                        ],
                    }
                ]
            },
        ),
    )

    dgt = DgtClient(cast(aiohttp.ClientSession, session))
    ft, hits = await dgt.fetch_all_incidents()
    assert ft is not None and len(hits) == 6

    gr = GoogleRoutesClient(cast(aiohttp.ClientSession, session), api_key="test-key")
    poly = await gr.fetch_route(
        origin=(36.6749, -4.4991),
        dest=(37.0977, -3.3973),
        origin_name="Malaga",
        dest_name="Pradollano",
    )
    assert poly.duration_s == 7200
    assert poly.static_duration_s == 6600
    assert poly.distance_m == 192400
    assert poly.description == "A-92 and A-44"
    # Routine toll/highway notices filtered out; real warning preserved
    assert poly.warnings == ("Road may have winter closures.",)
    # Request explicitly asks Google Routes for English + metric
    post_calls = [c for c in session.calls if c[0] == "POST"]
    assert post_calls[-1][2]["json"]["languageCode"] == "en-US"
    assert len(poly.coords) == 3
    assert re.match(r"\d{4}-\d{2}-\d{2}T", poly.generated_at)

    # Roundtrip serialization preserves new fields
    restored = RoutePolyline.from_dict(poly.to_dict())
    assert restored == poly


def test_datex2_camel_case_labels_humanized() -> None:
    """Regression: DATEX II enums like useOfSpecifiedLanesOrCarriagewaysAllowed must never leak raw camelCase."""
    xml = _feed(
        _rec("GR-3201", "useOfSpecifiedLanesOrCarriagewaysAllowed", km="6.2", from_km="0"),
        _rec("A-395", "someFutureDatexEnumValue", km="15.0"),
    )
    _ft, hits = parse_dgt_xml(xml)
    groups = group_disruptions(hits)
    by_road = {g.road: g for g in groups}
    assert by_road["GR-3201"].types == ["Restricted lane / carriageway use"]
    assert by_road["A-395"].types == ["Some future datex enum value"]


def test_direct_child_management_type_not_shadowed_by_detailed_cause_and_rockfalls_extracted() -> None:
    """Regression: A-4025 had <cause><detailedCauseType><roadOrCarriagewayOrLaneManagementType>other
    above the real direct-child <roadOrCarriagewayOrLaneManagementType>roadClosed, and GR-3201 had
    <environmentalObstructionType>rockfalls."""
    xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <payload><publicationTime>2026-12-08T05:30:00+01:00</publicationTime>
      <situation id="26247830">
        <overallSeverity>highest</overallSeverity>
        <situationRecord type="RoadOrCarriagewayOrLaneManagement" id="30708810">
          <validity><validityStatus>active</validityStatus></validity>
          <cause>
            <causeType>roadOrCarriagewayOrLaneManagement</causeType>
            <detailedCauseType>
              <roadOrCarriagewayOrLaneManagementType>other</roadOrCarriagewayOrLaneManagementType>
            </detailedCauseType>
          </cause>
          <locationReference>
            <supplementaryPositionalDescription><roadInformation><roadName>A-4025</roadName></roadInformation></supplementaryPositionalDescription>
            <tpegLinearLocation>
              <to><pointCoordinates><latitude>37.11482</latitude><longitude>-3.42215</longitude></pointCoordinates>
                <extendedTpegNonJunctionPoint><kilometerPoint>7.35</kilometerPoint><municipality>Monachil</municipality></extendedTpegNonJunctionPoint></to>
              <from><pointCoordinates><latitude>37.13274</latitude><longitude>-3.43589</longitude></pointCoordinates>
                <extendedTpegNonJunctionPoint><kilometerPoint>0.0</kilometerPoint><municipality>Guejar Sierra</municipality></extendedTpegNonJunctionPoint></from>
            </tpegLinearLocation>
          </locationReference>
          <roadOrCarriagewayOrLaneManagementType>roadClosed</roadOrCarriagewayOrLaneManagementType>
        </situationRecord>
      </situation>
      <situation id="16488371">
        <situationRecord type="RoadOrCarriagewayOrLaneManagement" id="21113703">
          <validity><validityStatus>active</validityStatus></validity>
          <cause>
            <causeType>environmentalObstruction</causeType>
            <detailedCauseType>
              <environmentalObstructionType>rockfalls</environmentalObstructionType>
            </detailedCauseType>
          </cause>
          <locationReference>
            <supplementaryPositionalDescription><roadInformation><roadName>GR-3201</roadName></roadInformation></supplementaryPositionalDescription>
            <tpegLinearLocation>
              <to><pointCoordinates><latitude>37.195904</latitude><longitude>-3.47217</longitude></pointCoordinates>
                <extendedTpegNonJunctionPoint><kilometerPoint>6.2</kilometerPoint><municipality>Quentar</municipality></extendedTpegNonJunctionPoint></to>
              <from><pointCoordinates><latitude>37.16341</latitude><longitude>-3.51712</longitude></pointCoordinates>
                <extendedTpegNonJunctionPoint><kilometerPoint>0.0</kilometerPoint><municipality>Pinos Genil</municipality></extendedTpegNonJunctionPoint></from>
            </tpegLinearLocation>
          </locationReference>
          <roadOrCarriagewayOrLaneManagementType>useOfSpecifiedLanesOrCarriagewaysAllowed</roadOrCarriagewayOrLaneManagementType>
        </situationRecord>
      </situation>
    </payload>"""

    ft, hits = parse_dgt_xml(xml)
    by_road = {h.road_name: h for h in hits}
    assert by_road["A-4025"].management_type == "roadClosed"
    assert by_road["GR-3201"].cause == "rockfalls"

    # Route running along A-395 past the A-4025 T-junction (37.11482, -3.42215)
    a395_route = RoutePolyline(
        origin_name="Pradollano",
        dest_name="Malaga",
        coords=[(-3.3973, 37.0977), (-3.42215, 37.11482), (-3.5000, 37.1550)],
        duration_s=7200,
        distance_m=180000,
        generated_at="2026-12-08T05:00:00+00:00",
    )
    res = assess_route("Pradollano -> Malaga", a395_route, ft, [by_road["A-4025"]])
    # Side road touching at 1 junction must NOT mark the highway as closed!
    assert res.status == "open"
    assert res.is_closed is False
    assert len(res.disruptions) == 0
    assert len(res.near_route) == 1
    assert res.near_route[0].road == "A-4025"
    assert res.near_route[0].kind == "closed"

    gr_groups = group_disruptions([by_road["GR-3201"]])
    assert gr_groups[0].cause == "Rockfalls"
