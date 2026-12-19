/**
 * Filter bar, search box, view tabs, and results counter rendering/event binding.
 */

import {
  CATEGORY_IDS,
  SECTOR_IDS,
  applyFilters,
  countActiveFilters,
  createDefaultFilters,
} from "./filters.js";
import { escapeHtml, t } from "./i18n.js";
import { filterAnnualAnchors } from "./season_radar.js";

function toggleArrayValue(arr, value) {
  return arr.includes(value) ? arr.filter((v) => v !== value) : [...arr, value];
}

function renderFilterPills(ids, activeValues, dataAttr, keyPrefix, extraClass, lang) {
  return ids
    .map((id) => {
      const active = activeValues.includes(id);
      return `
        <button
          type="button"
          class="filter-pill ${extraClass} ${active ? "is-active" : ""}"
          ${dataAttr}="${id}"
          aria-pressed="${active ? "true" : "false"}"
        >
          <span class="filter-pill__dot" aria-hidden="true"></span>
          <span>${escapeHtml(t(lang, `${keyPrefix}${id}`))}</span>
        </button>
      `;
    })
    .join("");
}

function renderBulkControls(groupName, allIds, activeValues, groupLabel, lang) {
  const allSelected = activeValues.length === allIds.length;
  const noneSelected = activeValues.length === 0;
  return `
    <div
      class="filter-group__bulk"
      role="group"
      aria-label="${escapeHtml(t(lang, "bulkToggleAria", { group: groupLabel }))}"
    >
      <button
        type="button"
        class="bulk-btn"
        data-bulk-group="${groupName}"
        data-bulk-action="all"
        ${allSelected ? "disabled" : ""}
      >${escapeHtml(t(lang, "bulkAllOn"))}</button>
      <span class="bulk-sep" aria-hidden="true">/</span>
      <button
        type="button"
        class="bulk-btn"
        data-bulk-group="${groupName}"
        data-bulk-action="none"
        ${noneSelected ? "disabled" : ""}
      >${escapeHtml(t(lang, "bulkAllOff"))}</button>
    </div>
  `;
}

function bindFilterBarEvents(barEl, { state, callbacks }) {
  const {
    onRenderAll,
    onRenderResultsOnly,
    onSaveFilters,
    onClearSavedFilters,
    onInvalidateMap,
  } = callbacks;

  // Update only results + counter on text/slider input so focus and caret position stay intact.
  const searchInput = barEl.querySelector("#search-input");
  searchInput?.addEventListener("input", (e) => {
    state.filters.query = e.target.value;
    onRenderResultsOnly();
    updateFilterSummaryOnly(state);
  });

  barEl.querySelector("[data-clear-search]")?.addEventListener("click", () => {
    state.filters.query = "";
    onRenderAll();
  });

  const viewTabs = Array.from(barEl.querySelectorAll("[data-set-view]"));
  viewTabs.forEach((btn, idx) => {
    btn.addEventListener("click", () => {
      state.activeView = btn.dataset.setView;
      onRenderAll();
      if (state.activeView === "map") {
        onInvalidateMap?.();
      }
    });

    btn.addEventListener("keydown", (e) => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
      e.preventDefault();
      let nextIdx = idx;
      if (e.key === "ArrowRight") nextIdx = (idx + 1) % viewTabs.length;
      else if (e.key === "ArrowLeft") nextIdx = (idx - 1 + viewTabs.length) % viewTabs.length;
      else if (e.key === "Home") nextIdx = 0;
      else if (e.key === "End") nextIdx = viewTabs.length - 1;
      const targetTab = viewTabs[nextIdx];
      if (!targetTab) return;
      state.activeView = targetTab.dataset.setView;
      onRenderAll();
      const updatedTab = document.querySelector(`[data-set-view="${state.activeView}"]`);
      updatedTab?.focus();
      if (state.activeView === "map") {
        onInvalidateMap?.();
      }
    });
  });

  barEl.querySelectorAll("[data-toggle-cat]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.filters.categories = toggleArrayValue(
        state.filters.categories,
        btn.dataset.toggleCat
      );
      onSaveFilters(state.filters);
      onRenderAll();
    });
  });

  barEl.querySelectorAll("[data-toggle-sector]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.filters.sectors = toggleArrayValue(state.filters.sectors, btn.dataset.toggleSector);
      onSaveFilters(state.filters);
      onRenderAll();
    });
  });

  barEl.querySelectorAll("[data-bulk-group]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const group = btn.dataset.bulkGroup;
      const action = btn.dataset.bulkAction;
      if (group === "categories") {
        state.filters.categories = action === "all" ? [...CATEGORY_IDS] : [];
      } else if (group === "sectors") {
        state.filters.sectors = action === "all" ? [...SECTOR_IDS] : [];
      }
      onSaveFilters(state.filters);
      onRenderAll();
    });
  });

  barEl.querySelectorAll("[data-toggle-attr]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.dataset.toggleAttr;
      state.filters[key] = !state.filters[key];
      onSaveFilters(state.filters);
      onRenderAll();
    });
  });

  const slider = barEl.querySelector("#distance-slider");
  slider?.addEventListener("input", (e) => {
    state.filters.maxDistanceKm = Number(e.target.value);
    onSaveFilters(state.filters);
    const readout = barEl.querySelector("#distance-readout");
    if (readout) {
      readout.textContent = t(state.lang, "distanceValue", {
        km: Math.round(state.filters.maxDistanceKm),
      });
    }
    onRenderResultsOnly();
    updateFilterSummaryOnly(state);
  });

  barEl.querySelector("[data-toggle-mobile-filters]")?.addEventListener("click", () => {
    state.mobileFiltersOpen = !state.mobileFiltersOpen;
    renderFilterBar(barEl, {
      state,
      filtered: applyFilters(state.dataset, state.filters),
      callbacks,
    });
  });

  barEl.querySelector("[data-reset-filters]")?.addEventListener("click", () => {
    state.filters = createDefaultFilters(state.defaultDistanceKm);
    onClearSavedFilters();
    onRenderAll();
  });
}

