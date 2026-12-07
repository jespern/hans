"""Async client and pure parser for Sierra Nevada's Umbraco snow report API."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

import aiohttp

from ..const import RESORT_REPORT_URL, USER_AGENT
from .models import (
    ActivityStatus,
    AltitudeWeather,
    LiftStatus,
    ParkingStatus,
    PisteStatus,
    ResortReport,
    ResortSnapshot,
    ZoneSnow,
)


class ResortApiError(Exception):
    """Raised when the Cetursa snow report API fails or returns invalid data."""


_STATUS_MAP: dict[str, str] = {
    "abierta": "open",
    "abierto": "open",
    "cerrada": "closed",
    "cerrado": "closed",
    "prevision": "standby_to_open",
    "previsión": "standby_to_open",
    "parcial": "partial",
    "completo": "full",
    "completa": "full",
}

_SNOW_QUALITY_MAP: dict[str, str] = {
    "polvo": "powder",
    "polvo-dura": "powder_hard",
    "polvo dura": "powder_hard",
    "dura": "hard",
    "primavera": "spring",
    "húmeda": "wet",
    "humeda": "wet",
    "cerrada": "closed",
}

_VISIBILITY_MAP: dict[str, str] = {
    "buena": "good",
    "parcial": "partial",
    "regular": "fair",
    "mala": "poor",
    "nula": "none",
    "reducida": "reduced",
}

_SKY_MAP: dict[str, str] = {
    "despejado": "clear",
    "soleado": "clear",
    "poco nuboso": "partly_cloudy",
    "nuboso parcial": "partly_cloudy",
    "intervalos nubosos": "partly_cloudy",
    "nuboso": "cloudy",
    "muy nuboso": "cloudy",
    "cubierto": "overcast",
    "cubierto y nevando": "snowing",
    "nevando": "snowing",
    "cubierto y lloviendo": "raining",
    "lloviendo": "raining",
    "niebla": "fog",
    "tormenta": "storm",
}

_DIFFICULTY_MAP: dict[str, str] = {
    "V": "green",
    "A": "blue",
    "R": "red",
    "N": "black",
    "S": "snowpark",
}

_ZONE_SNOW_SPECS: tuple[tuple[str, str, str, str], ...] = (
    ("veleta", "Veleta", "espesorveleta", "calidadveleta"),
    ("laguna", "Laguna", "espesorlaguna", "calidadlaguna"),
    ("borreguiles", "Borreguiles", "espesorborreguiles", "calidadborreguiles"),
    ("loma_dilar", "Loma de Dílar", "espesorlomadilar", "calidadlomadilar"),
    ("rio", "El Río", "espesorrio", "calidadrio"),
    ("parador", "Parador", "espesorparador", "calidadparador"),
)


def _clean_str(val: Any) -> str | None:
    if val is None:
        return None
    s = str(val).strip()
    return s if s else None


def _parse_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    s = _clean_str(val)
    return s is not None and s.lower() in {"true", "1", "si", "sí", "abierto", "abierta"}


def _parse_lift_state(val: Any) -> tuple[bool, str]:
    """Parse Cetursa lift state ('True' / 'Prevision' / 'False')."""
    s = _clean_str(val)
    if not s:
        return (False, "closed")
    low = s.lower()
    if low in {"true", "1", "abierto", "abierta"}:
        return (True, "open")
    if low in {"prevision", "previsión"}:
        return (False, "forecast")
    return (False, "closed")


def _parse_piste_state(val: Any) -> tuple[bool, str]:
    """Parse Cetursa piste state ('True' / 'Parcial' / 'Prevision' / 'False')."""
    s = _clean_str(val)
    if not s:
        return (False, "closed")
    low = s.lower()
    if low in {"true", "1", "abierto", "abierta"}:
        return (True, "open")
    if low == "parcial":
        return (True, "partial")
    if low in {"prevision", "previsión"}:
        return (False, "forecast")
    return (False, "closed")


def _parse_int(val: Any) -> int | None:
    s = _clean_str(val)
    if not s:
        return None
    m = re.search(r"-?\d+", s)
    return int(m.group(0)) if m else None


def _parse_float(val: Any) -> float | None:
    s = _clean_str(val)
    if not s:
        return None
    m = re.search(r"-?\d+(?:[.,]\d+)?", s)
    if not m:
        return None
    return float(m.group(0).replace(",", "."))


def _parse_distance_km(val: Any) -> float | None:
    """Parse distance strings like '3,7 Km', '0 m', '112.54', or blank ' m'."""
    s = _clean_str(val)
    if not s:
        return None
    num = _parse_float(s)
    if num is None:
        return None
    low = s.lower()
    if "km" in low:
        return round(num, 2)
    if re.search(r"\bm\b", low):
        return round(num / 1000.0, 2)
    # Bare number (e.g. @numkilometros = "112.54") is already in km
    return round(num, 2)


def _parse_depth_range(val: Any) -> tuple[int | None, int | None]:
    s = _clean_str(val)
    if not s:
        return (None, None)
    nums = [int(x) for x in re.findall(r"\d+", s)]
    if len(nums) >= 2:
        return (nums[0], nums[1])
    if len(nums) == 1:
        return (nums[0], nums[0])
    return (None, None)


def _map_token(raw: str | None, mapping: dict[str, str], default: str | None = None) -> str | None:
    if not raw:
        return default
    key = re.sub(r"\s+", " ", raw.strip().lower())
    return mapping.get(key, default if default is not None else key)


def _classify_lift_type(slug: str, name: str) -> str:
    low = f"{slug} {name}".lower()
    if low.startswith("tc") or "tc." in low or "telecabina" in low:
        return "gondola"
    if low.startswith("ts") or "ts." in low or "telesilla" in low:
        return "chairlift"
    if low.startswith("tq") or "tq." in low or "telesqu" in low:
        return "drag"
    if "alfombra" in low or "carpet" in low:
        return "carpet"
    return "other"


def _slugify(raw: str) -> str:
    s = raw.strip().lower()
    s = re.sub(r"[^a-z0-9]+", "_", s)
    return s.strip("_")


def _extract_parte_body(item: dict[str, Any]) -> dict[str, Any] | None:
    parte = item.get("Parte")
    if not isinstance(parte, dict):
        return None
    for key in ("partenieve", "partenieve2025"):
        body = parte.get(key)
        if isinstance(body, dict):
            return body
    return None


def _parse_single_report(name: str, body: dict[str, Any]) -> ResortReport:
    general = body.get("general") or {}
    nieve = body.get("nieve") or {}
    remontes = body.get("remontes") or {}
    pistas_root = body.get("pistas") or {}
    meteo_root = body.get("meteorologia") or {}
    parkings_root = body.get("parkings") or {}
    actividades_root = body.get("actividades") or {}

    status_raw = _clean_str(body.get("estadoestacion"))
    status = _map_token(status_raw, _STATUS_MAP, default="unknown") or "unknown"

    # Snow & per-zone snow
    snow_quality_raw = _clean_str(nieve.get("calidadnieve"))
    snow_quality = _map_token(snow_quality_raw, _SNOW_QUALITY_MAP)
    zones: dict[str, ZoneSnow] = {}
    for z_slug, z_name, depth_k, qual_k in _ZONE_SNOW_SPECS:
        d_raw = _clean_str(nieve.get(depth_k))
        q_raw = _clean_str(nieve.get(qual_k))
        d_min, d_max = _parse_depth_range(d_raw)
        is_closed = (
            (q_raw is not None and "cerrada" in q_raw.lower())
            or (d_raw is not None and "zona" in d_raw.lower() and d_min is None)
        )
        zones[z_slug] = ZoneSnow(
            slug=z_slug,
            name=z_name,
            depth_min_cm=d_min,
            depth_max_cm=d_max,
            quality=None if is_closed else _map_token(q_raw, _SNOW_QUALITY_MAP),
            quality_raw=q_raw,
            is_closed=is_closed,
        )

    # Lifts (remontes)
    # Cetursa XML quirks: @abiertos is stale (21) while actual lift entries are 23;
    # Cetursa's own website counts actual lift elements for total.
    lifts: dict[str, LiftStatus] = {}
    for key, val in remontes.items():
        if key.startswith("@") or not isinstance(val, dict):
            continue
        if "#text" not in val:
            continue
        lift_slug = _slugify(key)
        lift_name = _clean_str(val.get("@nombre")) or key
        lift_is_open, lift_state = _parse_lift_state(val.get("#text"))
        lifts[lift_slug] = LiftStatus(
            slug=lift_slug,
            name=lift_name,
            is_open=lift_is_open,
            status=lift_state,
            lift_type=_classify_lift_type(lift_slug, lift_name),
        )
    lifts_total = len(lifts) if lifts else _parse_int(remontes.get("@abiertos"))
    lifts_open = _parse_int(remontes.get("@totalremontesabiertos"))
    lifts_forecast = _parse_int(remontes.get("@totalremontesprevision"))
    if lifts_forecast is None and lifts:
        lifts_forecast = sum(1 for lf in lifts.values() if lf.status in ("open", "forecast"))

    # Pistes (pistas)
    pistes: list[PisteStatus] = []
    by_diff: dict[str, dict[str, int]] = {}
    by_zone: dict[str, dict[str, Any]] = {}

    paginas = (pistas_root.get("paginas") or {}).get("pagina") or []
    if isinstance(paginas, dict):
        paginas = [paginas]
    for pag in paginas:
        if not isinstance(pag, dict):
            continue
        z_entries = pag.get("zona") or []
        if isinstance(z_entries, dict):
            z_entries = [z_entries]
        for z_obj in z_entries:
            if not isinstance(z_obj, dict):
                continue
            z_name = _clean_str(z_obj.get("@nombre")) or "Unknown"
            z_bucket = by_zone.setdefault(
                z_name, {"open": 0, "total": 0, "by_difficulty": {}}
            )
            for p_key, p_val in z_obj.items():
                if p_key.startswith("@") or not isinstance(p_val, dict):
                    continue
                p_name = _clean_str(p_val.get("@nombre")) or p_key
                diff_code = (_clean_str(p_val.get("@dificultad")) or "").upper()
                diff = _DIFFICULTY_MAP.get(diff_code, "special")
                p_open, p_state = _parse_piste_state(p_val.get("@estado"))
                sec_total = 0
                sec_open = 0
                for sk, sv in p_val.items():
                    if sk.startswith("@"):
                        continue
                    sec_total += 1
                    if isinstance(sv, dict):
                        if _parse_bool(sv.get("#text")):
                            sec_open += 1
                    elif _parse_bool(sv):
                        sec_open += 1
                if sec_total == 0:
                    sec_total = 1
                    sec_open = 1 if p_open else 0
                pistes.append(
                    PisteStatus(
                        slug=_slugify(p_key),
                        name=p_name,
                        zone=z_name,
                        difficulty=diff,
                        is_open=p_open,
                        status=p_state,
                        sections_open=sec_open,
                        sections_total=sec_total,
                    )
                )
                d_stat = by_diff.setdefault(diff, {"open": 0, "total": 0})
                d_stat["total"] += 1
                if p_open:
                    d_stat["open"] += 1
                z_bucket["total"] += 1
                if p_open:
                    z_bucket["open"] += 1
                zd = z_bucket["by_difficulty"].setdefault(diff, {"open": 0, "total": 0})
                zd["total"] += 1
                if p_open:
                    zd["open"] += 1

    pistes_total = _parse_int(pistas_root.get("@abiertas")) or (len(pistes) if pistes else None)
    pistes_open = _parse_int(pistas_root.get("@totalpistasabiertas"))
    pistes_forecast = _parse_int(pistas_root.get("@totalpistasprevision"))

    # Weather (meteorologia)
    m_pages = (meteo_root.get("paginas") or {}).get("pagina") or []
    if isinstance(m_pages, dict):
        m_pages = [m_pages]
    m0 = m_pages[0] if len(m_pages) > 0 and isinstance(m_pages[0], dict) else {}
    m1 = m_pages[1] if len(m_pages) > 1 and isinstance(m_pages[1], dict) else {}
    m2 = m_pages[2] if len(m_pages) > 2 and isinstance(m_pages[2], dict) else {}

    weather: dict[str, AltitudeWeather] = {
        "veleta": AltitudeWeather(
            slug="veleta",
            name="Veleta",
            elevation_m=3300,
            temperature_c=_parse_float(m0.get("temperaturaveleta")),
            wind_kmh=_parse_float(m0.get("vientoveleta")),
            wind_direction=None,
            visibility=_map_token(_clean_str(m0.get("visibilidadveleta")), _VISIBILITY_MAP),
            visibility_raw=_clean_str(m0.get("visibilidadveleta")),
            sky=_map_token(_clean_str(m0.get("estadocieloveleta")), _SKY_MAP),
            sky_raw=_clean_str(m0.get("estadocieloveleta")),
        ),
        "borreguiles": AltitudeWeather(
            slug="borreguiles",
            name="Borreguiles",
            elevation_m=2650,
            temperature_c=_parse_float(m0.get("temperaturaborreguiles")),
            wind_kmh=_parse_float(m0.get("vientoborreguiles")),
            wind_direction=_clean_str(m2.get("direccionborreguiles")),
            visibility=_map_token(_clean_str(m0.get("visibilidadborreguiles")), _VISIBILITY_MAP),
            visibility_raw=_clean_str(m0.get("visibilidadborreguiles")),
            sky=_map_token(_clean_str(m0.get("estadocieloborreguiles")), _SKY_MAP),
            sky_raw=_clean_str(m0.get("estadocieloborreguiles")),
            forecast_min_c=_parse_float(m0.get("mintemperaturaprevistaborreguiles")),
            forecast_max_c=_parse_float(m0.get("maxtemperaturaprevistaborreguiles")),
        ),
        "pradollano": AltitudeWeather(
            slug="pradollano",
            name="Pradollano",
            elevation_m=2100,
            temperature_c=_parse_float(m0.get("temperaturapradollano")),
            wind_kmh=_parse_float(m0.get("vientopradollano")),
            wind_direction=_clean_str(m2.get("direccionpradollano")),
            visibility=_map_token(_clean_str(m0.get("visibilidadpradollano")), _VISIBILITY_MAP),
            visibility_raw=_clean_str(m0.get("visibilidadpradollano")),
            sky=_map_token(_clean_str(m0.get("estadocielopradollano")), _SKY_MAP),
            sky_raw=_clean_str(m0.get("estadocielopradollano")),
            forecast_min_c=_parse_float(m0.get("mintemperaturaprevistapradollano")),
            forecast_max_c=_parse_float(m0.get("maxtemperaturaprevistapradollano")),
        ),
    }

    avalanche_risk = _parse_int(m2.get("riesgoavalancha"))
    text_forecasts: list[dict[str, str | None]] = []
    for day_idx, src in ((0, m0), (1, m1), (2, m1), (3, m1)):
        txt = _clean_str(src.get(f"textoprevision{day_idx}dia"))
        sky_r = _clean_str(src.get(f"estadocieloprevision{day_idx}dia"))
        if txt or sky_r:
            text_forecasts.append(
                {
                    "day_offset": str(day_idx),
                    "sky": _map_token(sky_r, _SKY_MAP),
                    "sky_raw": sky_r,
                    "text": txt,
                }
            )

    # Parkings
    parkings: dict[str, ParkingStatus] = {}
    for pk_key, pk_val in parkings_root.items():
        if pk_key.startswith("@") or not isinstance(pk_val, dict):
            continue
        slug = _slugify(pk_key)
        st_raw = _clean_str(pk_val.get("@estado"))
        parkings[slug] = ParkingStatus(
            slug=slug,
            name=_clean_str(pk_val.get("@nombre")) or pk_key,
            zone=_clean_str(pk_val.get("@zona")),
            status=_map_token(st_raw, _STATUS_MAP, default="unknown"),
            status_raw=st_raw,
            hours=_clean_str(pk_val.get("@horario")),
            total_spaces=_parse_int(pk_val.get("@numplazastotales")),
            free_spaces=_parse_int(pk_val.get("@numplazaslibres")),
            has_ev_charging=_parse_bool(pk_val.get("@tienecargaelectrica")),
            ev_spaces=_parse_int(pk_val.get("@plazaselectricas")),
        )

    # Activities
    activities: dict[str, ActivityStatus] = {}
    for act_key, act_val in actividades_root.items():
        if act_key.startswith("@") or not isinstance(act_val, dict):
            continue
        slug = _slugify(act_key)
        activities[slug] = ActivityStatus(
            slug=slug,
            name=_clean_str(act_val.get("@nombre")) or act_key,
            is_open=_parse_bool(act_val.get("#text")),
        )

    return ResortReport(
        name=name,
        updated_date=_clean_str(general.get("fecha")),
        updated_time=_clean_str(general.get("hora")),
        status=status,
        status_raw=status_raw,
        opening_message=_clean_str(general.get("textoprevisionapertura")),
        snow_min_cm=_parse_int(nieve.get("espesorminimo")),
        snow_max_cm=_parse_int(nieve.get("espesormaximo")),
        snow_quality=snow_quality,
        snow_quality_raw=snow_quality_raw,
        vertical_drop_m=_parse_int(nieve.get("desnivel")),
        skiable_length_m=_parse_int(nieve.get("longitud")),
        uv_index=_parse_int(nieve.get("indiceuv")),
        zones=zones,
        lifts_open=lifts_open,
        lifts_forecast=lifts_forecast,
        lifts_total=lifts_total,
        lifts=lifts,
        pistes_open=pistes_open,
        pistes_forecast=pistes_forecast,
        pistes_total=pistes_total,
        skiable_km_open=_parse_distance_km(pistas_root.get("@kilometrosesquiables")),
        skiable_km_forecast=_parse_distance_km(pistas_root.get("@kilometrosesquiablesprevision")),
        skiable_km_total=_parse_distance_km(pistas_root.get("@numkilometros")),
        pistes=pistes,
        pistes_by_difficulty=by_diff,
        pistes_by_zone=by_zone,
        weather=weather,
        avalanche_risk=avalanche_risk,
        text_forecasts=text_forecasts,
        parkings=parkings,
        activities=activities,
        activities_open=sum(1 for a in activities.values() if a.is_open),
        activities_total=len(activities),
    )


def parse_resort_payload(
    payload: dict[str, Any], *, etag: str | None = None
) -> ResortSnapshot:
    """Parse raw JSON from `/umbraco/api/parte/previsiones` into a ResortSnapshot."""
    partes = payload.get("Partes")
    if not isinstance(partes, list) or not partes:
        raise ResortApiError("Snow report payload missing 'Partes' list")

    parsed: list[ResortReport] = []
    for item in partes:
        if not isinstance(item, dict):
            continue
        body = _extract_parte_body(item)
        if body is None:
            continue
        parsed.append(_parse_single_report(str(item.get("Name") or "Hoy"), body))

    if not parsed:
        raise ResortApiError("No parseable partenieve/partenieve2025 block in payload")

    return ResortSnapshot(
        today=parsed[0],
        forecast=parsed[1] if len(parsed) > 1 else None,
        etag=etag,
        fetched_at=datetime.now(UTC),
    )


class ResortClient:
    """Async HTTP client for Cetursa's snow report endpoint with ETag support."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        url: str = RESORT_REPORT_URL,
    ) -> None:
        self._session = session
        self._url = url
        self._etag: str | None = None

    @property
    def etag(self) -> str | None:
        return self._etag

    async def fetch(self) -> ResortSnapshot | None:
        """Fetch latest snow report. Returns None on HTTP 304 Not Modified."""
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        }
        if self._etag:
            headers["If-None-Match"] = self._etag

        try:
            async with self._session.get(
                self._url,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status == 304:
                    return None
                if resp.status != 200:
                    raise ResortApiError(f"Unexpected HTTP {resp.status} from snow report API")
                new_etag = resp.headers.get("ETag")
                data = await resp.json(content_type=None)
        except ResortApiError:
            raise
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise ResortApiError(f"Failed fetching snow report: {err}") from err

        if not isinstance(data, dict):
            raise ResortApiError("Snow report JSON root is not an object")

        self._etag = new_etag
        return parse_resort_payload(data, etag=new_etag)
