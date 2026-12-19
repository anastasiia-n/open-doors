/**
 * Main application controller for Open Doors (Tag der offenen Tür).
 * Zero-build ES module entrypoint managing multi-city manifest loading, state,
 * filters, views, and the detail drawer.
 */

import { getInitialMonth, renderCalendarView } from "./calendar.js";
import { renderDrawer } from "./drawer.js";
import { renderFilterBar, updateFilterSummaryOnly } from "./filter_bar.js";
import {
  applyFilters,
  createDefaultFilters,
  deserializeFiltersFromStorage,
  normalizeDataset,
  serializeFiltersForStorage,
} from "./filters.js";
import {
  escapeHtml,
  formatCityAppTitle,
  formatTimestamp,
  getLocalizedCityName,
  t,
} from "./i18n.js";
import { downloadEventIcs } from "./ics.js";
import { renderListView } from "./list_view.js";
import { MapController } from "./map.js";
import {
  bindSeasonRadarTeaserEvents,
  normalizeAnnualAnchors,
  renderSeasonRadarTeaserHtml,
  renderSeasonRadarView,
} from "./season_radar.js";

const MANIFEST_URLS = ["./data/cities.json", "../web/data/cities.json"];
const LANG_STORAGE_KEY = "open_doors_lang";
const FILTERS_STORAGE_KEY = "open_doors_filters_v1";

const state = {
  manifest: null,
  selectedCitySlug: null,
  dataset: null,
  annualAnchors: [],
  lang: loadInitialLang(),
  activeView: "calendar",
  filters: createDefaultFilters(30),
  defaultDistanceKm: 30,
  calendarYear: 2027,
  calendarMonth: 1,
  // Kept OFF by default so rare one-off open doors aren't buried by daily/weekly factory tours.
  showWeeklyRecurring: false,
  mobileFiltersOpen: false,
  selectedDayIso: null,
  radarSelectedMonth: null,
  drawerItem: null,
};

let mapController = null;

function loadInitialLang() {
  try {
    const saved =
      window.localStorage.getItem(LANG_STORAGE_KEY) || window.localStorage.getItem("mod_lang");
    if (saved === "en" || saved === "de") return saved;
  } catch {
    // Storage may be unavailable in restricted/private browser contexts.
  }
  return "en";
}

function saveLang(lang) {
  try {
    window.localStorage.setItem(LANG_STORAGE_KEY, lang);
  } catch {
    // Storage may be unavailable in restricted/private browser contexts.
  }
}

function loadSavedFilters(defaultDistanceKm = 30) {
  try {
    const raw = window.localStorage.getItem(FILTERS_STORAGE_KEY);
    if (raw) {
      return deserializeFiltersFromStorage(raw, defaultDistanceKm);
    }
  } catch {
    // Storage may be unavailable in restricted/private browser contexts.
  }
  return createDefaultFilters(defaultDistanceKm);
}

function saveFilters(filters) {
  try {
    window.localStorage.setItem(FILTERS_STORAGE_KEY, serializeFiltersForStorage(filters));
  } catch {
    // Storage may be unavailable in restricted/private browser contexts.
  }
}

function clearSavedFilters() {
  try {
    window.localStorage.removeItem(FILTERS_STORAGE_KEY);
  } catch {
    // Storage may be unavailable in restricted/private browser contexts.
  }
}

/**
 * Resolves the active city slug from URL query (`?city=<slug>`) and `cities.json` manifest.
 * Falls back to `manifest.default_city` or the first registered city if the query is absent or unknown.
 * @param {?Object} manifest
 * @param {string=} searchString
 * @returns {string}
 */
export function resolveSelectedCitySlug(manifest, searchString = "") {
  const cities = Array.isArray(manifest?.cities) ? manifest.cities : [];
  const validSlugs = new Set(cities.map((c) => String(c?.slug || "").trim().toLowerCase()).filter(Boolean));
  const params = new URLSearchParams(searchString || "");
  const requested = String(params.get("city") || "").trim().toLowerCase();

  if (requested && (validSlugs.size === 0 || validSlugs.has(requested))) {
    return requested;
  }
  const defaultSlug = String(manifest?.default_city || "").trim().toLowerCase();
  if (defaultSlug && (validSlugs.size === 0 || validSlugs.has(defaultSlug))) {
    return defaultSlug;
  }
  if (cities.length > 0 && cities[0]?.slug) {
    return String(cities[0].slug).trim().toLowerCase();
  }
  return "";
}

/**
 * Builds candidate URLs to fetch a city's `events.json` (static `web/data/` first, then repo `data/`).
 * @param {string} slug
 * @param {?Object=} manifestEntry
 * @returns {Array<string>}
 */
