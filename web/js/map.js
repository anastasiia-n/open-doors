/**
 * Interactive Leaflet + OpenStreetMap view with metric radius overlay,
 * deterministic overlap jitter, and graceful offline fallback.
 */

import {
  escapeHtml,
  formatDistanceKm,
  formatIsoDateShort,
  formatTimeRange,
  getBilingualTitles,
  pickLocalized,
  t,
} from "./i18n.js";

const OVERLAP_RING_RADIUS_DEG = 0.00042; // ~45 m ring offset to reveal stacked markers.

/**
 * Applies a small deterministic ring offset (~45 m) when multiple items share
 * nearly identical coordinates so no map pin is hidden underneath another.
 * @param {Array<Object>} items
 * @returns {Array<Object>}
 */
export function spreadOverlappingPoints(items) {
  const buckets = new Map();
  for (const item of items) {
    if (item.lat === null || item.lat === undefined || item.lon === null || item.lon === undefined) {
      continue;
    }
    const key = `${Math.round(item.lat * 2000)}:${Math.round(item.lon * 2000)}`;
    if (!buckets.has(key)) buckets.set(key, []);
    buckets.get(key).push(item);
  }

  const placed = [];
  for (const group of buckets.values()) {
    if (group.length === 1) {
      placed.push({
        ...group[0],
        displayLat: group[0].lat,
        displayLon: group[0].lon,
      });
      continue;
    }

    group.forEach((item, idx) => {
      const angle = (2 * Math.PI * idx) / group.length;
      const latOffset = Math.sin(angle) * OVERLAP_RING_RADIUS_DEG;
      // Scale longitude offset by cos(latitude) so the ring stays circular near 48°N.
      const cosLat = Math.max(Math.cos((item.lat * Math.PI) / 180), 0.35);
      const lonOffset = (Math.cos(angle) * OVERLAP_RING_RADIUS_DEG) / cosLat;
      placed.push({
        ...item,
        displayLat: item.lat + latOffset,
        displayLon: item.lon + lonOffset,
      });
    });
  }
  return placed;
}

function getMarkerBadgeClass(markerKind) {
  if (markerKind === "recurring_instance") return "pill-badge--tour-date";
  if (markerKind === "year_round") return "pill-badge--year-round";
  return "pill-badge--one-off";
}

function createPinIcon(L, markerKind) {
  const className =
    markerKind === "recurring_instance"
      ? "map-pin map-pin--tour-date"
      : markerKind === "year_round"
      ? "map-pin map-pin--year-round"
      : "map-pin map-pin--one-off";

  return L.divIcon({
    className: "map-pin-wrapper",
    html: `<span class="${className}"></span>`,
    iconSize: [34, 34],
    iconAnchor: [17, 17],
    popupAnchor: [0, -14],
  });
}

function buildMapItems(events, recurringTours) {
  const hasCoords = (item) =>
    item.lat !== null && item.lat !== undefined && item.lon !== null && item.lon !== undefined;

  return [
    ...(events || []).filter(hasCoords).map((e) => ({
      markerKind: e.source_kind === "recurring_instance" ? "recurring_instance" : "one_off",
      isTour: false,
      raw: e,
      id: `evt::${e.id}`,
      lat: Number(e.lat),
      lon: Number(e.lon),
      distance_km: e.distance_km,
    })),
    ...(recurringTours || []).filter(hasCoords).map((tour) => ({
      markerKind: "year_round",
      isTour: true,
      raw: tour,
      id: `tour::${tour.id}`,
      lat: Number(tour.lat),
      lon: Number(tour.lon),
      distance_km: tour.distance_km,
    })),
  ];
}

