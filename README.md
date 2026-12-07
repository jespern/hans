# HANS — Home Assistant Nevada Sierra

A HACS-installable Home Assistant integration and bundled iPad Lovelace card suite for **Sierra Nevada (Granada, Spain)**.

Everything except optional live driving ETA works out of the box with **zero API keys** and **zero compiled dependencies**.

## Features

- **Resort Snow Report & Forecast** (`umb.sierranevada.es`, 5 min with `ETag`/`304`):
  - Resort status, open/forecast lifts, pistes, skiable km, min/max snow depth & quality, UV index, avalanche risk (`/5`), per-zone snow, and all 4 resort car parks (including live free spaces & EV chargers at Plaza Andalucía).
  - All **23 individual ski lifts** as `binary_sensor` entities (enabled by default for notifications and lift-open history).
  - Piste breakdown grouped by difficulty (`Green`, `Blue`, `Red`, `Black`, `Park`) and zone.
- **30-Day Skipass Busyness & Dynamic Pricing** (`centrocomercio.sierranevada.es`, 15 min):
  - Tracks 1-day Adult dynamic price (€), exact remaining passes, occupancy %, and conservative sold-pass estimates for **Today**, **Tomorrow**, **Next Saturday**, **Next Sunday**, plus the full 30-day calendar.
  - Emits `hans_price_changed` events on Home Assistant's event bus whenever an upcoming day's dynamic price moves (persisted across restarts).
- **DGT Road Status & Optional Bidirectional Route Watch** (`nap.dgt.es` DATEX II v3.6, 5 min):
  - Separates **A-395 resort access (PK ≤ 32.5, Granada → Pradollano)** from routine winter closures on the **upper pass (PK > 32.5, Hoya de la Mora)** so Pradollano access never false-alarms.
  - Classifies Spanish DGT winter levels (`none`, `green`, `yellow`, `red`, `black`) and mandatory snow chains (`WinterDrivingManagement` / `useSnowChainsOrTyres`) without confusing heavy-vehicle/bus bans for car closures.
  - Optional bidirectional **Origin ↔ Pradollano** live ETA & on-route DGT disruption clustering via Google Routes v2 (with configurable poll interval or manual-only refresh via `hans.refresh_route` / button).
- **Multi-Altitude Snowfall Forecasts** (Open-Meteo, 30 min):
  - Native HA `weather` entities (hourly + daily) and 24h / 72h / 7d snowfall cm, freezing level (`Cota 0°C`), and peak gusts across **Pradollano (2,100 m)**, **Borreguiles (2,650 m)**, and **Veleta (3,300 m)**.
- **22 Live Mountain Webcams** (Cetursa + Feratel):
  - 5 hero webcams enabled by default (Pradollano, Borreguiles, Veleta 3,030 m, Laguna, El Río); 17 additional angles opt-in via HA UI. Fetched on demand with zero idle polling.
- **Bundled iPad Lovelace Cards** (auto-registered at `/hans/hans-cards.js`):
  - `custom:hans-overview-card`
  - `custom:hans-busyness-card`
  - `custom:hans-altitude-card`
  - `custom:hans-lifts-card`
  - `custom:hans-road-card`
  - Plus a turnkey landscape iPad dashboard in [`dashboards/snow-house-ipad.yaml`](dashboards/snow-house-ipad.yaml).

## Installation (HACS)

1. Open **HACS → Integrations → ⋮ → Custom repositories**.
2. Add this repository URL with category **Integration**.
3. Install **HANS — Sierra Nevada** and restart Home Assistant.
4. Go to **Settings → Devices & Services → Add Integration → HANS — Sierra Nevada**.
   - Leave *Route Watch* unchecked for zero-config setup, or enable it with your origin coordinates and a Google Routes API key.
   - All polling intervals can be tuned later in **Configure (Options)**.

### Setting up the iPad Dashboard

HANS automatically registers `/hans/hans-cards.js` when Lovelace is in storage mode (if you use YAML mode, add `/hans/hans-cards.js` as a `module` resource).

Create a new dashboard in **Settings → Dashboards**, switch to **Raw configuration editor**, and paste [`dashboards/snow-house-ipad.yaml`](dashboards/snow-house-ipad.yaml).

## Example Automations

### Alert when an upcoming skipass price changes
```yaml
alias: Sierra Nevada skipass price change
trigger:
  - platform: event
    event_type: hans_price_changed
action:
  - action: notify.mobile_app_phone
    data:
      title: "Skipass price moved ({{ trigger.event.data.date }})"
      message: >
        €{{ trigger.event.data.old_price_eur }} → €{{ trigger.event.data.new_price_eur }}
        ({{ '%+.2f' | format(trigger.event.data.delta_eur) }}€ ·
        {{ trigger.event.data.occupancy_pct }}% busy)
```

### Alert when A-395 requires snow chains or closes
```yaml
alias: A-395 chains or closure alert
trigger:
  - platform: state
    entity_id:
      - binary_sensor.sierra_nevada_road_traffic_a_395_snow_chains_required
      - binary_sensor.sierra_nevada_road_traffic_a_395_access_closed
    to: "on"
action:
  - action: notify.mobile_app_phone
    data:
      title: "A-395 Sierra Nevada road alert"
      message: "{{ state_attr('sensor.sierra_nevada_road_traffic_a_395_access_status', 'summary') }}"
```

### Refresh live drive ETA right before leaving
```yaml
action: hans.refresh_route
```

## Development & Testing

See [`docs/DESIGN.md`](docs/DESIGN.md) for full architecture and API contracts.

```bash
python3.14 -m venv .venv
.venv/bin/pip install pytest pytest-asyncio pytest-homeassistant-custom-component PyTurboJPEG ruff mypy
.venv/bin/pytest
.venv/bin/ruff check custom_components tests
.venv/bin/mypy custom_components/hans
node --check custom_components/hans/frontend/hans-cards.js
```
