# HANS — Home Assistant Nevada Sierra

Architecture and technical reference for the **HANS** (`custom_components/hans`) Home Assistant integration and bundled iPad Lovelace cards.

## Goals
- Provide real-time Sierra Nevada resort conditions, skipass busyness & dynamic pricing, DGT road status + optional route ETA, multi-altitude snowfall forecasts, and live mountain webcams inside Home Assistant.
- Record all time-series metrics cleanly through Home Assistant's native Recorder & Long-Term Statistics (LTS) for charting and automation.
- Keep zero compiled/C-extension dependencies so the integration installs cleanly on any Home Assistant OS / Container / Core host via HACS.
- Isolate each upstream data source in its own `DataUpdateCoordinator` so a failure in one API never degrades the others.

## Data Sources & Contracts

### 1. Resort Snow Report (`ResortCoordinator`, default 5 min)
- **Endpoint**: `GET https://umb.sierranevada.es/umbraco/api/parte/previsiones`
- **Auth**: None. Supports conditional GET via `ETag` / `If-None-Match` (`304 Not Modified`).
- **Payload**: `{"Partes": [{"Name": "Hoy", "Parte": {...}}, {"Name": "Previsión", "Parte": {...}}]}`
  - Inner key may be `partenieve` or `partenieve2025` (checked in order).
  - Normalizations handled in `api/resort.py`:
    - Inverted totals: `@abiertos` holds total lift/piste count; `@totalremontesabiertos` / `@totalpistasabiertas` hold actual open counts.
    - Mixed units and decimal separators: `"0 m"` vs `"3,7 Km"` vs `"112.54"`.
    - Trailing whitespace (`"Polvo     "`, `"N  "`), string booleans (`"True"` / `"False"`).
    - Missing/blank values kept as `None` (never coerced to `0`).
    - Spanish status/sky/visibility/snow-quality values normalized to canonical enum slugs while retaining Spanish originals in attributes.

### 2. Skipass Busyness & Dynamic Pricing (`SkipassCoordinator`, default 15 min)
- **Endpoint**: `POST https://centrocomercio.sierranevada.es/api/becarttable/fetchTasksTableData`
- **Auth**: None.
- **Self-healing discovery**: Resolves product metadata via `POST /api/bhps/getRegisteredCompleteUrl` (`{"path": "en/one-or-consecutive-days-skipass"}`) → `POST /api/becat/fetchCatalogProductModel`, caching the product lite and Adult beneficiary GUID in memory (refreshing automatically if a fetch fails).
- **Horizon**: 30 consecutive days starting from Europe/Madrid today (`numDays=1`, 1× Adult).
- **Exact vs derived metrics**:
  - `remaining` (exact integer remaining passes) and `occupancy_pct` (`100 - RemainingPercentage`, exact integer %) are exposed as primary measurements.
  - Because `RemainingPercentage` is integer-floored (`floor(remaining / cap * 100)`), `estimated_capacity` and `estimated_sold` are computed conservatively only when `1 <= RemainingPercentage <= 99` (and kept `None` otherwise to avoid fabricated precision).
- **Price-change tracking**: Persists the last-seen 30-day `{date: {price, remaining, occupancy_pct}}` map in HA `.storage` (`hans.<entry_id>.skipass_history`) so price changes are detected across restarts and emitted as `hans_price_changed` HA bus events.

### 3. DGT Road Status (`TrafficCoordinator`, default 5 min)
- **Endpoint**: `GET https://nap.dgt.es/datex2/v3/dgt/SituationPublication/datex2_v36.xml`
- **Auth**: None (Spanish Dirección General de Tráfico national DATEX II v3.6 feed).
- **Parsing**: Stdlib `xml.etree.ElementTree` (namespace-agnostic local-name helpers; no `lxml` required).
- **Sierra Nevada A-395 corridor accuracy**:
  - Splits A-395 into **resort access (PK ≤ 32.5, Granada → Pradollano)** vs **upper pass (PK > 32.5, Hoya de la Mora)** so routine winter closures above Pradollano do not false-alarm resort access.
  - Classifies `WinterDrivingManagement` (`winterEquipmentManagementType`: `useSnowChainsOrTyres`, `useSnowChains`, `useWinterTyres`) into `chains_required: bool` and DGT winter levels (`none` / `green` / `yellow` / `red` / `black`).
  - Distinguishes passenger-car closures (`anyVehicle` / unspecified) from heavy-vehicle/bus-only restrictions (`doNotUseSpecifiedLanesOrCarriageways` for `heavyVehicle`/`bus`).
  - Preserves `verify: bool` for unrecognized winter/condition types or closures without a published diversion.
- **Pure-Python Route Projection (`api/geometry.py`)**:
  - Local tangent-plane (equirectangular with cos(lat₀) scaling at southern Spain ~37°N) point-to-segment distance and arc-length projection, matching UTM30N within <1% over Andalusia distances with zero C/geo dependencies.
  - Groups on-route DGT records into disruptions by road + overlapping PK intervals (or 800 m along-route buckets when PK is absent).

### 4. Bidirectional Route ETA (`RouteCoordinator`, optional, default 30 min or manual)
- **Endpoint**: `POST https://routes.googleapis.com/directions/v2:computeRoutes` (`TRAFFIC_AWARE`)
- **Config**: Optional in Config/Options Flow (Origin lat/lon + label + Google Routes API key).
- **Caching**: Stores decoded bidirectional polylines (`Origin → Pradollano` and `Pradollano → Origin`) + metadata in HA `.storage` (`hans.<entry_id>.routes`) so `TrafficCoordinator` projects fresh DGT incidents onto both directions every 5 minutes without incurring Google API charges.
- **On-demand refresh**: `hans.refresh_route` service and `button.hans_refresh_route` entity.

### 5. Multi-Altitude Weather & Snowfall Forecast (`ForecastCoordinator`, default 30 min)
- **Endpoint**: Single batched `GET https://api.open-meteo.com/v1/forecast` across 3 coordinates/elevations:
  - **Pradollano** (2,100 m): `37.0977, -3.3973`
  - **Borreguiles** (2,650 m): `37.0816, -3.3812`
  - **Veleta** (3,300 m): `37.0561, -3.3658`
- **Auth**: None.
- **Outputs**: 3 native HA `weather` entities (hourly + daily forecasts) plus dedicated snowfall (next 24h, 72h, 7d), freezing level (m), and peak wind gust sensors.

### 6. Live Mountain Webcams (`camera.py`)
- 22 live JPEG endpoints (1 Cetursa Pradollano + 21 Feratel hotspots across Borreguiles, Veleta 3,030 m, Laguna, Loma de Dílar, El Río, Mirlo Blanco).
- 5 hero webcams enabled by default; remaining 17 registered with `entity_registry_enabled_default=False`.
- Fetched on demand via HA's async HTTP session (no idle background polling).

## Frontend (Bundled Lovelace Cards)
- Auto-registered ES module at `/hans/hans-cards.js` via `StaticPathConfig` + Lovelace frontend resource registration.
- Zero external JS runtime dependencies (pure Web Components + HA CSS custom properties for native light/dark theme parity).
- 5 modular cards:
  - `hans-overview-card`
  - `hans-busyness-card`
  - `hans-altitude-card`
  - `hans-lifts-card`
  - `hans-road-card`
- Turnkey iPad landscape dashboard at `dashboards/snow-house-ipad.yaml`.