function buildPopupHtml(item, lang) {
  const raw = item.raw;
  const { primary, secondary } = getBilingualTitles(raw, lang);
  const distLabel = formatDistanceKm(raw.distance_km, lang);

  const whenHtml = item.isTour
    ? `<div class="map-popup__when">${escapeHtml(
        pickLocalized(raw, "schedule_summary", lang) || t(lang, "kind_year_round")
      )}</div>`
    : `<div class="map-popup__when">${escapeHtml(
        formatIsoDateShort(raw.start_date, lang)
      )} · ${escapeHtml(formatTimeRange(raw.start_time, raw.end_time, lang))}</div>`;

  const badgeLabel = item.isTour
    ? t(lang, `booking_${raw.booking_mode}`)
    : t(lang, `kind_${item.markerKind}`);

  return `
    <div class="map-popup">
      <div class="map-popup__head">
        <span class="pill-badge ${getMarkerBadgeClass(item.markerKind)}">${escapeHtml(
          badgeLabel
        )}</span>
        ${distLabel ? `<span class="map-popup__dist">${escapeHtml(distLabel)}</span>` : ""}
      </div>
      <h4 class="map-popup__title">${escapeHtml(primary)}</h4>
      ${secondary ? `<div class="map-popup__de">${escapeHtml(secondary)}</div>` : ""}
      <div class="map-popup__venue">${escapeHtml(raw.venue_name || raw.city || "")}</div>
      ${whenHtml}
      <div class="map-popup__actions">
        <button type="button" class="btn btn--primary btn--sm" data-popup-select-id="${escapeHtml(
          item.id
        )}">
          ${escapeHtml(item.isTour ? t(lang, "detailsButton") : t(lang, "detailsAndCalendar"))}
        </button>
        ${
          raw.primary_source_url
            ? `<a class="btn btn--link btn--sm" href="${escapeHtml(
                raw.primary_source_url
              )}" target="_blank" rel="noopener noreferrer">${escapeHtml(
                t(lang, "officialSource")
              )} ↗</a>`
            : ""
        }
      </div>
    </div>
  `;
}

function buildOfflineRowHtml(item, lang) {
  const raw = item.raw;
  const { primary, secondary } = getBilingualTitles(raw, lang);
  const dist = formatDistanceKm(raw.distance_km, lang);
  const osmUrl = `https://www.openstreetmap.org/?mlat=${item.lat}&mlon=${item.lon}#map=15/${item.lat}/${item.lon}`;
  const badgeLabel = item.isTour
    ? t(lang, "kind_year_round")
    : t(lang, `kind_${item.markerKind}`);

  return `
    <div class="offline-map-row">
      <div class="offline-map-row__info">
        <div class="offline-map-row__meta">
          <span class="pill-badge ${getMarkerBadgeClass(item.markerKind)}">${escapeHtml(
            badgeLabel
          )}</span>
          ${dist ? `<span class="offline-map-row__dist">${escapeHtml(dist)}</span>` : ""}
          <span class="offline-map-row__coords">${item.lat.toFixed(4)}, ${item.lon.toFixed(4)}</span>
        </div>
        <div class="offline-map-row__title">${escapeHtml(primary)}</div>
        ${secondary ? `<div class="offline-map-row__de">${escapeHtml(secondary)}</div>` : ""}
        <div class="offline-map-row__venue">${escapeHtml(
          raw.venue_name || raw.address || raw.city || ""
        )}</div>
      </div>
      <div class="offline-map-row__actions">
        <button type="button" class="btn btn--ghost btn--sm" data-offline-id="${escapeHtml(
          item.id
        )}">${escapeHtml(t(lang, "detailsButton"))}</button>
        <a class="btn btn--link btn--sm" href="${escapeHtml(
          osmUrl
        )}" target="_blank" rel="noopener noreferrer">${escapeHtml(t(lang, "mapOpenOsm"))} ↗</a>
      </div>
    </div>
  `;
}

/**
 * Manages the Leaflet map instance and falls back to a distance-sorted venue list offline.
 */
export class MapController {
  /** @param {HTMLElement} container */
  constructor(container) {
    this.container = container;
    this.map = null;
    this.markerLayer = null;
    this.radiusCircle = null;
    this.centerMarker = null;
    this.activeCitySlug = null;
    this.isInitialized = false;
    this.lastSelectCallback = null;
    this.popupLookup = new Map();
  }

