"""Constants for HANS (Home Assistant Nevada Sierra)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

DOMAIN: Final = "hans"
NAME: Final = "HANS — Sierra Nevada"
MANUFACTURER: Final = "Cetursa Sierra Nevada / HANS"

# Events & services
EVENT_PRICE_CHANGED: Final = "hans_price_changed"
SERVICE_REFRESH_ROUTE: Final = "refresh_route"

# Config & options keys
CONF_RESORT_SCAN_INTERVAL: Final = "resort_scan_interval"
CONF_SKIPASS_SCAN_INTERVAL: Final = "skipass_scan_interval"
CONF_TRAFFIC_SCAN_INTERVAL: Final = "traffic_scan_interval"
CONF_FORECAST_SCAN_INTERVAL: Final = "forecast_scan_interval"
CONF_ROUTE_SCAN_INTERVAL: Final = "route_scan_interval"

CONF_ROUTE_ENABLED: Final = "route_enabled"
CONF_ROUTE_DIRECTION: Final = "route_direction"
CONF_ORIGIN_NAME: Final = "origin_name"
CONF_ORIGIN_LAT: Final = "origin_lat"
CONF_ORIGIN_LON: Final = "origin_lon"
CONF_DEST_NAME: Final = "dest_name"
CONF_DEST_LAT: Final = "dest_lat"
CONF_DEST_LON: Final = "dest_lon"
CONF_GOOGLE_API_KEY: Final = "google_api_key"
CONF_ROUTE_THRESHOLD_M: Final = "route_threshold_m"

ROUTE_DIRECTION_BOTH: Final = "both"
ROUTE_DIRECTION_TO: Final = "to"
ROUTE_DIRECTION_FROM: Final = "from"

# Default polling intervals (seconds)
DEFAULT_RESORT_SCAN_INTERVAL: Final = 300  # 5 min (ETag conditional GET)
DEFAULT_SKIPASS_SCAN_INTERVAL: Final = 900  # 15 min
DEFAULT_TRAFFIC_SCAN_INTERVAL: Final = 300  # 5 min
DEFAULT_FORECAST_SCAN_INTERVAL: Final = 1800  # 30 min
DEFAULT_ROUTE_SCAN_INTERVAL: Final = 1800  # 30 min (0 = manual only)
DEFAULT_ROUTE_THRESHOLD_M: Final = 250
DEFAULT_ORIGIN_NAME: Final = "Home"
DEFAULT_DEST_NAME: Final = "Pradollano"

# Coordinates (lat, lon)
PRADOLLANO_COORDS: Final[tuple[float, float]] = (37.0977, -3.3973)
BORREGUILES_COORDS: Final[tuple[float, float]] = (37.0816, -3.3812)
VELETA_COORDS: Final[tuple[float, float]] = (37.0561, -3.3658)

# A-395 kilometer point boundary between resort access (Granada -> Pradollano)
# and the upper pass above Pradollano (Hoya de la Mora / Veleta, PK 32.5+).
A395_PRADOLLANO_MAX_PK: Final = 32.5

# Upstream URLs
RESORT_REPORT_URL: Final = "https://umb.sierranevada.es/umbraco/api/parte/previsiones"
SHOP_BASE_URL: Final = "https://centrocomercio.sierranevada.es"
SHOP_SKIPASS_SEO_PATH: Final = "en/one-or-consecutive-days-skipass"
SHOP_DEFAULT_PRODUCT_ID: Final = "1c51582f-0841-4e0b-8f15-7fca5c7d67b9"
SHOP_DEFAULT_PRODUCT_NAME: Final = "Forfait 1 día y días consecutivos"
SHOP_DEFAULT_ADULT_ID: Final = "8cb70cdf-9837-4ace-9331-5c29699fcaf1"
SHOP_DAYS_TO_SHOW: Final = 30
DGT_DATEX2_URL: Final = (
    "https://nap.dgt.es/datex2/v3/dgt/SituationPublication/datex2_v36.xml"
)
GOOGLE_ROUTES_URL: Final = "https://routes.googleapis.com/directions/v2:computeRoutes"
OPEN_METEO_URL: Final = "https://api.open-meteo.com/v1/forecast"

# Frontend card bundle
FRONTEND_URL_BASE: Final = "/hans"
FRONTEND_CARD_FILENAME: Final = "hans-cards.js"
FRONTEND_CARD_URL: Final = f"{FRONTEND_URL_BASE}/{FRONTEND_CARD_FILENAME}"

# Device identifiers (suffixes paired with entry_id)
DEVICE_RESORT: Final = "resort"
DEVICE_SKIPASS: Final = "skipass"
DEVICE_WEATHER: Final = "weather"
DEVICE_TRAFFIC: Final = "traffic"
DEVICE_WEBCAMS: Final = "webcams"

USER_AGENT: Final = "HANS-HomeAssistant/0.1 (+https://github.com/hans-sierra-nevada)"


@dataclass(frozen=True, slots=True)
class WebcamSpec:
    """Definition of a live Sierra Nevada mountain webcam."""

    slug: str
    name: str
    area: str
    elevation_m: int | None
    image_url: str
    enabled_by_default: bool = False


WEBCAMS: Final[tuple[WebcamSpec, ...]] = (
    # 5 Hero webcams (enabled by default)
    WebcamSpec(
        slug="pradollano",
        name="Pradollano (2,100 m)",
        area="Pradollano",
        elevation_m=2100,
        image_url="https://recursos.sierranevada.es/_extras/fotos_camaras/pradollano/snap_c1.jpg",
        enabled_by_default=True,
    ),
    WebcamSpec(
        slug="borreguiles",
        name="Borreguiles (2,650 m)",
        area="Borreguiles",
        elevation_m=2650,
        image_url="https://wtvhspt.feratel.com/hotspot/35/15111/1.jpeg?design=v5&dcsdesign=feratel4",
        enabled_by_default=True,
    ),
    WebcamSpec(
        slug="veleta_upper",
        name="Veleta Upper Chairlift (3,030 m)",
        area="Veleta",
        elevation_m=3030,
        image_url="https://webtvhotspot.feratel.com/hotspot/35/15112/0.jpeg?design=v3",
        enabled_by_default=True,
    ),
    WebcamSpec(
        slug="laguna_lower",
        name="Laguna Lower Chairlift",
        area="Laguna",
        elevation_m=2600,
        image_url="https://wtvhspt.feratel.com/hotspot/35/15110/2.jpeg?design=v5&dcsdesign=feratel4",
        enabled_by_default=True,
    ),
    WebcamSpec(
        slug="el_rio",
        name="El Río Ski Run",
        area="El Río",
        elevation_m=2350,
        image_url="https://webtvhotspot.feratel.com/hotspot/35/15114/5.jpeg?design=v3",
        enabled_by_default=True,
    ),
    # Secondary angles (disabled by default; one-click enable in HA UI)
    WebcamSpec(
        slug="la_visera",
        name="La Visera Ski Run (2,750 m)",
        area="Borreguiles",
        elevation_m=2750,
        image_url="https://wtvhspt.feratel.com/hotspot/35/15111/0.jpeg?design=v5&dcsdesign=feratel4",
    ),
    WebcamSpec(
        slug="granados_morillas",
        name="Granados–Morillas Runs (2,800 m)",
        area="Borreguiles",
        elevation_m=2800,
        image_url="https://wtvhspt.feratel.com/hotspot/35/15111/2.jpeg?design=v5&dcsdesign=feratel4",
    ),
    WebcamSpec(
        slug="rebeco_zorro",
        name="Rebeco & Zorro Runs (2,900 m)",
        area="Borreguiles",
        elevation_m=2900,
        image_url="https://wtvhspt.feratel.com/hotspot/35/15111/3.jpeg?design=v5&dcsdesign=feratel4",
    ),
    WebcamSpec(
        slug="alpine_garden",
        name="Alpine Garden – Magic Carpets",
        area="Borreguiles",
        elevation_m=2650,
        image_url="https://wtvhspt.feratel.com/hotspot/35/15111/4.jpeg?design=v5&dcsdesign=feratel4",
    ),
    WebcamSpec(
        slug="views_of_borreguiles",
        name="Views of Borreguiles",
        area="Veleta",
        elevation_m=2950,
        image_url="https://wtvhspt.feratel.com/hotspot/35/15112/1.jpeg?design=v5&dcsdesign=feratel4",
    ),
    WebcamSpec(
        slug="montebajo",
        name="Montebajo Area",
        area="Loma de Dílar",
        elevation_m=2550,
        image_url="https://wtvhspt.feratel.com/hotspot/35/15113/0.jpeg?design=v5&dcsdesign=feratel4",
    ),
    WebcamSpec(
        slug="prado_monjas",
        name="Prado de las Monjas Area",
        area="Loma de Dílar",
        elevation_m=2450,
        image_url="https://wtvhspt.feratel.com/hotspot/35/15113/1.jpeg?design=v5&dcsdesign=feratel4",
    ),
    WebcamSpec(
        slug="universiada",
        name="Universiada Ski Run",
        area="Loma de Dílar",
        elevation_m=2500,
        image_url="https://wtvhspt.feratel.com/hotspot/35/15113/2.jpeg?design=v5&dcsdesign=feratel4",
    ),
    WebcamSpec(
        slug="villen",
        name="Villén Ski Run",
        area="Loma de Dílar",
        elevation_m=2400,
        image_url="https://wtvhspt.feratel.com/hotspot/35/15113/3.jpeg?design=v5&dcsdesign=feratel4",
    ),
    WebcamSpec(
        slug="parador",
        name="Parador Area",
        area="Parador",
        elevation_m=2350,
        image_url="https://wtvhspt.feratel.com/hotspot/35/15113/5.jpeg?design=v5&dcsdesign=feratel4",
    ),
    WebcamSpec(
        slug="artesillas",
        name="Artesillas Ski Run",
        area="Laguna",
        elevation_m=2700,
        image_url="https://wtvhspt.feratel.com/hotspot/35/15110/1.jpeg?design=v5&dcsdesign=feratel4",
    ),
    WebcamSpec(
        slug="la_trucha",
        name="La Trucha Ski Run",
        area="Laguna",
        elevation_m=2750,
        image_url="https://wtvhspt.feratel.com/hotspot/35/15110/4.jpeg?design=v5&dcsdesign=feratel4",
    ),
    WebcamSpec(
        slug="tajos_virgen",
        name="Tajos de la Virgen",
        area="Laguna",
        elevation_m=2850,
        image_url="https://webtvhotspot.feratel.com/hotspot/35/15110/2.jpeg?design=v3",
    ),
    WebcamSpec(
        slug="mirlo_blanco",
        name="Mirlo Blanco",
        area="Pradollano",
        elevation_m=2100,
        image_url="https://wtvhspt.feratel.com/hotspot/35/15114/0.jpeg?design=v5&dcsdesign=feratel4",
    ),
    WebcamSpec(
        slug="mirlo_sledge",
        name="Mirlo Sledge",
        area="Pradollano",
        elevation_m=2100,
        image_url="https://wtvhspt.feratel.com/hotspot/35/15114/1.jpeg?design=v5&dcsdesign=feratel4",
    ),
    WebcamSpec(
        slug="doughnuts_sleds",
        name="Doughnuts and Sleds",
        area="Pradollano",
        elevation_m=2100,
        image_url="https://wtvhspt.feratel.com/hotspot/35/15114/2.jpeg?design=v5&dcsdesign=feratel4",
    ),
    WebcamSpec(
        slug="borreguiles_alt",
        name="From Borreguiles (2,650 m)",
        area="Borreguiles",
        elevation_m=2650,
        image_url="https://wtvhspt.feratel.com/hotspot/35/15111/1.jpeg?&ap=1&design=v3",
    ),
)