export function buildCityDataUrls(slug, manifestEntry = null) {
  const cleanSlug = String(slug || "").trim().toLowerCase();
  const urls = [];
  if (manifestEntry?.data_path) {
    urls.push(String(manifestEntry.data_path));
  }
  if (cleanSlug) {
    urls.push(`./data/${cleanSlug}/events.json`);
    urls.push(`../data/${cleanSlug}/events.json`);
  }
  return Array.from(new Set(urls));
}

/**
 * Builds candidate URLs to fetch a city's optional `annual_anchors.json`.
 * Returns `[]` immediately when a manifest entry exists without `annual_anchors_path`
 * so cities without a Season Radar file never trigger spurious 404 requests.
 * @param {string} slug
 * @param {?Object=} manifestEntry
 * @returns {Array<string>}
 */
export function buildCityAnnualAnchorsUrls(slug, manifestEntry = null) {
  const cleanSlug = String(slug || "").trim().toLowerCase();
  if (manifestEntry && !manifestEntry.annual_anchors_path) {
    return [];
  }
  const urls = [];
  if (manifestEntry?.annual_anchors_path) {
    urls.push(String(manifestEntry.annual_anchors_path));
  }
  if (cleanSlug) {
    urls.push(`./data/${cleanSlug}/annual_anchors.json`);
  }
  return Array.from(new Set(urls));
}

async function fetchCityAnnualAnchors(slug, manifestEntry = null) {
  const urls = buildCityAnnualAnchorsUrls(slug, manifestEntry);
  for (const url of urls) {
    try {
      const resp = await fetch(url, { cache: "no-cache" });
      if (resp.ok) {
        return normalizeAnnualAnchors(await resp.json()).anchors;
      }
    } catch {
      // Optional file: fall back gracefully to an empty list.
    }
  }
  return [];
}

async function fetchManifest() {
  for (const url of MANIFEST_URLS) {
    try {
      const resp = await fetch(url, { cache: "no-cache" });
      if (resp.ok) {
        const parsed = await resp.json();
        if (parsed && Array.isArray(parsed.cities) && parsed.cities.length > 0) {
          return parsed;
        }
      }
    } catch {
      // Try next manifest path.
    }
  }
  return null;
}

async function fetchCityDataset(slug, manifestEntry = null) {
  const urls = buildCityDataUrls(slug, manifestEntry);
  let lastErr = null;
  for (const url of urls) {
    try {
      const resp = await fetch(url, { cache: "no-cache" });
      if (resp.ok) {
        return normalizeDataset(await resp.json());
      }
      lastErr = new Error(`HTTP ${resp.status} for ${url}`);
    } catch (err) {
      lastErr = err;
    }
  }
  throw lastErr || new Error(`Unable to load events.json for city '${slug}'`);
}

function updateCityQueryParam(slug) {
  try {
    const url = new URL(window.location.href);
    url.searchParams.set("city", slug);
    window.history.replaceState({}, "", url.toString());
  } catch {
    // Ignore history API restrictions in non-HTTP contexts.
  }
}

function renderCityControl(cities, activeSlug, lang) {
  if (!Array.isArray(cities) || cities.length <= 1) return "";

  const optionsHtml = cities
    .map((entry) => {
      const slug = String(entry.slug || "").toLowerCase();
      const label = getLocalizedCityName(entry, lang);
      const selected = slug === activeSlug ? "selected" : "";
      return `<option value="${escapeHtml(slug)}" ${selected}>${escapeHtml(label)}</option>`;
    })
    .join("");

  return `
    <label class="city-selector-wrap">
      <span class="sr-only">${escapeHtml(t(lang, "citySelectorLabel"))}</span>
      <select
        id="city-selector"
        class="city-selector"
        aria-label="${escapeHtml(t(lang, "citySelectorLabel"))}"
      >${optionsHtml}</select>
    </label>
  `;
}