  /**
   * Renders or updates the map layers (or offline fallback) for the current filtered dataset.
   * @param {Object} params
   */
  render({ city, events, recurringTours, maxDistanceKm, lang, onSelectItem }) {
    this.lastSelectCallback = onSelectItem;
    const effectiveRadiusKm =
      maxDistanceKm !== null && maxDistanceKm !== undefined && Number.isFinite(Number(maxDistanceKm))
        ? Number(maxDistanceKm)
        : Number(city?.radius_km || 30);

    const combined = buildMapItems(events, recurringTours);
    const L = typeof window !== "undefined" ? window.L : null;

    if (!L) {
      this.renderOfflineFallback({ city, combined, effectiveRadiusKm, lang, onSelectItem });
      return;
    }

    this.ensureLeafletShell({ city, effectiveRadiusKm, lang });
    this.updateLeafletLayers({ L, combined, effectiveRadiusKm, lang });
  }

  ensureLeafletShell({ city, effectiveRadiusKm, lang }) {
    if (!this.isInitialized) {
      this.container.innerHTML = `
        <div class="map-shell">
          <div class="map-bar">
            <div class="cal-legend">
              <span class="legend-item">
                <span class="legend-dot legend-dot--one-off"></span>
                <span data-legend-one-off></span>
              </span>
              <span class="legend-item">
                <span class="legend-dot legend-dot--tour-date"></span>
                <span data-legend-tour-date></span>
              </span>
              <span class="legend-item">
                <span class="legend-dot legend-dot--year-round"></span>
                <span data-legend-year-round></span>
              </span>
            </div>
            <p class="map-caption" data-map-caption></p>
          </div>
          <div class="map-canvas" data-leaflet-canvas aria-label="Open Doors Map"></div>
        </div>
      `;

      const canvas = this.container.querySelector("[data-leaflet-canvas]");
      const L = window.L;
      const centerLat = Number(city?.center_lat ?? 51.1657);
      const centerLon = Number(city?.center_lon ?? 10.4515);
      const centerLabel = city?.center_name || "City Center";

      const isNarrowViewport =
        typeof window !== "undefined" && window.innerWidth > 0 && window.innerWidth < 520;
      const initialZoom = isNarrowViewport ? 10 : 11;

      this.map = L.map(canvas, {
        center: [centerLat, centerLon],
        zoom: initialZoom,
        zoomControl: false,
        scrollWheelZoom: true,
      });

      L.control.zoom({ position: "bottomright" }).addTo(this.map);

      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 18,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
      }).addTo(this.map);

      this.radiusCircle = L.circle([centerLat, centerLon], {
        radius: effectiveRadiusKm * 1000,
        color: "#1d4e89",
        weight: 1.5,
        dashArray: "6 6",
        fillColor: "#1d4e89",
        fillOpacity: 0.04,
      }).addTo(this.map);

      this.centerMarker = L.circleMarker([centerLat, centerLon], {
        radius: 5,
        color: "#1d4e89",
        weight: 2,
        fillColor: "#ffffff",
        fillOpacity: 1,
      })
        .bindTooltip(centerLabel, { direction: "top" })
        .addTo(this.map);

      this.markerLayer = L.layerGroup().addTo(this.map);

      this.map.on("popupopen", (evt) => {
        const el = evt.popup.getElement();
        const btn = el?.querySelector("[data-popup-select-id]");
        if (!btn) return;
        btn.addEventListener("click", () => {
          const entry = this.popupLookup.get(btn.dataset.popupSelectId);
          if (entry && this.lastSelectCallback) {
            this.lastSelectCallback(entry.raw, { isTour: entry.isTour });
          }
        });
      });

