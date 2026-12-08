/**
 * HANS — Home Assistant Nevada Sierra
 * Bundled modular Lovelace cards for iPad wall displays and Home Assistant dashboards.
 * Zero external runtime dependencies; adapts natively to HA light and dark themes.
 */

const HANS_VERSION = "0.2.2";

const SHARED_STYLES = `
  :host {
    display: block;
    --hans-bg: var(--ha-card-background, var(--card-background-color, #1c1e26));
    --hans-surface: color-mix(in srgb, var(--primary-text-color, #fff) 6%, transparent);
    --hans-surface-strong: color-mix(in srgb, var(--primary-text-color, #fff) 11%, transparent);
    --hans-border: color-mix(in srgb, var(--primary-text-color, #fff) 10%, transparent);
    --hans-text: var(--primary-text-color, #f1f5f9);
    --hans-muted: var(--secondary-text-color, #94a3b8);
    --hans-accent: #38bdf8;
    --hans-green: #22c55e;
    --hans-blue: #3b82f6;
    --hans-amber: #f59e0b;
    --hans-red: #ef4444;
    --hans-slate: #475569;
    --hans-radius: var(--ha-card-border-radius, 14px);
    font-family: var(--primary-font-family, -apple-system, BlinkMacSystemFont, "SF Pro Display", "Segoe UI", Roboto, sans-serif);
    font-variant-numeric: tabular-nums;
    color: var(--hans-text);
  }
  ha-card {
    background: var(--hans-bg);
    border-radius: var(--hans-radius);
    padding: 18px 20px;
    box-sizing: border-box;
    width: 100%;
  }
  .hdr {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 14px;
    flex-wrap: wrap;
  }
  .title {
    font-size: 15px;
    font-weight: 600;
    letter-spacing: -0.01em;
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .sub {
    font-size: 12px;
    color: var(--hans-muted);
  }
  .pill {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.03em;
    text-transform: uppercase;
    background: var(--hans-surface);
    border: 1px solid var(--hans-border);
    white-space: nowrap;
  }
  .dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: currentColor;
    flex: none;
  }
  .pill.open, .pill.green { color: var(--hans-green); border-color: color-mix(in srgb, var(--hans-green) 35%, transparent); background: color-mix(in srgb, var(--hans-green) 12%, transparent); }
  .pill.forecast, .pill.standby_to_open, .pill.partial, .pill.restricted, .pill.yellow { color: var(--hans-amber); border-color: color-mix(in srgb, var(--hans-amber) 35%, transparent); background: color-mix(in srgb, var(--hans-amber) 12%, transparent); }
  .pill.closed, .pill.chains, .pill.red, .pill.black { color: var(--hans-red); border-color: color-mix(in srgb, var(--hans-red) 35%, transparent); background: color-mix(in srgb, var(--hans-red) 12%, transparent); }
  .pill.muted { color: var(--hans-muted); }
  .btn {
    appearance: none;
    border: 1px solid var(--hans-border);
    background: var(--hans-surface);
    color: var(--hans-text);
    border-radius: 999px;
    padding: 5px 12px;
    font-size: 12px;
    font-weight: 500;
    cursor: pointer;
    transition: background 120ms ease;
  }
  .btn:hover { background: var(--hans-surface-strong); }
  .btn.active {
    background: color-mix(in srgb, var(--hans-accent) 20%, transparent);
    border-color: color-mix(in srgb, var(--hans-accent) 50%, transparent);
    color: var(--hans-accent);
  }
  .empty {
    color: var(--hans-muted);
    font-size: 13px;
    padding: 12px 0;
  }
`;