function renderMasthead() {
  const { dataset, lang, manifest, selectedCitySlug } = state;
  const mastheadEl = document.getElementById("masthead");
  if (!mastheadEl || !dataset) return;

  const { city } = dataset;
  const appTitle = formatCityAppTitle(city, lang);
  const manifestCities = Array.isArray(manifest?.cities) && manifest.cities.length > 0
    ? manifest.cities
    : [city];

  document.documentElement.lang = lang;
  document.title = `${appTitle} — Tag der offenen Tür`;

  mastheadEl.innerHTML = `
    <div class="masthead__inner">
      <div class="masthead__brand">
        <div class="masthead__eyebrow">
          <span class="eyebrow-dot" aria-hidden="true"></span>
          <span>${escapeHtml(t(lang, "mastheadEyebrow"))}</span>
        </div>
        <h1 class="masthead__title">${escapeHtml(appTitle)}</h1>
        <p class="masthead__subtitle">${escapeHtml(t(lang, "appSubtitle"))}</p>
      </div>

      <div class="masthead__right">
        <div class="masthead__controls">
          ${renderCityControl(manifestCities, selectedCitySlug || city.slug, lang)}
          <div class="lang-toggle" role="group" aria-label="${escapeHtml(t(lang, "langToggleLabel"))}">
            <button
              type="button"
              class="lang-toggle__btn ${lang === "en" ? "is-active" : ""}"
              data-set-lang="en"
              aria-pressed="${lang === "en" ? "true" : "false"}"
            >EN</button>
            <button
              type="button"
              class="lang-toggle__btn ${lang === "de" ? "is-active" : ""}"
              data-set-lang="de"
              aria-pressed="${lang === "de" ? "true" : "false"}"
            >DE</button>
          </div>
        </div>
      </div>
    </div>
  `;

  mastheadEl.querySelectorAll("[data-set-lang]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const nextLang = btn.dataset.setLang;
      if (nextLang !== state.lang) {
        state.lang = nextLang;
        saveLang(nextLang);
        renderAll();
      }
    });
  });

  const citySelect = mastheadEl.querySelector("#city-selector");
  citySelect?.addEventListener("change", (e) => {
    const nextSlug = String(e.target.value || "").trim().toLowerCase();
    if (nextSlug && nextSlug !== state.selectedCitySlug) {
      selectCity(nextSlug);
    }
  });
}

function openDrawer(item, { isTour = false } = {}) {
  state.drawerItem = { item, isTour };
  renderCurrentDrawer();
}

function closeDrawer() {
  state.drawerItem = null;
  renderCurrentDrawer();
}

function renderCurrentDrawer() {
  renderDrawer(document.getElementById("drawer-root"), {
    drawerItem: state.drawerItem,
    lang: state.lang,
    city: state.dataset?.city || null,
    onClose: closeDrawer,
    onDownloadIcs: (item) => downloadEventIcs(item, state.lang),
  });
}

function renderResultsOnly() {
  if (!state.dataset) return;
  const filtered = applyFilters(state.dataset, state.filters);
  const hasRadar = Array.isArray(state.annualAnchors) && state.annualAnchors.length > 0;
  const cityName = getLocalizedCityName(state.dataset.city, state.lang);

  const calEl = document.getElementById("view-calendar");
  const listEl = document.getElementById("view-list");
  const mapEl = document.getElementById("view-map");
  const radarEl = document.getElementById("view-radar");

  calEl.hidden = state.activeView !== "calendar";
  listEl.hidden = state.activeView !== "list";
  mapEl.hidden = state.activeView !== "map";
  if (radarEl) {
    radarEl.hidden = state.activeView !== "radar" || !hasRadar;
  }

  if (state.activeView === "calendar") {
    renderCalendarView(calEl, {
      year: state.calendarYear,
      month: state.calendarMonth,
      events: filtered.events,
      recurringTours: filtered.recurringTours,
      allFilteredEvents: filtered.events,
      windowObj: state.dataset.window,
      showWeeklyRecurring: state.showWeeklyRecurring,
      lang: state.lang,
      selectedDayIso: state.selectedDayIso,
      onChangeMonth: (y, m) => {
        state.calendarYear = y;
        state.calendarMonth = m;
        state.selectedDayIso = null;
        renderResultsOnly();
      },
      onToggleWeekly: (checked) => {
        state.showWeeklyRecurring = checked;
        renderResultsOnly();
      },
      onSelectEntry: (entry) => openDrawer(entry, { isTour: false }),
      onSelectDay: (iso) => {
        state.selectedDayIso = iso;
        renderResultsOnly();
      },
      onSelectTour: (tour) => openDrawer(tour, { isTour: true }),
    });

    if (hasRadar) {
      const calShell = calEl.querySelector(".cal-shell");
      const teaserHtml = renderSeasonRadarTeaserHtml(state.annualAnchors, {
        lang: state.lang,
        limit: 4,
      });
      if (calShell && teaserHtml) {
        calShell.insertAdjacentHTML("beforeend", teaserHtml);
        bindSeasonRadarTeaserEvents(calShell, {
          anchors: state.annualAnchors,
          lang: state.lang,
          cityName,
          onOpenRadar: (monthOrNull) => {
            state.activeView = "radar";
            state.radarSelectedMonth = monthOrNull ?? null;
            renderAll();
            document.getElementById("filter-bar")?.scrollIntoView({ behavior: "smooth", block: "start" });
          },
        });
      }
    }
  } else if (state.activeView === "list") {
    renderListView(listEl, filtered, {
      lang: state.lang,
      onOpenEvent: (evt) => openDrawer(evt, { isTour: false }),
      onOpenTour: (tour) => openDrawer(tour, { isTour: true }),
      onDownloadIcs: (evt) => downloadEventIcs(evt, state.lang),
    });
  } else if (state.activeView === "map") {
    if (!mapController) {
      mapController = new MapController(mapEl);
    }
    mapController.render({
      city: state.dataset.city,
      events: filtered.events,
      recurringTours: filtered.recurringTours,
      maxDistanceKm: state.filters.maxDistanceKm,
      lang: state.lang,
      onSelectItem: (raw, opts) => openDrawer(raw, opts),
    });
  } else if (state.activeView === "radar" && radarEl && hasRadar) {
    renderSeasonRadarView(radarEl, {
      anchors: state.annualAnchors,
      selectedMonth: state.radarSelectedMonth,
      query: state.filters.query,
      lang: state.lang,
      cityName,
      onSelectMonth: (monthOrNull) => {
        state.radarSelectedMonth = monthOrNull;
        renderResultsOnly();
        updateFilterSummaryOnly(state);
      },
      onResetMonth: () => {
        state.radarSelectedMonth = null;
        renderResultsOnly();
        updateFilterSummaryOnly(state);
      },
    });
  }
}

