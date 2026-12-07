"""Pure-Python polyline decoding and local-tangent route projection.

Replaces heavy compiled geo wheels (shapely/pyproj) with standard-library math
accurate to <0.5% across Andalusia (~200 km around 37°N), keeping HANS zero-C-dep
for Home Assistant OS and Raspberry Pi installs.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

# WGS84 mean meridional & parallel radii in metres around 37°N
_METRES_PER_DEG_LAT = 110_975.0
_EQUATORIAL_M_PER_DEG = 111_319.49


def decode_polyline(encoded: str, precision: int = 5) -> list[tuple[float, float]]:
    """Decode a Google-encoded polyline into [(lon, lat), ...] pairs."""
    factor = float(10**precision)
    index = 0
    lat = 0
    lng = 0
    coords: list[tuple[float, float]] = []
    length = len(encoded)

    while index < length:
        for is_lat in (True, False):
            shift = 0
            result = 0
            while True:
                b = ord(encoded[index]) - 63
                index += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            delta = ~(result >> 1) if (result & 1) else (result >> 1)
            if is_lat:
                lat += delta
            else:
                lng += delta
        coords.append((lng / factor, lat / factor))
    return coords


@dataclass(frozen=True, slots=True)
class ProjectedRoute:
    """A polyline projected onto a local tangent plane in metres."""

    lat0: float
    lon0: float
    m_per_deg_lon: float
    points: list[tuple[float, float]]  # [(x_m, y_m), ...]
    cum_lengths: list[float]  # cumulative arc-length at each vertex
    total_length_m: float
    bbox: tuple[float, float, float, float]  # (min_lon, min_lat, max_lon, max_lat)

    def to_xy(self, lon: float, lat: float) -> tuple[float, float]:
        """Project a (lon, lat) point into local plane metres."""
        return (
            (lon - self.lon0) * self.m_per_deg_lon,
            (lat - self.lat0) * _METRES_PER_DEG_LAT,
        )

    def in_bbox(self, lon: float, lat: float) -> bool:
        """Fast bounding-box rejection test (padded by ~5 km)."""
        mnlon, mnlat, mxlon, mxlat = self.bbox
        return mnlon <= lon <= mxlon and mnlat <= lat <= mxlat

    def distance_and_position(self, lon: float, lat: float) -> tuple[float, float]:
        """Return (distance_to_route_m, arc_length_from_origin_m)."""
        if not self.points:
            return (math.inf, 0.0)
        px, py = self.to_xy(lon, lat)
        if len(self.points) == 1:
            ax, ay = self.points[0]
            return (math.hypot(px - ax, py - ay), 0.0)

        best_d2 = math.inf
        best_pos = 0.0
        pts = self.points
        cums = self.cum_lengths

        for i in range(len(pts) - 1):
            ax, ay = pts[i]
            bx, by = pts[i + 1]
            dx = bx - ax
            dy = by - ay
            seg_len2 = dx * dx + dy * dy
            if seg_len2 <= 1e-12:
                t = 0.0
                cx, cy = ax, ay
            else:
                t = ((px - ax) * dx + (py - ay) * dy) / seg_len2
                if t < 0.0:
                    t = 0.0
                elif t > 1.0:
                    t = 1.0
                cx = ax + t * dx
                cy = ay + t * dy
            d2 = (px - cx) * (px - cx) + (py - cy) * (py - cy)
            if d2 < best_d2:
                best_d2 = d2
                seg_len = cums[i + 1] - cums[i]
                best_pos = cums[i] + t * seg_len

        return (math.sqrt(best_d2), best_pos)


def project_route(
    coords: list[tuple[float, float]], bbox_pad_deg: float = 0.05
) -> ProjectedRoute:
    """Build a ProjectedRoute from [(lon, lat), ...] coordinates."""
    if not coords:
        return ProjectedRoute(
            lat0=37.0,
            lon0=-3.5,
            m_per_deg_lon=_EQUATORIAL_M_PER_DEG * math.cos(math.radians(37.0)),
            points=[],
            cum_lengths=[],
            total_length_m=0.0,
            bbox=(0.0, 0.0, 0.0, 0.0),
        )

    lons = [c[0] for c in coords]
    lats = [c[1] for c in coords]
    lon0 = 0.5 * (min(lons) + max(lons))
    lat0 = 0.5 * (min(lats) + max(lats))
    m_per_deg_lon = _EQUATORIAL_M_PER_DEG * math.cos(math.radians(lat0))

    points: list[tuple[float, float]] = [
        ((lon - lon0) * m_per_deg_lon, (lat - lat0) * _METRES_PER_DEG_LAT)
        for lon, lat in coords
    ]
    cum_lengths: list[float] = [0.0]
    total = 0.0
    for i in range(1, len(points)):
        dx = points[i][0] - points[i - 1][0]
        dy = points[i][1] - points[i - 1][1]
        total += math.hypot(dx, dy)
        cum_lengths.append(total)

    bbox = (
        min(lons) - bbox_pad_deg,
        min(lats) - bbox_pad_deg,
        max(lons) + bbox_pad_deg,
        max(lats) + bbox_pad_deg,
    )
    return ProjectedRoute(
        lat0=lat0,
        lon0=lon0,
        m_per_deg_lon=m_per_deg_lon,
        points=points,
        cum_lengths=cum_lengths,
        total_length_m=total,
        bbox=bbox,
    )