/**
 * Renders the search box, view tabs, category/sector/attribute/distance filters, and summary bar.
 * @param {HTMLElement} barEl
 * @param {{ state: Object, filtered: Object, callbacks: Object }} options
 */
export function renderFilterBar(barEl, { state, filtered, callbacks }) {
  if (!barEl || !state.dataset) return;

  const {
    lang,
    filters,
    activeView,
    defaultDistanceKm,
    mobileFiltersOpen,
    annualAnchors,
    radarSelectedMonth,
  } = state;
  const hasRadar = Array.isArray(annualAnchors) && annualAnchors.length > 0;
  const isRadarView = activeView === "radar" && hasRadar;
  const activeCount = countActiveFilters(filters, defaultDistanceKm);
  const categoriesLabel = t(lang, "filterCategories");
  const sectorsLabel = t(lang, "filterSectors");
  const filterToggleLabel = mobileFiltersOpen
    ? t(lang, "filtersToggleHide")
    : t(lang, "filtersToggleShow");
  const searchPlaceholder = isRadarView
    ? t(lang, "searchRadarPlaceholder")
    : t(lang, "searchPlaceholder");

  const radarFilteredCount = isRadarView
    ? filterAnnualAnchors(annualAnchors, {
        month: radarSelectedMonth,
        query: filters.query,
      }).length
    : annualAnchors.length;

  const catPillsHtml = renderFilterPills(
    CATEGORY_IDS,
    filters.categories,
    "data-toggle-cat",
    "cat_",
    "",
    lang
  );
  const secPillsHtml = renderFilterPills(
    SECTOR_IDS,
    filters.sectors,
    "data-toggle-sector",
    "sec_",
    "filter-pill--sector",
    lang
  );

  const summaryLongText = isRadarView
    ? t(lang, "radarSummaryLong", { shown: radarFilteredCount, total: annualAnchors.length })
    : t(lang, "resultsSummaryLong", {
        events: filtered.events.length,
        tours: filtered.recurringTours.length,
      });

  const summaryShortText = isRadarView
    ? t(lang, "radarSummaryShort", { shown: radarFilteredCount, total: annualAnchors.length })
    : t(lang, "resultsSummary", {
        events: filtered.events.length,
        tours: filtered.recurringTours.length,
      });

  barEl.innerHTML = `
    <div class="controls-top">
      <div class="search-box">
        <span class="search-box__icon" aria-hidden="true">⌕</span>
        <input
          type="search"
          id="search-input"
          class="search-box__input"
          value="${escapeHtml(filters.query)}"
          placeholder="${escapeHtml(searchPlaceholder)}"
          aria-label="${escapeHtml(searchPlaceholder)}"
        />
        <button
          type="button"
          class="search-box__clear"
          data-clear-search
          aria-label="${escapeHtml(t(lang, "clearSearch"))}"
          ${filters.query ? "" : "hidden"}
        >×</button>
      </div>

      <nav class="view-tabs" role="tablist" aria-label="View mode">
        <button
          type="button"
          role="tab"
          id="tab-calendar"
          aria-controls="view-calendar"
          tabindex="${activeView === "calendar" ? "0" : "-1"}"
          class="view-tab ${activeView === "calendar" ? "is-active" : ""}"
          data-set-view="calendar"
          aria-selected="${activeView === "calendar" ? "true" : "false"}"
        >${escapeHtml(t(lang, "tabCalendar"))}</button>
        <button
          type="button"
          role="tab"
          id="tab-list"
          aria-controls="view-list"
          tabindex="${activeView === "list" ? "0" : "-1"}"
          class="view-tab ${activeView === "list" ? "is-active" : ""}"
          data-set-view="list"
          aria-selected="${activeView === "list" ? "true" : "false"}"
        >${escapeHtml(t(lang, "tabList"))}</button>
        <button
          type="button"
          role="tab"
          id="tab-map"
          aria-controls="view-map"
          tabindex="${activeView === "map" ? "0" : "-1"}"
          class="view-tab ${activeView === "map" ? "is-active" : ""}"
          data-set-view="map"
          aria-selected="${activeView === "map" ? "true" : "false"}"
        >${escapeHtml(t(lang, "tabMap"))}</button>
        ${
          hasRadar
            ? `<button
                 type="button"
                 role="tab"
                 id="tab-radar"
                 aria-controls="view-radar"
                 tabindex="${activeView === "radar" ? "0" : "-1"}"
                 class="view-tab view-tab--radar ${activeView === "radar" ? "is-active" : ""}"
                 data-set-view="radar"
                 aria-selected="${activeView === "radar" ? "true" : "false"}"
               >${escapeHtml(t(lang, "tabRadar"))}</button>`
            : ""
        }
      </nav>
    </div>

    <div id="filter-rows-panel" class="filter-rows ${mobileFiltersOpen ? "is-mobile-open" : ""}" ${
      isRadarView ? "hidden" : ""
    }>
      <div class="filter-group">
        <div class="filter-group__head">
          <span class="filter-group__label">${escapeHtml(categoriesLabel)}</span>
          ${renderBulkControls("categories", CATEGORY_IDS, filters.categories, categoriesLabel, lang)}
        </div>
        <div class="pill-wrap">${catPillsHtml}</div>
      </div>

      <div class="filter-group">
        <div class="filter-group__head">
          <span class="filter-group__label">${escapeHtml(sectorsLabel)}</span>
          ${renderBulkControls("sectors", SECTOR_IDS, filters.sectors, sectorsLabel, lang)}
        </div>
        <div class="pill-wrap">${secPillsHtml}</div>
      </div>

      <div class="filter-group filter-group--inline">
        <div class="attr-group">
          <span class="filter-group__label">${escapeHtml(t(lang, "filterAttributes"))}</span>
          <div class="pill-wrap">
            <button
              type="button"
              class="filter-pill filter-pill--attr ${filters.freeOnly ? "is-active" : ""}"
              data-toggle-attr="freeOnly"
              aria-pressed="${filters.freeOnly ? "true" : "false"}"
            >
              <span class="filter-pill__dot" aria-hidden="true"></span>
              <span>${escapeHtml(t(lang, "attrFree"))}</span>
            </button>
            <button
              type="button"
              class="filter-pill filter-pill--attr ${filters.noRegistrationOnly ? "is-active" : ""}"
              data-toggle-attr="noRegistrationOnly"
              aria-pressed="${filters.noRegistrationOnly ? "true" : "false"}"
            >
              <span class="filter-pill__dot" aria-hidden="true"></span>
              <span>${escapeHtml(t(lang, "attrNoReg"))}</span>
            </button>
            <button
              type="button"
              class="filter-pill filter-pill--attr ${filters.kidFriendlyOnly ? "is-active" : ""}"
              data-toggle-attr="kidFriendlyOnly"
              aria-pressed="${filters.kidFriendlyOnly ? "true" : "false"}"
            >
              <span class="filter-pill__dot" aria-hidden="true"></span>
              <span>${escapeHtml(t(lang, "attrKidFriendly"))}</span>
            </button>
          </div>
        </div>

        <div class="distance-control">
          <label for="distance-slider" class="filter-group__label">
            ${escapeHtml(t(lang, "filterDistance"))}:
            <strong id="distance-readout">${escapeHtml(
              t(lang, "distanceValue", { km: Math.round(filters.maxDistanceKm) })
            )}</strong>
          </label>
          <input
            type="range"
            id="distance-slider"
            min="0"
            max="35"
            step="1"
            value="${Math.round(filters.maxDistanceKm)}"
          />
        </div>
      </div>
    </div>

    <div class="filter-footer">
      <button
        type="button"
        class="filter-mobile-toggle ${mobileFiltersOpen ? "is-open" : ""}"
        data-toggle-mobile-filters
        aria-expanded="${mobileFiltersOpen ? "true" : "false"}"
        aria-controls="filter-rows-panel"
        ${isRadarView ? "hidden" : ""}
      >
        <span>${escapeHtml(filterToggleLabel)}</span>
        <span class="filter-mobile-toggle__badge" data-mobile-filter-badge ${
          activeCount > 0 ? "" : "hidden"
        }>${activeCount}</span>
        <span class="filter-mobile-toggle__chev" aria-hidden="true">▾</span>
      </button>

      <div class="results-counter">
        <span class="results-counter--long">${escapeHtml(summaryLongText)}</span>
        <span class="results-counter--short">${escapeHtml(summaryShortText)}</span>
      </div>

      <button
        type="button"
        class="btn btn--ghost btn--sm"
        data-reset-filters
        ${!isRadarView && activeCount > 0 ? "" : "hidden"}
      >
        ${escapeHtml(t(lang, "resetFilters"))} (${activeCount})
      </button>
    </div>
  `;

  bindFilterBarEvents(barEl, { state, callbacks });
}

