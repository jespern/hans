"""DGT DATEX II v3.6 traffic parser, A-395 winter classifier, and Google Routes v2 client.

Features:
- Zero compiled dependencies (stdlib xml.etree.ElementTree + pure-Python geometry).
- First-class Spanish DGT winter/chain classification (WinterDrivingManagement,
  useSnowChainsOrTyres, heavy-vehicle-only restrictions vs car closures).
- A-395 corridor split between resort access (PK <= 32.5, Granada -> Pradollano)
  and upper pass (PK > 32.5, Hoya de la Mora) to eliminate winter false alarms.
"""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from typing import Any

import aiohttp

from ..const import (
    A395_PRADOLLANO_MAX_PK,
    DEFAULT_ROUTE_THRESHOLD_M,
    DGT_DATEX2_URL,
    GOOGLE_ROUTES_URL,
    USER_AGENT,
)
from .geometry import decode_polyline, project_route
from .models import (
    DgtEndpoint,
    DgtIncident,
    DisruptionGroup,
    RoadAssessment,
    RoutePolyline,
)

A395_ROAD_RE = re.compile(r"\bA[-\s]?395\b", re.I)

CLUSTER_M = 800
NEAR_M = 2000

CLOSURE_TYPES: frozenset[str] = frozenset({"roadClosed", "carriagewayClosures"})
DETOUR_TYPES: frozenset[str] = frozenset({"lanesDeviated", "contraflow"})
RESTRICTION_TYPES: frozenset[str] = frozenset(
    {
        "laneClosures",
        "lanesBlocked",
        "narrowLanes",
        "roadworks",
        "singleAlternateLineTraffic",
        "roadOrCarriagewayOrLaneManagement",
        "doNotUseSpecifiedLanesOrCarriageways",
        "useOfSpecifiedLanesOrCarriagewaysAllowed",
        "intermittentShortTermClosures",
        "newRoadworksLayout",
        "weightRestrictionInOperation",
        "other",
    }
)
KNOWN_MANAGEMENT_TYPES: frozenset[str] = CLOSURE_TYPES | DETOUR_TYPES | RESTRICTION_TYPES

CHAIN_EQUIPMENT_TYPES: frozenset[str] = frozenset(
    {"useSnowChainsOrTyres", "useSnowChains", "useWinterTyres"}
)
WINTER_ENV_TYPES: frozenset[str] = frozenset(
    {"snowfall", "snowOnTheRoad", "ice", "blackIce", "blizzard", "freezingRain", "sleet"}
)
HEAVY_ONLY_VEHICLE_TYPES: frozenset[str] = frozenset(
    {
        "heavyVehicle",
        "lorry",
        "articulatedVehicle",
        "heavyGoodsVehicle",
        "bus",
        "coach",
        "vehicleWithTrailer",
    }
)

TYPE_LABELS: dict[str, str] = {
    "roadClosed": "Road closed",
    "carriagewayClosures": "Carriageway closed",
    "laneClosures": "Lane(s) closed",
    "lanesDeviated": "Lanes diverted (detour)",
    "lanesBlocked": "Lanes blocked",
    "narrowLanes": "Narrowed lanes",
    "contraflow": "Contraflow",
    "roadworks": "Roadworks",
    "singleAlternateLineTraffic": "Single alternate-line traffic",
    "doNotUseSpecifiedLanesOrCarriageways": "Restricted carriageway",
    "useOfSpecifiedLanesOrCarriagewaysAllowed": "Restricted lane / carriageway use",
    "intermittentShortTermClosures": "Intermittent short-term closures",
    "newRoadworksLayout": "Changed roadworks layout",
    "weightRestrictionInOperation": "Weight restriction",
    "other": "Traffic restriction",
    "useSnowChainsOrTyres": "Snow chains or winter tyres required",
    "useSnowChains": "Snow chains required",
    "useWinterTyres": "Winter tyres required",
    "speedRestrictionInOperation": "Speed restriction",
}