      this.activeCitySlug = city?.slug || null;
      this.isInitialized = true;
    } else if (this.map && city?.slug && city.slug !== this.activeCitySlug) {
      // Re-center map, radius circle, and center pin when switching to another city.
      const centerLat = Number(city?.center_lat ?? 51.1657);
      const centerLon = Number(city?.center_lon ?? 10.4515);
      const centerLabel = city?.center_name || "City Center";
      this.map.setView([centerLat, centerLon], 11);
      if (this.radiusCircle) this.radiusCircle.setLatLng([centerLat, centerLon]);
      if (this.centerMarker) {
        this.centerMarker.setLatLng([centerLat, centerLon]);
        this.centerMarker.setTooltipContent(centerLabel);
      }
      this.activeCitySlug = city.slug;
    }

    const captionEl = this.container.querySelector("[data-map-caption]");
    if (captionEl) {
      captionEl.textContent = t(lang, "mapRadiusCaption", {
        km: Math.round(effectiveRadiusKm),
        center: city?.center_name || "City Center",
      });
    }
    const legendOneOff = this.container.querySelector("[data-legend-one-off]");
    const legendTourDate = this.container.querySelector("[data-legend-tour-date]");
    const legendYearRound = this.container.querySelector("[data-legend-year-round]");
    if (legendOneOff) legendOneOff.textContent = t(lang, "mapLegendOneOff");
    if (legendTourDate) legendTourDate.textContent = t(lang, "mapLegendTourInstance");
    if (legendYearRound) legendYearRound.textContent = t(lang, "mapLegendYearRound");
  }

  updateLeafletLayers({ L, combined, effectiveRadiusKm, lang }) {
    if (!this.map || !this.markerLayer) return;

    if (this.radiusCircle) {
      this.radiusCircle.setRadius(effectiveRadiusKm * 1000);
    }

    this.markerLayer.clearLayers();
    this.popupLookup.clear();

    const containerWidth = this.container?.clientWidth || 340;
    const popupMaxWidth = Math.min(280, Math.max(210, containerWidth - 56));

    for (const item of spreadOverlappingPoints(combined)) {
      this.popupLookup.set(item.id, item);
      const { primary } = getBilingualTitles(item.raw, lang);
      const marker = L.marker([item.displayLat, item.displayLon], {
        icon: createPinIcon(L, item.markerKind),
        title: primary || item.raw.venue_name || "",
        alt: primary || item.raw.venue_name || "",
      });
      marker.bindPopup(buildPopupHtml(item, lang), {
        maxWidth: popupMaxWidth,
        autoPanPaddingTopLeft: L.point(14, 14),
        autoPanPaddingBottomRight: L.point(14, 62),
      });
      marker.addTo(this.markerLayer);
    }

    setTimeout(() => {
      if (this.map) this.map.invalidateSize();
    }, 60);
  }

  /** Forces Leaflet to recompute container dimensions after switching from a hidden tab. */
  invalidateSize() {
    if (this.map) {
      setTimeout(() => this.map.invalidateSize(), 50);
    }
  }

  renderOfflineFallback({ city, combined, effectiveRadiusKm, lang, onSelectItem }) {
    const sorted = [...combined].sort(
      (a, b) => (a.distance_km ?? 999) - (b.distance_km ?? 999)
    );
    const lookup = new Map();
    const rowsHtml = sorted
      .map((item) => {
        lookup.set(item.id, item);
        return buildOfflineRowHtml(item, lang);
      })
      .join("");

    const centerLabel = city?.center_name || "City Center";
    this.container.innerHTML = `
      <div class="map-shell map-shell--offline">
        <div class="offline-banner">
          <div>
            <h3>${escapeHtml(t(lang, "mapOfflineTitle"))}</h3>
            <p>${escapeHtml(t(lang, "mapOfflineBody", { center: centerLabel }))}</p>
            <p class="map-caption">${escapeHtml(
              t(lang, "mapRadiusCaption", {
                km: Math.round(effectiveRadiusKm),
                center: centerLabel,
              })
            )}</p>
          </div>
        </div>
        <div class="offline-map-list">
          ${rowsHtml || `<p class="empty-inline">${escapeHtml(t(lang, "mapNoCoords"))}</p>`}
        </div>
      </div>
    `;

    this.container.querySelectorAll("[data-offline-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const entry = lookup.get(btn.dataset.offlineId);
        if (entry && onSelectItem) {
          onSelectItem(entry.raw, { isTour: entry.isTour });
        }
      });
    });
  }
}