function renderFooter() {
  const footerEl = document.getElementById("site-footer");
  if (!footerEl || !state.dataset) return;
  const { lang, dataset } = state;
  const cityName = getLocalizedCityName(dataset.city, lang) || t(lang, "appTitleGeneric");
  footerEl.innerHTML = `
    <div class="site-footer__inner">
      <p>${escapeHtml(t(lang, "footerNote", { city: cityName }))}</p>
      <p class="site-footer__meta">
        ${escapeHtml(t(lang, "schemaLabel"))} v${escapeHtml(dataset.schema_version)}
        ${
          dataset.generated_at
            ? ` · ${escapeHtml(t(lang, "lastChecked"))}: ${escapeHtml(
                formatTimestamp(dataset.generated_at, lang)
              )}`
            : ""
        }
      </p>
    </div>
  `;
}

function renderAll() {
  if (!state.dataset) return;
  const filtered = applyFilters(state.dataset, state.filters);
  renderMasthead();
  renderFilterBar(document.getElementById("filter-bar"), {
    state,
    filtered,
    callbacks: {
      onRenderAll: renderAll,
      onRenderResultsOnly: renderResultsOnly,
      onSaveFilters: saveFilters,
      onClearSavedFilters: clearSavedFilters,
      onInvalidateMap: () => mapController?.invalidateSize(),
    },
  });
  renderResultsOnly();
  renderCurrentDrawer();
  renderFooter();
}

async function selectCity(slug, { updateUrl = true } = {}) {
  const statusEl = document.getElementById("app-status");
  if (statusEl) {
    statusEl.innerHTML = `<div class="status-banner">${escapeHtml(
      t(state.lang, "loadingData")
    )}</div>`;
  }

  try {
    const manifestEntry =
      (state.manifest?.cities || []).find((c) => String(c.slug).toLowerCase() === slug) || null;
    const [dataset, annualAnchors] = await Promise.all([
      fetchCityDataset(slug, manifestEntry),
      fetchCityAnnualAnchors(slug, manifestEntry),
    ]);
    state.selectedCitySlug = dataset.city?.slug || slug;
    state.dataset = dataset;
    state.annualAnchors = annualAnchors;
    state.radarSelectedMonth = null;
    state.drawerItem = null;
    state.selectedDayIso = null;

    if (state.activeView === "radar" && annualAnchors.length === 0) {
      state.activeView = "calendar";
    }

    const defaultRadius = Number(dataset.city?.radius_km || 30);
    state.defaultDistanceKm = defaultRadius;
    state.filters = loadSavedFilters(defaultRadius);

    const initialMonth = getInitialMonth(dataset.events, dataset.window);
    state.calendarYear = initialMonth.year;
    state.calendarMonth = initialMonth.month;

    if (updateUrl && state.selectedCitySlug) {
      updateCityQueryParam(state.selectedCitySlug);
    }
    if (statusEl) statusEl.innerHTML = "";
    renderAll();
  } catch (err) {
    if (statusEl) {
      statusEl.innerHTML = `
        <div class="error-card">
          <h2>${escapeHtml(t(state.lang, "loadErrorTitle"))}</h2>
          <p>${escapeHtml(t(state.lang, "loadErrorBody"))}</p>
          <pre class="error-card__detail">${escapeHtml(err?.message || String(err))}</pre>
        </div>
      `;
    }
  }
}

async function init() {
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && state.drawerItem) {
      closeDrawer();
    }
  });

  state.manifest = await fetchManifest();
  const initialSlug = resolveSelectedCitySlug(
    state.manifest,
    typeof window !== "undefined" ? window.location.search : ""
  );
  await selectCity(initialSlug, { updateUrl: false });
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
}