# Routine Google Routes notices that are not traffic exceptions
_BOILERPLATE_WARNING_RE = re.compile(
    r"^(?:this route has tolls\.?|hay peajes\.?|this route includes a (?:highway|motorway)\.?|esta ruta incluye una autopista\.?)$",
    re.I,
)


def _humanize_enum(raw: str) -> str:
    """Convert any unseen DATEX II camelCase enum into readable text."""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", raw.strip())
    spaced = re.sub(r"[_-]+", " ", spaced).strip()
    return spaced[:1].upper() + spaced[1:].lower() if spaced else "Unknown"


def filter_route_warnings(raw_warnings: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    """Drop routine toll/highway boilerplate, keeping real route exceptions."""
    out: list[str] = []
    for item in raw_warnings:
        txt = str(item).strip()
        if not txt or _BOILERPLATE_WARNING_RE.match(txt):
            continue
        out.append(txt)
    return tuple(out)


class DgtApiError(Exception):
    """Raised when DGT DATEX II fetch or XML parsing fails."""


class GoogleRoutesApiError(Exception):
    """Raised when Google Routes v2 API fails."""


def _local(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


def _first_text(el: ET.Element, name: str) -> str | None:
    for node in el.iter():
        if _local(node.tag) == name and node.text:
            s = node.text.strip()
            if s:
                return s
    return None


def _all_texts(el: ET.Element, name: str) -> list[str]:
    out: list[str] = []
    for node in el.iter():
        if _local(node.tag) == name and node.text:
            s = node.text.strip()
            if s:
                out.append(s)
    return out


def _first_child_by_local(el: ET.Element, name: str) -> ET.Element | None:
    for node in el.iter():
        if _local(node.tag) == name:
            return node
    return None


def _direct_child_text(el: ET.Element, name: str) -> str | None:
    """Return text of a direct child element (never nested under <cause>)."""
    for child in el:
        if _local(child.tag) == name and child.text:
            s = child.text.strip()
            if s:
                return s
    return None


def _detailed_cause(rec: ET.Element) -> str | None:
    """Extract specific DATEX II detailed cause (rockfalls, snowfall, roadworks, etc.)."""
    detailed = _first_child_by_local(rec, "detailedCauseType")
    if detailed is None:
        return None
    for child in detailed:
        if child.text and child.text.strip():
            val = child.text.strip()
            if val.lower() != "other":
                return val
        for sub in child:
            if sub.text and sub.text.strip():
                val = sub.text.strip()
                if val.lower() != "other":
                    return val
    return None


def _record_kind(rec: ET.Element) -> str | None:
    for k, v in rec.attrib.items():
        if k.endswith("type"):
            return v.split(":")[-1]
    return None


def _parse_float(val: str | None) -> float | None:
    if not val:
        return None
    try:
        return float(val.replace(",", "."))
    except ValueError:
        return None


def _extract_endpoint(rec: ET.Element, which: str) -> DgtEndpoint:
    node = _first_child_by_local(rec, which)
    if node is None:
        return DgtEndpoint(lat=None, lon=None, km=None, km_raw=None, municipality=None)
    km_raw = _first_text(node, "kilometerPoint")
    return DgtEndpoint(
        lat=_parse_float(_first_text(node, "latitude")),
        lon=_parse_float(_first_text(node, "longitude")),
        km=_parse_float(km_raw),
        km_raw=km_raw,
        municipality=_first_text(node, "municipality"),
    )


def _applies_to_cars(vehicle_types: tuple[str, ...]) -> bool:
    """Return True unless the restriction explicitly targets only heavy vehicles/buses."""
    if not vehicle_types:
        return True
    vset = set(vehicle_types)
    if "anyVehicle" in vset or "car" in vset or "passengerCar" in vset:
        return True
    return not vset.issubset(HEAVY_ONLY_VEHICLE_TYPES)


def _is_car_closure(h: DgtIncident) -> bool:
    if not _applies_to_cars(h.vehicle_types):
        return False
    if h.management_type in CLOSURE_TYPES:
        return True
    return h.management_type == "doNotUseSpecifiedLanesOrCarriageways"


def _is_chains_required(h: DgtIncident) -> bool:
    if h.winter_equipment_type in CHAIN_EQUIPMENT_TYPES:
        return _applies_to_cars(h.vehicle_types)
    return False


def _label_incident(h: DgtIncident) -> str:
    if h.winter_equipment_type:
        return TYPE_LABELS.get(h.winter_equipment_type) or _humanize_enum(
            h.winter_equipment_type
        )
    if h.management_type:
        base = TYPE_LABELS.get(h.management_type) or _humanize_enum(h.management_type)
        if not _applies_to_cars(h.vehicle_types) and h.vehicle_types:
            vlabels = ", ".join(_humanize_enum(v).lower() for v in h.vehicle_types)
            return f"{base} ({vlabels})"
        return base
    if h.speed_management_type:
        return TYPE_LABELS.get(h.speed_management_type) or _humanize_enum(
            h.speed_management_type
        )
    if h.poor_environment_type:
        return f"Weather: {_humanize_enum(h.poor_environment_type).lower()}"
    if h.record_kind:
        return _humanize_enum(h.record_kind)
    return "Traffic notice"


def _incident_kind(h: DgtIncident) -> str:
    if _is_car_closure(h):
        return "closed"
    if _is_chains_required(h):
        return "chains"
    if h.management_type in DETOUR_TYPES:
        return "detour"
    return "restriction"


def parse_dgt_xml(
    xml_bytes: bytes, *, road_re: re.Pattern[str] | None = None
) -> tuple[str | None, list[DgtIncident]]:
    """Parse DGT DATEX II v3.6 XML into (publication_time, active_incidents)."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as err:
        raise DgtApiError(f"Malformed DGT XML: {err}") from err

    feed_time = _first_text(root, "publicationTime")
    hits: list[DgtIncident] = []

    for sit in root.iter():
        if _local(sit.tag) != "situation":
            continue
        overall_sev = _first_text(sit, "overallSeverity")
        sid = sit.get("id")
        for rec in sit:
            if _local(rec.tag) != "situationRecord":
                continue
            if (_first_text(rec, "validityStatus") or "").lower() != "active":
                continue

            road_name = _first_text(rec, "roadName") or ""
            road_dest = _first_text(rec, "roadDestination") or ""
            road_full = f"{road_name} {road_dest}".strip()
            if road_re is not None and not road_re.search(road_full):
                continue

            # Always read management types from direct children of <situationRecord>,
            # never from nested <cause>/<detailedCauseType> (which often says "other").
            mtype = _direct_child_text(rec, "roadOrCarriagewayOrLaneManagementType")
            wtype = _direct_child_text(rec, "winterEquipmentManagementType")
            stype = _direct_child_text(rec, "speedManagementType")
            rkind = _record_kind(rec)
            detailed_cause = _detailed_cause(rec)
            raw_cause = _first_text(rec, "causeType")
            cause = detailed_cause or (
                raw_cause
                if raw_cause and raw_cause.lower() not in {"other", "roadOrcarriagewayorlanemanagement".lower()}
                else None
            )
            poor_env = _first_text(rec, "poorEnvironmentType")
            vtypes = tuple(dict.fromkeys(_all_texts(rec, "vehicleType")))
            compliance = _first_text(rec, "complianceOption")

            frm = _extract_endpoint(rec, "from")
            to = _extract_endpoint(rec, "to")
            pks = [p for p in (frm.km, to.km) if p is not None]
            km_min = min(pks) if pks else None
            km_max = max(pks) if pks else None
            km_label: str | None
            if frm.km_raw and to.km_raw and frm.km_raw != to.km_raw:
                km_label = f"{frm.km_raw}–{to.km_raw}"
            else:
                km_label = to.km_raw or frm.km_raw

            known = (
                (mtype in KNOWN_MANAGEMENT_TYPES)
                or (wtype in CHAIN_EQUIPMENT_TYPES)
                or (stype is not None)
                or (rkind in {"PoorEnvironmentConditions", "GeneralInstructionOrMessageToRoadUsers", "MaintenanceWorks", "AbnormalTraffic"})
            )

            loc_desc_node = _first_child_by_local(rec, "locationDescription")
            loc_desc = _first_text(loc_desc_node, "value") if loc_desc_node is not None else None

            hits.append(
                DgtIncident(
                    situation_id=sid,
                    record_id=rec.get("id"),
                    road=road_full or road_name,
                    road_name=road_name.strip() or road_full,
                    location_description=loc_desc,
                    from_end=frm,
                    to_end=to,
                    km_min=km_min,
                    km_max=km_max,
                    km_label=km_label,
                    municipality=to.municipality or frm.municipality,
                    management_type=mtype,
                    winter_equipment_type=wtype,
                    speed_management_type=stype,
                    record_kind=rkind,
                    severity=_first_text(rec, "severity") or overall_sev or "unknown",
                    cause=cause,
                    poor_environment_type=poor_env,
                    vehicle_types=vtypes,
                    compliance_option=compliance,
                    since=_first_text(rec, "overallStartTime"),
                    unrecognized=not known,
                )
            )

    return feed_time, hits


def annotate_route(
    hits: list[DgtIncident],
    coords: list[tuple[float, float]],
    threshold_m: int = DEFAULT_ROUTE_THRESHOLD_M,
) -> tuple[list[DgtIncident], float]:
    """Project incidents onto a route polyline in pure Python.

    Returns (annotated_hits_copy, total_route_length_m). Does not mutate input
    incidents so the same parsed DGT list can be evaluated on both directions.
    """
    proj = project_route(coords)
    total = proj.total_length_m
    annotated: list[DgtIncident] = []

    for orig in hits:
        best_dist: float | None = None
        best_pos: float | None = None
        on_route = False

        f_ok = orig.from_end.lat is not None and orig.from_end.lon is not None
        t_ok = orig.to_end.lat is not None and orig.to_end.lon is not None

        samples: list[tuple[float, float]] = []  # [(lon, lat), ...]
        seg_len_m = 0.0
        if f_ok and t_ok:
            assert orig.from_end.lon is not None and orig.from_end.lat is not None
            assert orig.to_end.lon is not None and orig.to_end.lat is not None
            fx, fy = proj.to_xy(orig.from_end.lon, orig.from_end.lat)
            tx, ty = proj.to_xy(orig.to_end.lon, orig.to_end.lat)
            seg_len_m = math.hypot(tx - fx, ty - fy)
            if seg_len_m > 400.0:
                # Sample 5 points along linear segments so a closed side road that merely
                # meets the highway at one T-junction (only 1 endpoint within threshold)
                # is classified as near-route rather than on-route.
                for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
                    samples.append(
                        (
                            orig.from_end.lon + frac * (orig.to_end.lon - orig.from_end.lon),
                            orig.from_end.lat + frac * (orig.to_end.lat - orig.from_end.lat),
                        )
                    )
            else:
                samples.append((orig.from_end.lon, orig.from_end.lat))
                samples.append((orig.to_end.lon, orig.to_end.lat))
        elif f_ok:
            assert orig.from_end.lon is not None and orig.from_end.lat is not None
            samples.append((orig.from_end.lon, orig.from_end.lat))
        elif t_ok:
            assert orig.to_end.lon is not None and orig.to_end.lat is not None
            samples.append((orig.to_end.lon, orig.to_end.lat))

        hits_on_route = 0
        for lon, lat in samples:
            if not proj.in_bbox(lon, lat):
                continue
            dist, pos = proj.distance_and_position(lon, lat)
            if best_dist is None or dist < best_dist:
                best_dist = dist
                best_pos = pos
            if dist <= threshold_m:
                hits_on_route += 1

        on_route = hits_on_route >= 2 if seg_len_m > 400.0 else hits_on_route >= 1

        copy = DgtIncident(
            situation_id=orig.situation_id,
            record_id=orig.record_id,
            road=orig.road,
            road_name=orig.road_name,
            location_description=orig.location_description,
            from_end=orig.from_end,
            to_end=orig.to_end,
            km_min=orig.km_min,
            km_max=orig.km_max,
            km_label=orig.km_label,
            municipality=orig.municipality,
            management_type=orig.management_type,
            winter_equipment_type=orig.winter_equipment_type,
            speed_management_type=orig.speed_management_type,
            record_kind=orig.record_kind,
            severity=orig.severity,
            cause=orig.cause,
            poor_environment_type=orig.poor_environment_type,
            vehicle_types=orig.vehicle_types,
            compliance_option=orig.compliance_option,
            since=orig.since,
            unrecognized=orig.unrecognized,
            dist_m=round(best_dist) if best_dist is not None else None,
            on_route=on_route,
            pos_m=round(best_pos) if best_pos is not None else None,
            route_len_m=round(total),
        )
        annotated.append(copy)

    return annotated, total


def _clusters_for_road(recs: list[DgtIncident]) -> list[list[DgtIncident]]:
    with_pk: list[DgtIncident] = []
    no_pk: list[DgtIncident] = []
    for h in recs:
        if h.km_min is not None and h.km_max is not None:
            with_pk.append(h)
        else:
            no_pk.append(h)

    clusters: list[dict[str, Any]] = []
    intervals = sorted(
        ((h.km_min or 0.0, h.km_max or 0.0, h) for h in with_pk),
        key=lambda x: x[0],
    )
    cur: dict[str, Any] | None = None
    for lo, hi, h in intervals:
        if cur is not None and lo <= cur["hi"]:
            cur["recs"].append(h)
            cur["hi"] = max(cur["hi"], hi)
        else:
            cur = {"hi": hi, "recs": [h]}
            clusters.append(cur)

    out: list[list[DgtIncident]] = [c["recs"] for c in clusters]

    buckets: dict[int, list[DgtIncident]] = {}
    for h in no_pk:
        key = round((h.pos_m or 0) / CLUSTER_M)
        buckets.setdefault(key, []).append(h)
    out.extend(buckets.values())
    return out


def group_disruptions(
    hits: list[DgtIncident],
    *,
    duration_s: int | None = None,
    total_m: float = 0.0,
) -> list[DisruptionGroup]:
    """Cluster incidents into DGT-style disruptions (same road + overlapping PK)."""
    by_road: dict[str, list[DgtIncident]] = {}
    for h in hits:
        by_road.setdefault(h.road_name or h.road, []).append(h)

    groups: list[DisruptionGroup] = []
    for road, recs in by_road.items():
        for cluster in _clusters_for_road(recs):
            dedup: dict[tuple[Any, ...], DgtIncident] = {}
            for h in cluster:
                dedup[
                    (
                        h.management_type,
                        h.winter_equipment_type,
                        h.speed_management_type,
                        h.record_kind,
                        h.km_label,
                        h.municipality,
                        h.vehicle_types,
                    )
                ] = h
            cl = list(dedup.values())

            positions = [h.pos_m for h in cl if h.pos_m is not None]
            pos_m = min(positions) if positions else None
            km_in = round(pos_m / 1000.0, 1) if pos_m is not None else None
            min_in = (
                round((pos_m / total_m) * duration_s / 60.0)
                if (pos_m is not None and duration_s and total_m > 0)
                else None
            )

            pks = sorted(
                {p for h in cl for p in (h.km_min, h.km_max) if p is not None}
            )
            kinds = {_incident_kind(h) for h in cl}
            if "closed" in kinds:
                kind = "closed"
            elif "chains" in kinds:
                kind = "chains"
            elif "detour" in kinds:
                kind = "detour"
            else:
                kind = "restriction"

            off_dists = [h.dist_m for h in cl if h.dist_m is not None]
            vtypes = sorted({v for h in cl for v in h.vehicle_types})
            sinces = [h.since for h in cl if h.since]
            cause_raw = next(
                (h.poor_environment_type or h.cause for h in cl if h.poor_environment_type or h.cause),
                None,
            )
            cause = _humanize_enum(cause_raw) if cause_raw else None

            groups.append(
                DisruptionGroup(
                    road=road,
                    kind=kind,
                    pk_min=pks[0] if pks else None,
                    pk_max=pks[-1] if pks else None,
                    km_in=km_in,
                    min_in=min_in,
                    where=next((h.municipality for h in cl if h.municipality), None),
                    off_route_m=min(off_dists) if off_dists else None,
                    types=sorted({_label_incident(h) for h in cl}),
                    cause=cause,
                    vehicle_types=vtypes,
                    record_count=len(cl),
                    since=min(sinces) if sinces else None,
                )
            )

    return sorted(
        groups,
        key=lambda g: (
            g.km_in if g.km_in is not None else 9999.0,
            g.pk_min if g.pk_min is not None else 9999.0,
            g.road,
        ),
    )


def classify_winter_level(hits: list[DgtIncident]) -> str:
    """Derive Spanish DGT winter road color level: none/green/yellow/red/black."""
    if not hits:
        return "none"
    has_winter_cause = any(
        h.poor_environment_type in WINTER_ENV_TYPES
        or h.winter_equipment_type in CHAIN_EQUIPMENT_TYPES
        for h in hits
    )
    if any(_is_car_closure(h) for h in hits) and has_winter_cause:
        return "black"
    if any(_is_chains_required(h) for h in hits):
        return "red"
    if has_winter_cause and any(
        h.management_type == "doNotUseSpecifiedLanesOrCarriageways"
        and not _applies_to_cars(h.vehicle_types)
        for h in hits
    ):
        return "yellow"
    if has_winter_cause:
        return "green"
    return "none"


def derive_assessment(
    name: str,
    feed_time: str | None,
    hits: list[DgtIncident],
    *,
    near_hits: list[DgtIncident] | None = None,
    upper_pass_hits: list[DgtIncident] | None = None,
    all_nearby_detour: bool = False,
    duration_s: int | None = None,
    static_duration_s: int | None = None,
    distance_m: int | None = None,
    total_m: float = 0.0,
    route_description: str | None = None,
    route_warnings: tuple[str, ...] = (),
    route_generated_at: str | None = None,
) -> RoadAssessment:
    """Derive a single driving verdict from active DGT incidents."""
    closed_hit = any(_is_car_closure(h) for h in hits)
    chains_hit = any(_is_chains_required(h) for h in hits)
    detour = all_nearby_detour or any(h.management_type in DETOUR_TYPES for h in hits)
    winter_level = classify_winter_level(hits)

    if closed_hit:
        status = "closed"
    elif chains_hit:
        status = "chains"
    elif hits:
        status = "restricted"
    else:
        status = "open"

    verify = any(h.unrecognized for h in hits) or (closed_hit and not detour)

    disruptions = group_disruptions(hits, duration_s=duration_s, total_m=total_m)
    near_groups = group_disruptions(near_hits or [], duration_s=duration_s, total_m=total_m)
    upper_groups = group_disruptions(upper_pass_hits or [])
    upper_closed = any(_is_car_closure(h) for h in (upper_pass_hits or []))

    if disruptions:
        parts = []
        for g in disruptions[:4]:
            pk = (
                f"PK {g.pk_min:g}–{g.pk_max:g}"
                if g.pk_min is not None and g.pk_max is not None and g.pk_min != g.pk_max
                else (f"PK {g.pk_min:g}" if g.pk_min is not None else "")
            )
            where = f" ({g.where})" if g.where else ""
            parts.append(f"{g.road} {pk}{where}: {', '.join(g.types)}".strip())
        summary = "; ".join(parts)
    elif upper_closed:
        summary = f"Open to Pradollano; upper pass closed above PK {A395_PRADOLLANO_MAX_PK:g}"
    else:
        summary = f"No active notices on {name}"

    traffic_delay_min: int | None = None
    if duration_s is not None and static_duration_s is not None:
        traffic_delay_min = max(0, round((duration_s - static_duration_s) / 60))

    return RoadAssessment(
        name=name,
        status=status,
        is_closed=closed_hit,
        chains_required=chains_hit,
        winter_level=winter_level,
        detour_available=detour,
        verify=verify,
        summary=summary,
        incident_count=len(hits),
        feed_time=feed_time,
        disruptions=disruptions,
        near_route=near_groups,
        upper_pass_closed=upper_closed,
        upper_pass_disruptions=upper_groups,
        eta_min=round(duration_s / 60) if duration_s is not None else None,
        static_eta_min=round(static_duration_s / 60) if static_duration_s is not None else None,
        traffic_delay_min=traffic_delay_min,
        distance_km=round(distance_m / 1000, 1) if distance_m is not None else None,
        route_description=route_description,
        route_warnings=list(route_warnings),
        route_generated_at=route_generated_at,
    )


def assess_a395(feed_time: str | None, all_hits: list[DgtIncident]) -> RoadAssessment:
    """Assess Sierra Nevada's A-395 corridor, separating Pradollano access from upper pass."""
    a395_hits = [h for h in all_hits if A395_ROAD_RE.search(h.road)]
    access_hits: list[DgtIncident] = []
    upper_hits: list[DgtIncident] = []

    for h in a395_hits:
        # Only treat as upper-pass if PK is explicitly > 32.5 (above Pradollano).
        # Missing PK fails safe into access_hits so we never hide an unknown closure.
        if h.km_min is not None and h.km_min > A395_PRADOLLANO_MAX_PK:
            upper_hits.append(h)
        else:
            access_hits.append(h)

    return derive_assessment(
        "A-395 (Pradollano Access)",
        feed_time,
        access_hits,
        upper_pass_hits=upper_hits,
    )


def assess_route(
    name: str,
    route: RoutePolyline,
    feed_time: str | None,
    all_hits: list[DgtIncident],
    *,
    threshold_m: int = DEFAULT_ROUTE_THRESHOLD_M,
) -> RoadAssessment:
    """Assess all active DGT incidents projected onto a cached driving route."""
    annotated, total_m = annotate_route(all_hits, route.coords, threshold_m=threshold_m)
    on_route = [h for h in annotated if h.on_route]
    near = [
        h
        for h in annotated
        if not h.on_route and h.dist_m is not None and h.dist_m <= NEAR_M and h.road
    ]
    diversion_nearby = any(
        h.management_type in DETOUR_TYPES and h.dist_m is not None and h.dist_m <= 1500
        for h in annotated
    )
    return derive_assessment(
        name,
        feed_time,
        on_route,
        near_hits=near,
        all_nearby_detour=diversion_nearby,
        duration_s=route.duration_s,
        static_duration_s=route.static_duration_s,
        distance_m=route.distance_m,
        total_m=total_m,
        route_description=route.description,
        route_warnings=route.warnings,
        route_generated_at=route.generated_at,
    )


class DgtClient:
    """Async client for DGT's free national DATEX II v3.6 XML feed."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        url: str = DGT_DATEX2_URL,
    ) -> None:
        self._session = session
        self._url = url

    async def fetch_all_incidents(self) -> tuple[str | None, list[DgtIncident]]:
        """Fetch and parse all active DGT incidents in one HTTP call."""
        headers = {"User-Agent": USER_AGENT, "Accept": "application/xml"}
        try:
            async with self._session.get(
                self._url,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as resp:
                if resp.status != 200:
                    raise DgtApiError(f"DGT feed returned HTTP {resp.status}")
                xml_bytes = await resp.read()
        except DgtApiError:
            raise
        except (aiohttp.ClientError, TimeoutError) as err:
            raise DgtApiError(f"Failed fetching DGT feed: {err}") from err

        return parse_dgt_xml(xml_bytes)


class GoogleRoutesClient:
    """Async client for Google Routes v2 (computeRoutes) traffic-aware ETA + polyline."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        api_key: str,
        url: str = GOOGLE_ROUTES_URL,
    ) -> None:
        self._session = session
        self._api_key = api_key
        self._url = url

    async def fetch_route(
        self,
        *,
        origin: tuple[float, float],
        dest: tuple[float, float],
        origin_name: str,
        dest_name: str,
    ) -> RoutePolyline:
        """Compute traffic-aware route polyline and ETA between two (lat, lon) points."""
        depart = (datetime.now(UTC) + timedelta(seconds=60)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        body = {
            "origin": {
                "location": {"latLng": {"latitude": origin[0], "longitude": origin[1]}}
            },
            "destination": {
                "location": {"latLng": {"latitude": dest[0], "longitude": dest[1]}}
            },
            "travelMode": "DRIVE",
            "routingPreference": "TRAFFIC_AWARE",
            "polylineQuality": "OVERVIEW",
            "languageCode": "en-US",
            "units": "METRIC",
            "departureTime": depart,
        }
        headers = {
            "User-Agent": USER_AGENT,
            "Content-Type": "application/json",
            "X-Goog-Api-Key": self._api_key,
            "X-Goog-FieldMask": (
                "routes.polyline.encodedPolyline,routes.duration,"
                "routes.staticDuration,routes.distanceMeters,"
                "routes.description,routes.warnings"
            ),
        }
        try:
            async with self._session.post(
                self._url,
                json=body,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status != 200:
                    text = await resp.text()
                    raise GoogleRoutesApiError(
                        f"Google Routes returned HTTP {resp.status}: {text[:200]}"
                    )
                payload: dict[str, Any] = await resp.json()
        except GoogleRoutesApiError:
            raise
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise GoogleRoutesApiError(f"Google Routes request failed: {err}") from err

        routes = payload.get("routes")
        if not isinstance(routes, list) or not routes:
            raise GoogleRoutesApiError("Google Routes returned no routes")

        route = routes[0]
        encoded = (route.get("polyline") or {}).get("encodedPolyline")
        if not isinstance(encoded, str) or not encoded:
            raise GoogleRoutesApiError("Google Routes response missing encodedPolyline")

        dur_raw = str(route.get("duration", ""))
        dur_s = int(dur_raw.rstrip("s")) if dur_raw.endswith("s") and dur_raw[:-1].isdigit() else None
        static_raw = str(route.get("staticDuration", ""))
        static_s = (
            int(static_raw.rstrip("s"))
            if static_raw.endswith("s") and static_raw[:-1].isdigit()
            else None
        )
        dist_m = int(route["distanceMeters"]) if route.get("distanceMeters") is not None else None
        desc = str(route["description"]).strip() if route.get("description") else None
        warnings = filter_route_warnings(route.get("warnings") or [])

        return RoutePolyline(
            origin_name=origin_name,
            dest_name=dest_name,
            coords=decode_polyline(encoded),
            duration_s=dur_s,
            static_duration_s=static_s,
            distance_m=dist_m,
            description=desc,
            warnings=warnings,
            generated_at=datetime.now(UTC).isoformat(),
        )