/**
 * Updates only the results counter, filter badge, and clear/reset button visibility
 * without re-rendering the search input or distance slider.
 * @param {Object} state
 */
export function updateFilterSummaryOnly(state) {
  const isRadarView =
    state.activeView === "radar" && Array.isArray(state.annualAnchors) && state.annualAnchors.length > 0;
  const filtered = applyFilters(state.dataset, state.filters);
  const activeCount = countActiveFilters(state.filters, state.defaultDistanceKm);

  const radarFilteredCount = isRadarView
    ? filterAnnualAnchors(state.annualAnchors, {
        month: state.radarSelectedMonth,
        query: state.filters.query,
      }).length
    : state.annualAnchors.length;

  const longCounterEl = document.querySelector(".results-counter--long");
  if (longCounterEl) {
    longCounterEl.textContent = isRadarView
      ? t(state.lang, "radarSummaryLong", {
          shown: radarFilteredCount,
          total: state.annualAnchors.length,
        })
      : t(state.lang, "resultsSummaryLong", {
          events: filtered.events.length,
          tours: filtered.recurringTours.length,
        });
  }
  const shortCounterEl = document.querySelector(".results-counter--short");
  if (shortCounterEl) {
    shortCounterEl.textContent = isRadarView
      ? t(state.lang, "radarSummaryShort", {
          shown: radarFilteredCount,
          total: state.annualAnchors.length,
        })
      : t(state.lang, "resultsSummary", {
          events: filtered.events.length,
          tours: filtered.recurringTours.length,
        });
  }
  const badgeEl = document.querySelector("[data-mobile-filter-badge]");
  if (badgeEl) {
    badgeEl.hidden = isRadarView || activeCount === 0;
    badgeEl.textContent = String(activeCount);
  }
  const clearBtn = document.querySelector("[data-clear-search]");
  if (clearBtn) clearBtn.hidden = !state.filters.query;

  const resetBtn = document.querySelector("[data-reset-filters]");
  if (resetBtn) {
    resetBtn.hidden = isRadarView || activeCount === 0;
    resetBtn.textContent = `${t(state.lang, "resetFilters")} (${activeCount})`;
  }
}