function esc(val) {
  return String(val ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function getState(hass, entityId) {
  if (!hass || !entityId) return null;
  return hass.states[entityId] || null;
}

function numVal(stateObj) {
  if (!stateObj) return null;
  const s = stateObj.state;
  if (s === "unknown" || s === "unavailable" || s === "" || s == null) return null;
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
}

function strVal(stateObj) {
  if (!stateObj) return null;
  const s = stateObj.state;
  if (s === "unknown" || s === "unavailable" || s === "" || s == null) return null;
  return s;
}

function fmtDuration(minutes) {
  if (minutes == null || !Number.isFinite(minutes)) return "—";
  const m = Math.round(minutes);
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  const rem = m % 60;
  return rem ? `${h}h ${rem}m` : `${h}h`;
}

function fmtArrivalTime(minutes) {
  if (minutes == null || !Number.isFinite(minutes)) return null;
  const dt = new Date(Date.now() + Math.round(minutes) * 60_000);
  const hh = String(dt.getHours()).padStart(2, "0");
  const mm = String(dt.getMinutes()).padStart(2, "0");
  return `${hh}:${mm}`;
}

function fmtRelativeAge(isoStr) {
  if (!isoStr) return "";
  const ts = Date.parse(isoStr);
  if (Number.isNaN(ts)) return "";
  const diffMin = Math.max(0, Math.round((Date.now() - ts) / 60_000));
  if (diffMin < 1) return "just now";
  if (diffMin < 60) return `${diffMin}m ago`;
  const h = Math.floor(diffMin / 60);
  const m = diffMin % 60;
  return m ? `${h}h ${m}m ago` : `${h}h ago`;
}

function fmtTemp(v) {
  if (v == null || !Number.isFinite(v)) return "—";
  return `${Math.round(v)}°`;
}

function fmtEur(v) {
  if (v == null || !Number.isFinite(v)) return "—";
  return Number.isInteger(v) ? `€${v}` : `€${v.toFixed(2)}`;
}

function weatherSvg(cond, size = 24) {
  const c = cond || "cloudy";
  if (c === "sunny" || c === "clear") {
    return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <circle cx="12" cy="12" r="4.5" fill="#fbbf24"/>
      <g stroke="#fbbf24" stroke-width="1.8" stroke-linecap="round">
        <line x1="12" y1="2.5" x2="12" y2="5"/><line x1="12" y1="19" x2="12" y2="21.5"/>
        <line x1="2.5" y1="12" x2="5" y2="12"/><line x1="19" y1="12" x2="21.5" y2="12"/>
        <line x1="5.3" y1="5.3" x2="7.1" y2="7.1"/><line x1="16.9" y1="16.9" x2="18.7" y2="18.7"/>
        <line x1="18.7" y1="5.3" x2="16.9" y2="7.1"/><line x1="7.1" y1="16.9" x2="5.3" y2="18.7"/>
      </g>
    </svg>`;
  }
  if (c === "partlycloudy" || c === "partly_cloudy") {
    return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <circle cx="9.5" cy="9" r="3.6" fill="#fbbf24"/>
      <path d="M8.5 18h9a3.5 3.5 0 0 0 .4-6.98A4.8 4.8 0 0 0 8.6 9.9 3.6 3.6 0 0 0 8.5 18Z" fill="#cbd5e1"/>
    </svg>`;
  }
  if (c === "snowy" || c === "snowing" || c === "snowy-rainy") {
    return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path d="M7 14.5h10a3.3 3.3 0 0 0 .4-6.58A4.6 4.6 0 0 0 8.5 6.8 3.5 3.5 0 0 0 7 14.5Z" fill="#cbd5e1"/>
      <circle cx="8.5" cy="18.2" r="1.2" fill="#38bdf8"/>
      <circle cx="12" cy="19.5" r="1.2" fill="#38bdf8"/>
      <circle cx="15.5" cy="18.2" r="1.2" fill="#38bdf8"/>
    </svg>`;
  }
  if (c === "rainy" || c === "raining" || c === "pouring") {
    return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path d="M7 14.5h10a3.3 3.3 0 0 0 .4-6.58A4.6 4.6 0 0 0 8.5 6.8 3.5 3.5 0 0 0 7 14.5Z" fill="#94a3b8"/>
      <g stroke="#60a5fa" stroke-width="1.7" stroke-linecap="round">
        <line x1="9" y1="17" x2="8" y2="20"/><line x1="13" y1="17" x2="12" y2="20"/><line x1="17" y1="17" x2="16" y2="20"/>
      </g>
    </svg>`;
  }
  if (c === "fog") {
    return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <g stroke="#94a3b8" stroke-width="2" stroke-linecap="round">
        <line x1="4" y1="9" x2="20" y2="9"/><line x1="6" y1="13" x2="18" y2="13"/><line x1="4" y1="17" x2="16" y2="17"/>
      </g>
    </svg>`;
  }
  if (c === "lightning-rainy" || c === "storm") {
    return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path d="M7 14h10a3.3 3.3 0 0 0 .4-6.58A4.6 4.6 0 0 0 8.5 6.3 3.5 3.5 0 0 0 7 14Z" fill="#94a3b8"/>
      <polygon points="12.5,14.5 9.8,19 12.2,19 11.2,22.5 15,17.5 12.5,17.5" fill="#fbbf24"/>
    </svg>`;
  }
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" aria-hidden="true">
    <path d="M6.8 17h10.4a3.6 3.6 0 0 0 .4-7.18A5 5 0 0 0 8 8.6 3.8 3.8 0 0 0 6.8 17Z" fill="#94a3b8"/>
  </svg>`;
}

function humanizeStatus(s) {
  if (!s) return "Unknown";
  return s.replaceAll("_", " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

function ringSvg(value, max, color, label, sublabel) {
  const r = 28;
  const circ = 2 * Math.PI * r;
  const pct = max > 0 && value != null ? Math.max(0, Math.min(1, value / max)) : 0;
  const dash = circ * pct;
  const displayVal = value != null ? (Number.isInteger(value) ? value : value.toFixed(1)) : "—";
  return `
    <div class="ring-box">
      <svg viewBox="0 0 72 72" width="72" height="72" aria-hidden="true">
        <circle cx="36" cy="36" r="${r}" fill="none" stroke="var(--hans-surface-strong)" stroke-width="6"/>
        <circle cx="36" cy="36" r="${r}" fill="none" stroke="${color}" stroke-width="6"
          stroke-linecap="round"
          stroke-dasharray="${dash.toFixed(1)} ${circ.toFixed(1)}"
          transform="rotate(-90 36 36)"/>
        <text x="36" y="39" text-anchor="middle" fill="var(--hans-text)" font-size="15" font-weight="700">${esc(displayVal)}</text>
      </svg>
      <div class="ring-label">${esc(label)}</div>
      <div class="ring-sub">${esc(sublabel)}</div>
    </div>
  `;
}

// ============================================================================
// 1. HANS Overview Card
// ============================================================================

class HansOverviewCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
  }

  setConfig(config) {
    this._config = {
      title: "Sierra Nevada",
      status_entity: "sensor.sierra_nevada_resort_status",
      lifts_entity: "sensor.sierra_nevada_resort_lifts_open",
      pistes_entity: "sensor.sierra_nevada_resort_pistes_open",
      km_entity: "sensor.sierra_nevada_resort_skiable_distance",
      activities_entity: "sensor.sierra_nevada_resort_activities_open",
      snow_min_entity: "sensor.sierra_nevada_resort_snow_depth_min",
      snow_max_entity: "sensor.sierra_nevada_resort_snow_depth_max",
      snow_quality_entity: "sensor.sierra_nevada_resort_snow_quality",
      avalanche_entity: "sensor.sierra_nevada_resort_avalanche_risk",
      parking_entity: "sensor.sierra_nevada_resort_parking_plaza_andalucia_free_spaces",
      road_entity: "sensor.sierra_nevada_road_traffic_a_395_access_status",
      eta_entity: "sensor.sierra_nevada_road_traffic_drive_to_pradollano_eta",
      ...config,
    };
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() {
    return 4;
  }

  _render() {
    const h = this._hass;
    const c = this._config;
    if (!h) return;

    const statusObj = getState(h, c.status_entity);
    const status = strVal(statusObj) || "unknown";
    const attrs = statusObj?.attributes || {};

    const isStandby = status === "standby_to_open" || status === "forecast";
    const liftsOpen = isStandby
      ? (attrs.forecast_lifts_open ?? numVal(getState(h, c.lifts_entity)))
      : numVal(getState(h, c.lifts_entity));
    const liftsTotal = attrs.lifts_total ?? 23;
    const pistesOpen = isStandby
      ? (attrs.forecast_pistes_open ?? numVal(getState(h, c.pistes_entity)))
      : numVal(getState(h, c.pistes_entity));
    const pistesTotal = attrs.pistes_total ?? 139;
    const kmOpen = isStandby
      ? (attrs.forecast_skiable_km ?? numVal(getState(h, c.km_entity)))
      : numVal(getState(h, c.km_entity));
    const kmTotal = attrs.skiable_km_total ?? 112.5;
    const actsOpen = numVal(getState(h, c.activities_entity)) ?? attrs.activities_open;
    const actsTotal = attrs.activities_total ?? 13;

    const snowMin = numVal(getState(h, c.snow_min_entity));
    const snowMax = numVal(getState(h, c.snow_max_entity));
    const snowQual = strVal(getState(h, c.snow_quality_entity));
    const avy = numVal(getState(h, c.avalanche_entity));

    const parkObj = getState(h, c.parking_entity);
    const parkFree = numVal(parkObj);
    const parkTotal = parkObj?.attributes?.total_spaces ?? 2500;
    const parkStatus = parkObj?.attributes?.status;
    const parkEv = parkObj?.attributes?.ev_spaces;

    const roadObj = getState(h, c.road_entity);
    const roadStatus = strVal(roadObj);
    const etaMin = numVal(getState(h, c.eta_entity));

    const snowStr =
      snowMin != null && snowMax != null
        ? `${snowMin}–${snowMax} cm`
        : snowMax != null
          ? `${snowMax} cm`
          : "—";

    const updated =
      attrs.updated_date && attrs.updated_time
        ? `${attrs.updated_date} ${attrs.updated_time.slice(0, 5)}`
        : "";

    const forecastLine = !isStandby &&
      (attrs.forecast_pistes_open != null || attrs.forecast_skiable_km != null)
        ? `Tomorrow: ${attrs.forecast_lifts_open ?? "—"} lifts · ${attrs.forecast_pistes_open ?? "—"} pistes · ${attrs.forecast_skiable_km ?? "—"} km`
        : "";

    const parkPct =
      parkFree != null && parkTotal > 0
        ? Math.max(0, Math.min(100, Math.round(((parkTotal - parkFree) / parkTotal) * 100)))
        : null;

    this.shadowRoot.innerHTML = `
      <style>
        ${SHARED_STYLES}
        .rings {
          display: grid;
          grid-template-columns: repeat(4, 1fr);
          gap: 10px;
          margin: 14px 0;
        }
        @media (max-width: 420px) {
          .rings { grid-template-columns: repeat(2, 1fr); }
        }
        .ring-box {
          display: flex;
          flex-direction: column;
          align-items: center;
          padding: 12px 8px;
          border-radius: 12px;
          background: var(--hans-surface);
        }
        .ring-label { font-size: 12px; font-weight: 600; margin-top: 6px; }
        .ring-sub { font-size: 11px; color: var(--hans-muted); margin-top: 2px; }
        .meta-row {
          display: flex;
          flex-wrap: wrap;
          gap: 8px;
          margin-bottom: 10px;
        }
        .chip {
          flex: 1 1 110px;
          background: var(--hans-surface);
          border-radius: 10px;
          padding: 8px 12px;
          display: flex;
          flex-direction: column;
          gap: 2px;
        }
        .chip-k { font-size: 11px; color: var(--hans-muted); }
        .chip-v { font-size: 14px; font-weight: 600; }
        .park-row {
          margin-top: 10px;
          padding-top: 10px;
          border-top: 1px solid var(--hans-border);
          display: flex;
          flex-direction: column;
          gap: 6px;
        }
        .park-top {
          display: flex;
          justify-content: space-between;
          font-size: 12px;
          gap: 8px;
        }
        .bar-track {
          height: 6px;
          border-radius: 999px;
          background: var(--hans-surface-strong);
          overflow: hidden;
        }
        .bar-fill {
          height: 100%;
          border-radius: 999px;
          background: var(--hans-accent);
        }
        .notice {
          margin-top: 10px;
          font-size: 12px;
          color: var(--hans-muted);
          display: flex;
          justify-content: space-between;
          gap: 10px;
          flex-wrap: wrap;
        }
      </style>
      <ha-card>
        <div class="hdr">
          <div>
            <div class="title">${esc(c.title)}</div>
            ${updated ? `<div class="sub">Updated ${esc(updated)}</div>` : ""}
          </div>
          <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
            ${roadStatus ? `<span class="pill ${esc(roadStatus)}"><span class="dot"></span>A-395 ${esc(roadStatus)}${etaMin != null ? ` · ${fmtDuration(etaMin)}` : ""}</span>` : ""}
            <span class="pill ${esc(status)}"><span class="dot"></span>${esc(humanizeStatus(status))}</span>
          </div>
        </div>

        <div class="rings">
          ${ringSvg(liftsOpen, liftsTotal, isStandby ? "var(--hans-amber)" : "var(--hans-accent)", isStandby ? "Lifts (plan)" : "Lifts", `of ${liftsTotal}`)}
          ${ringSvg(pistesOpen, pistesTotal, isStandby ? "var(--hans-amber)" : "var(--hans-green)", isStandby ? "Pistes (plan)" : "Pistes", `of ${pistesTotal}`)}
          ${ringSvg(kmOpen, kmTotal, isStandby ? "var(--hans-amber)" : "#818cf8", isStandby ? "Km (plan)" : "Skiable km", `of ${kmTotal}`)}
          ${ringSvg(actsOpen, actsTotal, "#38bdf8", "Activities", `of ${actsTotal}`)}
        </div>

        <div class="meta-row">
          <div class="chip">
            <span class="chip-k">Snow depth</span>
            <span class="chip-v">${esc(snowStr)}${snowQual ? ` · ${esc(humanizeStatus(snowQual))}` : ""}</span>
          </div>
          <div class="chip">
            <span class="chip-k">Avalanche risk</span>
            <span class="chip-v">${avy != null ? `${avy} / 5` : "—"}</span>
          </div>
        </div>

        ${
          parkObj
            ? `<div class="park-row">
                <div class="park-top">
                  <span>Plaza Andalucía Parking${parkStatus ? ` (${esc(humanizeStatus(parkStatus))})` : ""}</span>
                  <span><strong>${parkFree != null ? parkFree.toLocaleString() : "—"}</strong> / ${parkTotal.toLocaleString()} free${parkEv ? ` · ${parkEv} EV` : ""}</span>
                </div>
                <div class="bar-track"><div class="bar-fill" style="width:${parkPct ?? 0}%"></div></div>
              </div>`
            : ""
        }

        ${
          attrs.opening_message || forecastLine
            ? `<div class="notice">
                <span>${esc(attrs.opening_message || "")}</span>
                <span>${esc(forecastLine)}</span>
              </div>`
            : ""
        }
      </ha-card>
    `;
  }
}

// ============================================================================
// 2. HANS Skipass Busyness & Pricing Card
// ============================================================================

class HansBusynessCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._range = 14;
    this._selectedDate = null;
  }

  setConfig(config) {
    this._config = {
      title: "Skipass Busyness & Pricing",
      calendar_entity: "sensor.sierra_nevada_skipass_30_day_price_busyness_calendar",
      today_price_entity: "sensor.sierra_nevada_skipass_today_price",
      today_occ_entity: "sensor.sierra_nevada_skipass_today_occupancy",
      sat_price_entity: "sensor.sierra_nevada_skipass_next_saturday_price",
      sat_occ_entity: "sensor.sierra_nevada_skipass_next_saturday_occupancy",
      days: 14,
      ...config,
    };
    this._range = this._config.days === 30 ? 30 : 14;
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() {
    return 4;
  }

  _occColor(pct) {
    if (pct == null) return "var(--hans-slate)";
    if (pct >= 80) return "var(--hans-red)";
    if (pct >= 50) return "var(--hans-amber)";
    return "#1e293b";
  }

  _render() {
    const h = this._hass;
    const c = this._config;
    if (!h) return;

    const cal = getState(h, c.calendar_entity);
    const allDays = cal?.attributes?.days || [];
    const changes = cal?.attributes?.recent_price_changes || [];
    const changeByDate = new Map(changes.map((x) => [x.date, x]));
    const days = allDays.slice(0, this._range);

    if (!days.length) {
      this.shadowRoot.innerHTML = `<style>${SHARED_STYLES}</style><ha-card><div class="hdr"><div class="title">${esc(c.title)}</div></div><div class="empty">Waiting for skipass data…</div></ha-card>`;
      return;
    }

    const active = days.find((d) => d.date === this._selectedDate) || days[0];
    const maxPrice = Math.max(70, ...days.map((d) => d.price_eur || 0));
    const chartH = 148;
    const barW = this._range === 30 ? 18 : 34;
    const gap = this._range === 30 ? 4 : 8;
    const padL = 32;
    const padB = 26;
    const padT = 14;
    const svgW = padL + days.length * (barW + gap) + 8;
    const svgH = chartH + padB + padT;

    const gridLines = [20, 40, 60]
      .filter((v) => v <= maxPrice + 5)
      .map((v) => {
        const y = padT + chartH - (v / maxPrice) * chartH;
        return `
          <line x1="${padL}" y1="${y.toFixed(1)}" x2="${svgW - 4}" y2="${y.toFixed(1)}" stroke="var(--hans-border)" stroke-dasharray="2 3"/>
          <text x="${padL - 5}" y="${(y + 3).toFixed(1)}" text-anchor="end" fill="var(--hans-muted)" font-size="10">€${v}</text>
        `;
      })
      .join("");

    const bars = days
      .map((d, i) => {
        const x = padL + i * (barW + gap);
        const priceH = d.price_eur ? (d.price_eur / maxPrice) * chartH : 0;
        const y = padT + chartH - priceH;
        const occPct = d.occupancy_pct ?? 0;
        const occH = priceH * (occPct / 100);
        const occY = padT + chartH - occH;
        const isSel = d.date === active.date;
        const fill = d.is_weekend ? "#6366f1" : "#60a5fa";
        const dayNum = Number(d.date.slice(8, 10));
        const showLabel = this._range === 14 || i % 2 === 0;
        const ch = changeByDate.get(d.date);
        return `
          <g class="bar-g" data-date="${esc(d.date)}" style="cursor:pointer">
            <rect x="${x}" y="${y.toFixed(1)}" width="${barW}" height="${priceH.toFixed(1)}" rx="4"
              fill="${fill}" opacity="${isSel ? "1" : "0.78"}"
              stroke="${isSel ? "var(--hans-text)" : "none"}" stroke-width="${isSel ? "1.5" : "0"}"/>
            ${
              occH > 1
                ? `<rect x="${(x + barW * 0.34).toFixed(1)}" y="${occY.toFixed(1)}" width="${(barW * 0.32).toFixed(1)}" height="${Math.max(3, occH).toFixed(1)}" rx="2" fill="${this._occColor(occPct)}"/>`
                : ""
            }
            ${
              ch
                ? `<text x="${(x + barW / 2).toFixed(1)}" y="${(y - 3).toFixed(1)}" text-anchor="middle" font-size="9" fill="${ch.delta_eur > 0 ? "var(--hans-red)" : "var(--hans-green)"}">${ch.delta_eur > 0 ? "▲" : "▼"}</text>`
                : ""
            }
            ${
              showLabel
                ? `<text x="${(x + barW / 2).toFixed(1)}" y="${padT + chartH + 13}" text-anchor="middle" fill="${d.is_weekend ? "var(--hans-text)" : "var(--hans-muted)"}" font-size="10" font-weight="${d.is_weekend ? "600" : "400"}">${dayNum}</text>`
                : ""
            }
            ${
              this._range === 14
                ? `<text x="${(x + barW / 2).toFixed(1)}" y="${padT + chartH + 24}" text-anchor="middle" fill="var(--hans-muted)" font-size="9">${esc(d.weekday?.slice(0, 2) || "")}</text>`
                : ""
            }
          </g>
        `;
      })
      .join("");

    const soldText =
      active.estimated_sold != null ? ` · ~${active.estimated_sold.toLocaleString()} sold` : "";
    const predText =
      active.predicted_occupancy_pct != null ? ` · est. ${active.predicted_occupancy_pct}% final` : "";

    this.shadowRoot.innerHTML = `
      <style>
        ${SHARED_STYLES}
        .legend { display: flex; gap: 14px; font-size: 11px; color: var(--hans-muted); align-items: center; }
        .swatch { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 4px; vertical-align: -1px; }
        .detail {
          display: flex;
          justify-content: space-between;
          align-items: baseline;
          flex-wrap: wrap;
          gap: 8px;
          padding: 8px 12px;
          border-radius: 10px;
          background: var(--hans-surface);
          margin-bottom: 10px;
          font-size: 13px;
        }
        .detail strong { font-weight: 700; }
        svg.chart { width: 100%; height: auto; display: block; }
      </style>
      <ha-card>
        <div class="hdr">
          <div>
            <div class="title">${esc(c.title)}</div>
            <div class="legend">
              <span><span class="swatch" style="background:#60a5fa"></span>Weekday €</span>
              <span><span class="swatch" style="background:#6366f1"></span>Weekend €</span>
              <span><span class="swatch" style="background:#1e293b;border:1px solid var(--hans-border)"></span>Busyness %</span>
            </div>
          </div>
          <div style="display:flex;gap:6px;">
            <button class="btn ${this._range === 14 ? "active" : ""}" data-range="14">14d</button>
            <button class="btn ${this._range === 30 ? "active" : ""}" data-range="30">30d</button>
          </div>
        </div>

        <div class="detail">
          <span><strong>${esc(active.weekday)} ${esc(active.date)}</strong> · <strong>${fmtEur(active.price_eur)}</strong></span>
          <span class="sub"><strong>${active.occupancy_pct ?? "—"}%</strong> busy${esc(predText)} · ${active.remaining != null ? active.remaining.toLocaleString() : "—"} left${esc(soldText)}</span>
        </div>

        <svg class="chart" viewBox="0 0 ${svgW} ${svgH}" preserveAspectRatio="xMidYMid meet">
          ${gridLines}
          ${bars}
        </svg>
      </ha-card>
    `;

    this.shadowRoot.querySelectorAll("[data-range]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._range = Number(btn.getAttribute("data-range"));
        this._render();
      });
    });
    this.shadowRoot.querySelectorAll("[data-date]").forEach((el) => {
      el.addEventListener("click", () => {
        this._selectedDate = el.getAttribute("data-date");
        this._render();
      });
    });
  }
}

// ============================================================================
// 3. HANS Altitude & Snowfall Card
// ============================================================================

class HansAltitudeCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
  }

  setConfig(config) {
    this._config = {
      title: "Mountain Conditions & Snowfall",
      freezing_entity: "sensor.sierra_nevada_weather_freezing_level",
      ...config,
    };
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() {
    return 4;
  }

  _render() {
    const h = this._hass;
    const c = this._config;
    if (!h) return;

    const bands = [
      {
        slug: "veleta",
        name: "Veleta",
        elev: "3,300 m",
        temp: "sensor.sierra_nevada_resort_veleta_temperature",
        wind: "sensor.sierra_nevada_resort_veleta_wind_speed",
        snow24: "sensor.sierra_nevada_weather_veleta_snowfall_24h",
        snow72: "sensor.sierra_nevada_weather_veleta_snowfall_72h",
        gust: "sensor.sierra_nevada_weather_veleta_max_wind_gust_24h",
      },
      {
        slug: "borreguiles",
        name: "Borreguiles",
        elev: "2,650 m",
        temp: "sensor.sierra_nevada_resort_borreguiles_temperature",
        wind: "sensor.sierra_nevada_resort_borreguiles_wind_speed",
        snow24: "sensor.sierra_nevada_weather_borreguiles_snowfall_24h",
        snow72: "sensor.sierra_nevada_weather_borreguiles_snowfall_72h",
        gust: "sensor.sierra_nevada_weather_borreguiles_max_wind_gust_24h",
      },
      {
        slug: "pradollano",
        name: "Pradollano",
        elev: "2,100 m",
        temp: "sensor.sierra_nevada_resort_pradollano_temperature",
        wind: "sensor.sierra_nevada_resort_pradollano_wind_speed",
        snow24: "sensor.sierra_nevada_weather_pradollano_snowfall_24h",
        snow72: "sensor.sierra_nevada_weather_pradollano_snowfall_72h",
        gust: "sensor.sierra_nevada_weather_pradollano_max_wind_gust_24h",
      },
    ];

    const freezeM = numVal(getState(h, c.freezing_entity));
    const borrSnowObj = getState(h, "sensor.sierra_nevada_weather_borreguiles_snowfall_24h");
    const daily7d = borrSnowObj?.attributes?.daily_7d || [];

    const rows = bands
      .map((b) => {
        const tObj = getState(h, b.temp);
        const tVal = numVal(tObj);
        const wVal = numVal(getState(h, b.wind));
        const s24 = numVal(getState(h, b.snow24));
        const s72 = numVal(getState(h, b.snow72));
        const gust = numVal(getState(h, b.gust));
        const sky = tObj?.attributes?.sky;
        const vis = tObj?.attributes?.visibility;
        const wdir = tObj?.attributes?.wind_direction;

        const hasSnow = (s24 ?? 0) > 0 || (s72 ?? 0) > 0;
        const snowHtml = hasSnow
          ? `<span class="snow-pill">❄ ${s24 != null ? s24.toFixed(1) : "0"} / ${s72 != null ? s72.toFixed(1) : "0"} cm</span>
             <span class="sub">24h / 72h${gust != null ? ` · gust ${Math.round(gust)}` : ""}</span>`
          : `<span class="dry-pill">${gust != null ? `Gust ${Math.round(gust)} km/h` : "Dry"}</span>
             <span class="sub">No snow next 72h</span>`;

        return `
          <div class="alt-row">
            <div class="alt-id">
              <span class="alt-name">${esc(b.name)}</span>
              <span class="sub">${esc(b.elev)}</span>
            </div>
            <div class="alt-live">
              <span class="alt-temp">${weatherSvg(sky, 20)}<span>${fmtTemp(tVal)}</span></span>
              <span class="sub">${wVal != null ? `${Math.round(wVal)} km/h` : "—"}${wdir ? ` ${esc(wdir)}` : ""}${vis ? ` · ${esc(humanizeStatus(vis))}` : ""}</span>
            </div>
            <div class="alt-snow">${snowHtml}</div>
          </div>
        `;
      })
      .join("");

    const total7dSnow = daily7d.reduce((acc, d) => acc + (d.snowfall_cm || 0), 0);
    const allLows = daily7d.map((d) => d.native_templow).filter((v) => v != null);
    const allHighs = daily7d.map((d) => d.native_temperature).filter((v) => v != null);
    const weekMin = allLows.length ? Math.min(...allLows) : -5;
    const weekMax = allHighs.length ? Math.max(...allHighs) : 10;
    const weekSpan = Math.max(1, weekMax - weekMin);

    const dailyHtml = daily7d.length
      ? `
        <div class="daily-hdr">
          <span class="sub">7-Day Forecast · Borreguiles (2,650 m)</span>
          <span class="sub">${total7dSnow > 0 ? `<strong style="color:var(--hans-accent)">❄ ${total7dSnow.toFixed(1)} cm</strong> total` : "Dry week"}</span>
        </div>
        <div class="daily-grid">
          ${daily7d
            .map((d, idx) => {
              const cm = d.snowfall_cm || 0;
              const prob = d.precipitation_probability || 0;
              const wind = d.native_wind_speed;
              const dt = new Date(`${d.datetime}T12:00:00`);
              const wd = idx === 0
                ? "Today"
                : Number.isNaN(dt.getTime())
                  ? d.datetime.slice(5)
                  : dt.toLocaleDateString("en-GB", { weekday: "short" });
              const lo = d.native_templow ?? weekMin;
              const hi = d.native_temperature ?? weekMax;
              const leftPct = Math.max(0, Math.min(100, ((lo - weekMin) / weekSpan) * 100));
              const widthPct = Math.max(14, Math.min(100 - leftPct, ((hi - lo) / weekSpan) * 100));

              let badge = `<span class="day-meta">${wind != null ? `${Math.round(wind)} km/h` : "—"}</span>`;
              if (cm >= 0.5) {
                badge = `<span class="day-snow">❄ ${cm >= 10 ? Math.round(cm) : cm.toFixed(1)}cm</span>`;
              } else if (prob >= 20) {
                badge = `<span class="day-rain">${prob}%</span>`;
              }

              return `
                <div class="day-col ${idx === 0 ? "today" : ""}">
                  <div class="day-wd">${esc(wd)}</div>
                  <div class="day-ico">${weatherSvg(d.condition, 24)}</div>
                  <div class="day-temps">
                    <span class="hi">${fmtTemp(d.native_temperature)}</span>
                    <span class="lo">${fmtTemp(d.native_templow)}</span>
                  </div>
                  <div class="temp-track">
                    <div class="temp-fill" style="left:${leftPct.toFixed(0)}%;width:${widthPct.toFixed(0)}%"></div>
                  </div>
                  ${badge}
                </div>
              `;
            })
            .join("")}
        </div>
      `
      : "";

    this.shadowRoot.innerHTML = `
      <style>
        ${SHARED_STYLES}
        .alt-stack { display: flex; flex-direction: column; gap: 8px; }
        .alt-row {
          display: grid;
          grid-template-columns: 1fr 1.15fr 1.15fr;
          align-items: center;
          gap: 10px;
          padding: 10px 12px;
          border-radius: 10px;
          background: var(--hans-surface);
        }
        .alt-id, .alt-live, .alt-snow { display: flex; flex-direction: column; gap: 2px; }
        .alt-snow { text-align: right; align-items: flex-end; }
        .alt-name { font-size: 13px; font-weight: 600; }
        .alt-temp { font-size: 16px; font-weight: 700; display: inline-flex; align-items: center; gap: 6px; }
        .snow-pill { font-size: 12px; font-weight: 600; color: var(--hans-accent); }
        .dry-pill { font-size: 12px; font-weight: 600; color: var(--hans-text); }
        .daily-hdr {
          display: flex;
          justify-content: space-between;
          align-items: center;
          margin-top: 14px;
          padding-top: 12px;
          border-top: 1px solid var(--hans-border);
          margin-bottom: 8px;
        }
        .daily-grid {
          display: grid;
          grid-template-columns: repeat(7, 1fr);
          gap: 6px;
        }
        .day-col {
          background: var(--hans-surface);
          border-radius: 10px;
          padding: 9px 5px 8px;
          display: flex;
          flex-direction: column;
          align-items: center;
          gap: 5px;
          text-align: center;
        }
        .day-col.today {
          background: var(--hans-surface-strong);
          border: 1px solid color-mix(in srgb, var(--hans-accent) 30%, transparent);
        }
        .day-wd { font-size: 11px; font-weight: 600; color: var(--hans-text); }
        .day-ico { display: flex; align-items: center; justify-content: center; height: 24px; }
        .day-temps { display: flex; align-items: baseline; gap: 4px; font-size: 12px; }
        .day-temps .hi { font-weight: 700; color: var(--hans-text); }
        .day-temps .lo { font-weight: 500; color: var(--hans-muted); font-size: 11px; }
        .temp-track {
          position: relative;
          width: 82%;
          height: 4px;
          border-radius: 999px;
          background: var(--hans-surface-strong);
          overflow: hidden;
        }
        .temp-fill {
          position: absolute;
          top: 0;
          bottom: 0;
          border-radius: 999px;
          background: linear-gradient(90deg, #38bdf8, #fbbf24);
        }
        .day-snow { font-size: 10px; font-weight: 600; color: var(--hans-accent); }
        .day-rain { font-size: 10px; font-weight: 600; color: #60a5fa; }
        .day-meta { font-size: 10px; color: var(--hans-muted); }
      </style>
      <ha-card>
        <div class="hdr">
          <div class="title">${esc(c.title)}</div>
          ${freezeM != null ? `<span class="pill muted">0°C level · ${Math.round(freezeM).toLocaleString()} m</span>` : ""}
        </div>
        <div class="alt-stack">${rows}</div>
        ${dailyHtml}
      </ha-card>
    `;
  }
}

// ============================================================================
// 4. HANS Lifts & Pistes Card
// ============================================================================

class HansLiftsCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._filter = "all";
  }

  setConfig(config) {
    this._config = {
      title: "Lifts & Pistes",
      lifts_entity: "sensor.sierra_nevada_resort_lifts_open",
      pistes_entity: "sensor.sierra_nevada_resort_pistes_open",
      status_entity: "sensor.sierra_nevada_resort_status",
      ...config,
    };
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() {
    return 4;
  }

  _render() {
    const h = this._hass;
    const c = this._config;
    if (!h) return;

    const liftsObj = getState(h, c.lifts_entity);
    const pistesObj = getState(h, c.pistes_entity);
    const statusObj = getState(h, c.status_entity);

    const allLifts = liftsObj?.attributes?.lifts || [];
    const byDiff = pistesObj?.attributes?.by_difficulty || {};
    const zonesSnow = statusObj?.attributes?.zones_snow || {};

    const filtered = allLifts.filter((l) => {
      if (this._filter === "open") return l.is_open || l.status === "forecast";
      if (this._filter === "major") return l.type === "gondola" || l.type === "chairlift";
      return true;
    });

    const diffOrder = [
      ["green", "Green", "#22c55e"],
      ["blue", "Blue", "#3b82f6"],
      ["red", "Red", "#ef4444"],
      ["black", "Black", "#475569"],
      ["snowpark", "Park", "#f59e0b"],
    ];

    const diffPills = diffOrder
      .filter(([k]) => byDiff[k])
      .map(
        ([k, label, col]) =>
          `<span class="diff-pill"><span class="dot" style="background:${col}"></span>${label} <strong>${byDiff[k].open}/${byDiff[k].total}</strong></span>`
      )
      .join("");

    const openCount = allLifts.filter((l) => l.is_open).length;
    const planCount = allLifts.filter((l) => !l.is_open && l.status === "forecast").length;
    const closedCount = allLifts.length - openCount - planCount;

    const liftChips = filtered.length
      ? filtered
          .map(
            (l) => {
              const cls = l.is_open ? "on" : l.status === "forecast" ? "plan" : "off";
              return `
                <div class="lift-chip ${cls}" title="${esc(l.status || "")}">
                  <span class="dot"></span>
                  <span class="lift-name">${esc(l.name)}</span>
                  ${cls === "plan" ? `<span class="plan-tag">plan</span>` : ""}
                </div>
              `;
            }
          )
          .join("")
      : `<div class="empty">No lifts match this filter.</div>`;

    const zoneRow = Object.values(zonesSnow)
      .map(
        (z) => `
          <div class="zone-chip">
            <span class="sub">${esc(z.name)}</span>
            <strong>${z.is_closed ? "Closed" : z.depth_min_cm != null ? `${z.depth_min_cm}–${z.depth_max_cm} cm` : "—"}</strong>
          </div>
        `
      )
      .join("");

    this.shadowRoot.innerHTML = `
      <style>
        ${SHARED_STYLES}
        .diff-row { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }
        .diff-pill {
          display: inline-flex;
          align-items: center;
          gap: 6px;
          padding: 4px 10px;
          border-radius: 999px;
          background: var(--hans-surface);
          font-size: 12px;
        }
        .lift-grid {
          display: grid;
          grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
          gap: 6px;
        }
        .lift-chip {
          display: flex;
          align-items: center;
          gap: 7px;
          padding: 6px 10px;
          border-radius: 8px;
          background: var(--hans-surface);
          font-size: 12px;
        }
        .lift-name {
          flex: 1;
          min-width: 0;
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
        }
        .plan-tag {
          font-size: 9px;
          font-weight: 700;
          text-transform: uppercase;
          letter-spacing: 0.04em;
          color: var(--hans-amber);
          flex: none;
        }
        .lift-legend {
          display: flex;
          gap: 12px;
          align-items: center;
          font-size: 11px;
          color: var(--hans-muted);
          margin-top: 3px;
        }
        .lift-legend span { display: inline-flex; align-items: center; gap: 5px; }
        .lift-chip.on { color: var(--hans-text); border: 1px solid color-mix(in srgb, var(--hans-green) 40%, transparent); }
        .lift-chip.on .dot { background: var(--hans-green); }
        .lift-chip.plan { color: var(--hans-text); border: 1px solid color-mix(in srgb, var(--hans-amber) 40%, transparent); }
        .lift-chip.plan .dot { background: var(--hans-amber); }
        .lift-chip.off { color: var(--hans-muted); opacity: 0.72; }
        .lift-chip.off .dot { background: var(--hans-slate); }
        .zones {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(95px, 1fr));
          gap: 6px;
          margin-top: 12px;
          padding-top: 12px;
          border-top: 1px solid var(--hans-border);
        }
        .zone-chip {
          background: var(--hans-surface);
          border-radius: 8px;
          padding: 6px 8px;
          display: flex;
          flex-direction: column;
          gap: 2px;
          font-size: 12px;
        }
      </style>
      <ha-card>
        <div class="hdr">
          <div>
            <div class="title">${esc(c.title)}</div>
            <div class="lift-legend">
              <span><span class="dot" style="background:var(--hans-green)"></span>${openCount} Open</span>
              ${planCount > 0 ? `<span><span class="dot" style="background:var(--hans-amber)"></span>${planCount} Planned</span>` : ""}
              <span><span class="dot" style="background:var(--hans-slate)"></span>${closedCount} Closed</span>
            </div>
          </div>
          <div style="display:flex;gap:6px;">
            <button class="btn ${this._filter === "all" ? "active" : ""}" data-f="all">All</button>
            <button class="btn ${this._filter === "major" ? "active" : ""}" data-f="major">Main</button>
            <button class="btn ${this._filter === "open" ? "active" : ""}" data-f="open">Open / Plan</button>
          </div>
        </div>
        ${diffPills ? `<div class="diff-row">${diffPills}</div>` : ""}
        <div class="lift-grid">${liftChips}</div>
        ${zoneRow ? `<div class="zones">${zoneRow}</div>` : ""}
      </ha-card>
    `;

    this.shadowRoot.querySelectorAll("[data-f]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._filter = btn.getAttribute("data-f");
        this._render();
      });
    });
  }
}

// ============================================================================
// 5. HANS Road & DGT Traffic Card
// ============================================================================

class HansRoadCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._clockTimer = null;
  }

  connectedCallback() {
    if (!this._clockTimer) {
      this._clockTimer = window.setInterval(() => {
        if (this._hass) this._render();
      }, 30_000);
    }
  }

  disconnectedCallback() {
    if (this._clockTimer) {
      window.clearInterval(this._clockTimer);
      this._clockTimer = null;
    }
  }

  setConfig(config) {
    this._config = {
      title: "Road & DGT Status",
      direction: "both", // "to", "from", or "both"
      order: "to_first", // "to_first" or "from_first" (when direction === "both")
      a395_entity: "sensor.sierra_nevada_road_traffic_a_395_access_status",
      to_eta_entity: "sensor.sierra_nevada_road_traffic_drive_to_pradollano_eta",
      to_status_entity: "sensor.sierra_nevada_road_traffic_drive_to_pradollano_status",
      from_eta_entity: "sensor.sierra_nevada_road_traffic_drive_from_pradollano_eta",
      from_status_entity: "sensor.sierra_nevada_road_traffic_drive_from_pradollano_status",
      ...config,
    };
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() {
    return 4;
  }

  _fmtDisruption(g, compact = false) {
    const pk =
      g.pk_min != null && g.pk_max != null && g.pk_min !== g.pk_max
        ? `PK ${g.pk_min}–${g.pk_max}`
        : g.pk_min != null
          ? `PK ${g.pk_min}`
          : "";
    const pos = g.km_in != null ? `${g.km_in} km in${g.min_in != null ? ` (~${g.min_in}m)` : ""}` : "";
    const where = g.where || "";
    const meta = [pos, where].filter(Boolean).join(" · ");
    const types = (g.types || []).join("; ");
    const causeBit =
      g.cause && !types.toLowerCase().includes(g.cause.toLowerCase())
        ? `${g.cause} — `
        : "";
    return `
      <div class="disr ${compact ? "compact" : ""}">
        <div class="disr-top">
          <span class="pill ${esc(g.kind)}">${esc(g.kind)}</span>
          <strong>${esc(g.road)} ${esc(pk)}</strong>
        </div>
        <div class="sub">${esc(causeBit)}${esc(types)}${meta ? ` · ${esc(meta)}` : ""}</div>
      </div>
    `;
  }

  _renderDirection(etaObj, stObj, fallbackLabel) {
    // Skip directions whose entities do not exist or were disabled (unavailable)
    const etaAlive = etaObj && etaObj.state !== "unavailable" && etaObj.state !== "unknown";
    const stAlive = stObj && stObj.state !== "unavailable" && stObj.state !== "unknown";
    if (!etaAlive && !stAlive) return "";
    const attrs = (stAlive ? stObj.attributes : null) || (etaAlive ? etaObj.attributes : null) || {};
    const st = strVal(stObj) || "unknown";
    const mins = numVal(etaObj) ?? attrs.eta_min;
    const delay = attrs.traffic_delay_min;
    const arriveAt = fmtArrivalTime(mins);
    const km = attrs.distance_km;
    const desc = attrs.route_description;
    const age = fmtRelativeAge(attrs.route_generated_at);
    const label = attrs.name || fallbackLabel;
    const warnings = (attrs.route_warnings || []).filter(
      (w) => !/^(?:this route has tolls\.?|hay peajes\.?|this route includes a (?:highway|motorway)\.?|esta ruta incluye una autopista\.?)$/i.test(String(w).trim())
    );
    const disrs = attrs.disruptions || [];
    const near = attrs.near_route || [];

    let delayPill = "";
    if (delay != null) {
      if (delay >= 25) {
        delayPill = `<span class="delay-pill bad">+${delay}m traffic</span>`;
      } else if (delay >= 5) {
        delayPill = `<span class="delay-pill warn">+${delay}m traffic</span>`;
      } else {
        delayPill = `<span class="delay-pill ok">Clear traffic</span>`;
      }
    }

    const subBits = [
      desc ? `via ${desc}` : null,
      km != null ? `${km} km` : null,
      age ? `ETA ${age}` : null,
    ].filter(Boolean);

    return `
      <div class="route-box">
        <div class="route-top">
          <span class="route-title">${esc(label)}</span>
          <div style="display:flex;gap:5px;align-items:center;flex-wrap:wrap;">
            ${attrs.verify ? `<span class="pill yellow">verify</span>` : ""}
            <span class="pill ${esc(st)}"><span class="dot"></span>${esc(st)}</span>
          </div>
        </div>

        <div class="route-hero">
          <span class="route-eta">${fmtDuration(mins)}</span>
          ${arriveAt ? `<span class="arrive-pill">Arrive <strong>${esc(arriveAt)}</strong></span>` : ""}
          ${delayPill}
        </div>

        ${subBits.length ? `<div class="sub route-meta">${esc(subBits.join(" · "))}</div>` : ""}

        ${
          warnings.length
            ? `<div class="warn-list">${warnings.map((w) => `<div class="warn-item">⚠ ${esc(w)}</div>`).join("")}</div>`
            : ""
        }

        ${
          disrs.length
            ? `<div class="disr-list">${disrs.map((g) => this._fmtDisruption(g)).join("")}</div>`
            : `<div class="sub route-clear">No DGT disruptions on route.</div>`
        }

        ${
          near.length
            ? `<div class="near-wrap"><div class="sub near-lbl">Near route (≤2 km):</div>${near.slice(0, 3).map((g) => this._fmtDisruption(g, true)).join("")}</div>`
            : ""
        }
      </div>
    `;
  }

  _render() {
    const h = this._hass;
    const c = this._config;
    if (!h) return;

    const a395 = getState(h, c.a395_entity);
    const aStatus = strVal(a395) || "unknown";
    const aAttrs = a395?.attributes || {};
    const toEta = getState(h, c.to_eta_entity);
    const toSt = getState(h, c.to_status_entity);
    const fromEta = getState(h, c.from_eta_entity);
    const fromSt = getState(h, c.from_status_entity);

    const a395Disrs = aAttrs.disruptions || [];
    const showTo = c.direction === "to" || c.direction === "both";
    const showFrom = c.direction === "from" || c.direction === "both";
    const toHtml = showTo ? this._renderDirection(toEta, toSt, "To Resort") : "";
    const fromHtml = showFrom ? this._renderDirection(fromEta, fromSt, "From Resort") : "";
    const hasRoutes = Boolean(toHtml || fromHtml);
    const orderedRoutes = c.order === "from_first" ? fromHtml + toHtml : toHtml + fromHtml;

    this.shadowRoot.innerHTML = `
      <style>
        ${SHARED_STYLES}
        .routes { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 10px; }
        .route-box {
          background: var(--hans-surface);
          border: 1px solid var(--hans-border);
          border-radius: 12px;
          padding: 12px 14px;
          display: flex;
          flex-direction: column;
          gap: 8px;
        }
        .route-top { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }
        .route-title { font-size: 13px; font-weight: 600; color: var(--hans-text); }
        .route-hero { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }
        .route-eta { font-size: 24px; font-weight: 700; letter-spacing: -0.02em; }
        .arrive-pill {
          font-size: 13px;
          color: var(--hans-text);
          background: var(--hans-surface-strong);
          padding: 3px 9px;
          border-radius: 999px;
        }
        .delay-pill {
          font-size: 11px;
          font-weight: 600;
          padding: 2px 8px;
          border-radius: 999px;
        }
        .delay-pill.ok { color: var(--hans-green); background: color-mix(in srgb, var(--hans-green) 14%, transparent); }
        .delay-pill.warn { color: var(--hans-amber); background: color-mix(in srgb, var(--hans-amber) 14%, transparent); }
        .delay-pill.bad { color: var(--hans-red); background: color-mix(in srgb, var(--hans-red) 14%, transparent); }
        .route-meta { margin-top: -2px; }
        .route-clear { opacity: 0.8; }
        .warn-list { display: flex; flex-direction: column; gap: 4px; }
        .warn-item {
          font-size: 11px;
          color: var(--hans-amber);
          background: color-mix(in srgb, var(--hans-amber) 10%, transparent);
          border: 1px solid color-mix(in srgb, var(--hans-amber) 25%, transparent);
          border-radius: 8px;
          padding: 5px 8px;
        }
        .disr-list { display: flex; flex-direction: column; gap: 6px; }
        .disr {
          background: color-mix(in srgb, var(--hans-bg) 55%, var(--hans-surface));
          border: 1px solid var(--hans-border);
          border-radius: 9px;
          padding: 7px 10px;
          display: flex;
          flex-direction: column;
          gap: 3px;
        }
        .disr.compact { padding: 5px 8px; opacity: 0.85; }
        .disr-top { display: flex; align-items: center; gap: 7px; font-size: 12px; flex-wrap: wrap; }
        .near-wrap { display: flex; flex-direction: column; gap: 4px; padding-top: 4px; border-top: 1px solid var(--hans-border); }
        .near-lbl { font-size: 11px; font-weight: 600; }
        .upper-note { margin-top: 10px; font-size: 12px; color: var(--hans-muted); }
      </style>
      <ha-card>
        <div class="hdr">
          <div>
            <div class="title">${esc(c.title)}</div>
            <div class="sub">${esc(aAttrs.summary || "")}</div>
          </div>
          <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
            ${aAttrs.winter_level && aAttrs.winter_level !== "none" ? `<span class="pill ${esc(aAttrs.winter_level)}">DGT ${esc(aAttrs.winter_level)}</span>` : ""}
            <span class="pill ${esc(aStatus)}"><span class="dot"></span>A-395 ${esc(aStatus)}</span>
            ${hasRoutes ? `<button class="btn" id="refresh-btn">↻ ETA</button>` : ""}
          </div>
        </div>

        ${hasRoutes ? `<div class="routes">${orderedRoutes}</div>` : ""}

        ${
          !hasRoutes && a395Disrs.length
            ? `<div class="disr-list">${a395Disrs.map((g) => this._fmtDisruption(g)).join("")}</div>`
            : !hasRoutes
              ? `<div class="sub">No active DGT disruptions on resort access.</div>`
              : ""
        }

        ${
          aAttrs.upper_pass_closed
            ? `<div class="upper-note">Note: Upper A-395 pass above Pradollano (Hoya de la Mora, PK &gt; 32.5) is closed — resort access is unaffected.</div>`
            : ""
        }
      </ha-card>
    `;

    const refreshBtn = this.shadowRoot.getElementById("refresh-btn");
    if (refreshBtn) {
      refreshBtn.addEventListener("click", () => {
        h.callService("hans", "refresh_route", {});
      });
    }
  }
}

// ============================================================================
// Registration
// ============================================================================

const CARDS = [
  ["hans-overview-card", HansOverviewCard, "HANS: Resort Overview", "Status, lifts/pistes/km rings, snow depth, avalanche risk, and parking"],
  ["hans-busyness-card", HansBusynessCard, "HANS: Skipass Busyness & Pricing", "Interactive 14/30-day dynamic price and occupancy bar chart"],
  ["hans-altitude-card", HansAltitudeCard, "HANS: Altitude & Snowfall", "3-altitude live conditions, 72h snowfall, freezing level, and 7-day forecast"],
  ["hans-lifts-card", HansLiftsCard, "HANS: Lifts & Pistes", "Live lift status chips, piste difficulty counts, and zone snow depths"],
  ["hans-road-card", HansRoadCard, "HANS: Road & Traffic", "DGT A-395 winter status, bidirectional route ETAs, and grouped disruptions"],
];

window.customCards = window.customCards || [];
for (const [tag, cls, name, description] of CARDS) {
  if (!customElements.get(tag)) {
    customElements.define(tag, cls);
  }
  if (!window.customCards.some((c) => c.type === tag)) {
    window.customCards.push({ type: tag, name, description, preview: false });
  }
}

console.info(`%c HANS Cards %c v${HANS_VERSION} `, "background:#38bdf8;color:#0f172a;font-weight:700;padding:2px 6px;border-radius:4px 0 0 4px;", "background:#1e293b;color:#f1f5f9;padding:2px 6px;border-radius:0 4px 4px 0;");
