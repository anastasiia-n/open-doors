/**
 * 12-Month Season Radar — pure anchor date math, month grouping, and DOM renderers
 * for Munich & city-plugin annual/biennial Locked-Door open-day horizons.
 *
 * Pure helpers have zero DOM dependencies so they run directly in Node unit tests.
 */

import {
  MONTHS_LONG,
  MONTHS_SHORT,
  escapeHtml,
  formatIsoDateShort,
  getBilingualTitles,
  pickLocalized,
  t,
} from "./i18n.js";
import {
  addDaysToIsoDate,
  buildAnchorReminderEvent,
  buildGoogleCalendarUrl,
  downloadEventIcs,
} from "./ics.js";

const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

function getTodayIsoDate() {
  const now = new Date();
  const y = String(now.getFullYear()).padStart(4, "0");
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function normalizeIsoDate(value) {
  if (typeof value !== "string") return null;
  const trimmed = value.trim();
  return ISO_DATE_RE.test(trimmed) ? trimmed : null;
}

function normalizeHighlights(list) {
  if (!Array.isArray(list)) return [];
  return list
    .map((item) => String(item ?? "").trim())
    .filter(Boolean);
}

/**
 * Normalizes a city's `annual_anchors.json` payload (or raw anchor array) into a
 * consistent structure safe for date calculations and UI rendering.
 * @param {?Object|Array<Object>} raw
 * @returns {{schema_version: string, city_slug: string, anchors: Array<Object>}}
 */
export function normalizeAnnualAnchors(raw) {
  const sourceList = Array.isArray(raw)
    ? raw
    : Array.isArray(raw?.anchors)
    ? raw.anchors
    : [];

  const anchors = sourceList
    .filter((item) => item && typeof item === "object")
    .map((item, idx) => {
      const monthNum = Math.trunc(Number(item.month));
      const month = Number.isInteger(monthNum) && monthNum >= 1 && monthNum <= 12 ? monthNum : 1;

      const rawEnd = item.end_month !== null && item.end_month !== undefined
        ? Math.trunc(Number(item.end_month))
        : null;
      const endMonth =
        rawEnd !== null && Number.isInteger(rawEnd) && rawEnd >= month && rawEnd <= 12
          ? rawEnd
          : null;

      const cadence = item.cadence === "biennial" ? "biennial" : "annual";
      const biennialParity =
        item.biennial_parity === "odd" || item.biennial_parity === "even"
          ? item.biennial_parity
          : null;

      const rawTypicalDay = Number(item.typical_day);
      const typicalDay = Number.isFinite(rawTypicalDay)
        ? Math.max(1, Math.min(28, Math.trunc(rawTypicalDay)))
        : 15;

      const rawLeadDays = Number(item.reminder_lead_days);
      const reminderLeadDays = Number.isFinite(rawLeadDays)
        ? Math.max(0, Math.round(rawLeadDays))
        : 21;

      const confirmedDate = normalizeIsoDate(item.confirmed_date);
      const confirmedEndDate = normalizeIsoDate(item.confirmed_end_date) || confirmedDate;

      return {
        id: String(item.id || `anchor_${month}_${idx}`),
        month,
        end_month: endMonth,
        cadence,
        biennial_parity: biennialParity,
        typical_timing_en: String(item.typical_timing_en || "").trim(),
        typical_timing_de: String(item.typical_timing_de || "").trim(),
        confirmed_date: confirmedDate,
        confirmed_end_date: confirmedEndDate,
        typical_day: typicalDay,
        reminder_lead_days: reminderLeadDays,
        title_en: String(item.title_en || "").trim(),
        title_de: String(item.title_de || "").trim(),
        hook_en: String(item.hook_en || "").trim(),
        hook_de: String(item.hook_de || "").trim(),
        highlights_en: normalizeHighlights(item.highlights_en),
        highlights_de: normalizeHighlights(item.highlights_de),
        registration_note_en: String(item.registration_note_en || "").trim(),
        registration_note_de: String(item.registration_note_de || "").trim(),
        sector: item.sector ? String(item.sector).trim() : null,
        free_entry: Boolean(item.free_entry),
        official_url: String(item.official_url || "").trim(),
      };
    });

  return {
    schema_version: String((!Array.isArray(raw) && raw?.schema_version) || "1.0"),
    city_slug: String((!Array.isArray(raw) && raw?.city_slug) || ""),
    anchors,
  };
}

/**
 * Computes the next upcoming ISO `YYYY-MM-DD` date for an annual or biennial anchor
 * relative to `referenceIsoDate`.
 *
 * Uses `confirmed_date` when it (or `confirmed_end_date`) is on or after `referenceIsoDate`.
 * Otherwise projects from `(month, typical_day)` and respects `biennial_parity` (`"odd"` | `"even"`).
 * @param {Object} anchor
 * @param {string=} referenceIsoDate
 * @returns {string}
 */
export function computeNextOccurrenceDate(anchor, referenceIsoDate = getTodayIsoDate()) {
  const refIso = normalizeIsoDate(referenceIsoDate) || getTodayIsoDate();
  const confirmed = normalizeIsoDate(anchor?.confirmed_date);
  const confirmedEnd = normalizeIsoDate(anchor?.confirmed_end_date) || confirmed;

  if (confirmed && confirmedEnd && confirmedEnd >= refIso) {
    return confirmed;
  }

  const refYear = Number(refIso.slice(0, 4));
  const month = Math.max(1, Math.min(12, Math.trunc(Number(anchor?.month) || 1)));
  const day = Math.max(1, Math.min(28, Math.trunc(Number(anchor?.typical_day) || 15)));
  const mm = String(month).padStart(2, "0");
  const dd = String(day).padStart(2, "0");

  let year = refYear;
  const candidate = `${String(year).padStart(4, "0")}-${mm}-${dd}`;
  if (candidate < refIso) {
    year += 1;
  }

  if (anchor?.cadence === "biennial") {
    const parity = anchor.biennial_parity;
    if (parity === "odd" && year % 2 === 0) {
      year += 1;
    } else if (parity === "even" && year % 2 !== 0) {
      year += 1;
    }
  }

  return `${String(year).padStart(4, "0")}-${mm}-${dd}`;
}

/**
 * Computes the ISO `YYYY-MM-DD` Booking Watch reminder date `reminderLeadDays`
 * before `targetIsoDate`.
 * @param {string} targetIsoDate
 * @param {number=} reminderLeadDays
 * @returns {string}
 */
export function computeBookingWatchDate(targetIsoDate, reminderLeadDays = 21) {
  const target = normalizeIsoDate(targetIsoDate);
  if (!target) return "";
  const lead = Math.max(0, Math.round(Number(reminderLeadDays) || 0));
  return addDaysToIsoDate(target, -lead);
}

/**
 * Groups annual anchors by calendar month (`1..12`). Multi-month anchors spanning
 * `month..end_month` are indexed in every month within their span so clicking any
 * covered month on the 12-month horizon shows them.
 * @param {Array<Object>} anchors
 * @returns {Record<number, Array<Object>>}
 */
export function groupAnchorsByMonth(anchors = []) {
  const byMonth = {};
  for (let m = 1; m <= 12; m += 1) {
    byMonth[m] = [];
  }

  for (const anchor of anchors || []) {
    if (!anchor) continue;
    const startMonth = Math.max(1, Math.min(12, Math.trunc(Number(anchor.month) || 1)));
    const rawEnd =
      anchor.end_month !== null && anchor.end_month !== undefined
        ? Math.trunc(Number(anchor.end_month))
        : startMonth;
    const endMonth = rawEnd >= startMonth && rawEnd <= 12 ? rawEnd : startMonth;

    for (let m = startMonth; m <= endMonth; m += 1) {
      byMonth[m].push(anchor);
    }
  }

  return byMonth;
}

/**
 * Enriches an anchor with computed next occurrence date, booking watch date, and
 * confirmed status relative to `referenceIsoDate`.
 * @param {Object} anchor
 * @param {string=} referenceIsoDate
 * @returns {Object}
 */
export function enrichAnchorSchedule(anchor, referenceIsoDate = getTodayIsoDate()) {
  const refIso = normalizeIsoDate(referenceIsoDate) || getTodayIsoDate();
  const nextOccurrenceDate = computeNextOccurrenceDate(anchor, refIso);
  const bookingWatchDate = computeBookingWatchDate(nextOccurrenceDate, anchor.reminder_lead_days);
  const confirmedEnd = normalizeIsoDate(anchor.confirmed_end_date) || normalizeIsoDate(anchor.confirmed_date);
  const isConfirmed = Boolean(
    anchor.confirmed_date && confirmedEnd && confirmedEnd >= refIso && nextOccurrenceDate === anchor.confirmed_date
  );
  const watchIsActiveNow = Boolean(bookingWatchDate && bookingWatchDate <= refIso);

  return {
    ...anchor,
    nextOccurrenceDate,
    bookingWatchDate,
    isConfirmed,
    watchIsActiveNow,
  };
}

/**
 * Returns the next `limit` upcoming annual anchors sorted chronologically by their
 * next occurrence date relative to `referenceIsoDate`.
 * @param {Array<Object>} anchors
 * @param {string=} referenceIsoDate
 * @param {number=} limit
 * @returns {Array<Object>}
 */
export function getUpcomingRadarHighlights(
  anchors = [],
  referenceIsoDate = getTodayIsoDate(),
  limit = 4
) {
  const refIso = normalizeIsoDate(referenceIsoDate) || getTodayIsoDate();
  const enriched = (anchors || [])
    .filter(Boolean)
    .map((anchor) => enrichAnchorSchedule(anchor, refIso))
    .sort((a, b) => {
      const dateCmp = a.nextOccurrenceDate.localeCompare(b.nextOccurrenceDate);
      if (dateCmp !== 0) return dateCmp;
      if (a.month !== b.month) return a.month - b.month;
      return (a.title_en || a.title_de || "").localeCompare(b.title_en || b.title_de || "");
    });

  const cap = Number.isFinite(Number(limit)) && Number(limit) > 0 ? Math.trunc(Number(limit)) : 4;
  return enriched.slice(0, cap);
}

/**
 * Filters annual anchors by optional selected month (`1..12`) and free-text query.
 * Returns unique anchors sorted chronologically from `referenceIsoDate`.
 * @param {Array<Object>} anchors
 * @param {{month?: ?number, query?: string, referenceIsoDate?: string}=} options
 * @returns {Array<Object>}
 */
export function filterAnnualAnchors(
  anchors = [],
  { month = null, query = "", referenceIsoDate = getTodayIsoDate() } = {}
) {
  const refIso = normalizeIsoDate(referenceIsoDate) || getTodayIsoDate();
  const trimmed = String(query || "").trim().toLowerCase();
  const tokens = trimmed ? trimmed.split(/\s+/).filter(Boolean) : [];

  const list = (anchors || []).filter((anchor) => {
    if (!anchor) return false;

    if (month !== null && month !== undefined) {
      const startMonth = anchor.month;
      const endMonth = anchor.end_month || startMonth;
      if (month < startMonth || month > endMonth) return false;
    }

    if (tokens.length > 0) {
      const haystack = [
        anchor.title_en,
        anchor.title_de,
        anchor.hook_en,
        anchor.hook_de,
        anchor.typical_timing_en,
        anchor.typical_timing_de,
        anchor.registration_note_en,
        anchor.registration_note_de,
        ...(anchor.highlights_en || []),
        ...(anchor.highlights_de || []),
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();

      if (!tokens.every((tok) => haystack.includes(tok))) return false;
    }

    return true;
  });

  return list
    .map((anchor) => enrichAnchorSchedule(anchor, refIso))
    .sort((a, b) => {
      const dateCmp = a.nextOccurrenceDate.localeCompare(b.nextOccurrenceDate);
      if (dateCmp !== 0) return dateCmp;
      if (a.month !== b.month) return a.month - b.month;
      return (a.title_en || a.title_de || "").localeCompare(b.title_en || b.title_de || "");
    });
}

function formatLeadHint(leadDays, lang) {
  const days = Math.max(0, Math.round(Number(leadDays) || 0));
  if (days >= 14 && days % 7 === 0) {
    return t(lang, "radarWatchLead", { weeks: Math.round(days / 7) });
  }
  return t(lang, "radarWatchLeadDays", { days });
}

function formatAnchorMonthSpan(anchor, lang) {
  const shortMonths = MONTHS_SHORT[lang] || MONTHS_SHORT.en;
  const startLabel = shortMonths[anchor.month - 1] || "";
  if (anchor.end_month && anchor.end_month !== anchor.month) {
    const endLabel = shortMonths[anchor.end_month - 1] || "";
    return `${startLabel}–${endLabel}`;
  }
  return startLabel;
}

function renderHorizonBar(byMonth, { currentMonth, selectedMonth, lang }) {
  const shortMonths = MONTHS_SHORT[lang] || MONTHS_SHORT.en;
  const longMonths = MONTHS_LONG[lang] || MONTHS_LONG.en;

  const tilesHtml = Array.from({ length: 12 }, (_, idx) => {
    const m = idx + 1;
    const count = (byMonth[m] || []).length;
    const isNow = m === currentMonth;
    const isSelected = selectedMonth === m;
    const isPeak = count >= 2;

    const dotsHtml =
      count > 0
        ? Array.from({ length: Math.min(count, 4) })
            .map(() => `<span class="radar-month__dot" aria-hidden="true"></span>`)
            .join("")
        : `<span class="radar-month__quiet" aria-hidden="true">—</span>`;

    const classes = [
      "radar-month-btn",
      isNow ? "is-now" : "",
      isSelected ? "is-selected" : "",
      isPeak ? "is-peak" : "",
      count === 0 ? "is-quiet" : "has-anchors",
    ]
      .filter(Boolean)
      .join(" ");

    return `
      <button
        type="button"
        class="${classes}"
        data-radar-month="${m}"
        aria-pressed="${isSelected ? "true" : "false"}"
        aria-label="${escapeHtml(longMonths[idx])}: ${count}"
      >
        <span class="radar-month__top">
          <span class="radar-month__name">${escapeHtml(shortMonths[idx])}</span>
          ${isNow ? `<span class="radar-month__now">${escapeHtml(t(lang, "radarNowBadge"))}</span>` : ""}
        </span>
        <span class="radar-month__dots">${dotsHtml}</span>
        <span class="radar-month__count">
          ${count > 0 ? count : escapeHtml(t(lang, "radarQuietMonth"))}
        </span>
      </button>
    `;
  }).join("");

  return `
    <section class="radar-horizon" aria-label="${escapeHtml(t(lang, "radarHorizonAria"))}">
      <div class="radar-horizon__header">
        <div>
          <h2 class="radar-horizon__title">${escapeHtml(t(lang, "radarTitle"))}</h2>
          <p class="radar-horizon__sub">${escapeHtml(t(lang, "radarSubtitle"))}</p>
        </div>
        <div class="radar-horizon__meta">
          <span class="radar-peak-note">${escapeHtml(t(lang, "radarPeakHint"))}</span>
          <button
            type="button"
            class="month-chip ${selectedMonth === null ? "is-active" : ""}"
            data-radar-month-reset
            aria-pressed="${selectedMonth === null ? "true" : "false"}"
          >${escapeHtml(t(lang, "radarAllMonths"))}</button>
        </div>
      </div>

      <div class="radar-months-grid" role="group" aria-label="${escapeHtml(t(lang, "radarHorizonAria"))}">
        ${tilesHtml}
      </div>
    </section>
  `;
}

function renderAnchorCard(anchor, { lang, referenceIsoDate, cityName }) {
  const { primary, secondary } = getBilingualTitles(anchor, lang);
  const hook = pickLocalized(anchor, "hook", lang);
  const timing = pickLocalized(anchor, "typical_timing", lang);
  const regNote = pickLocalized(anchor, "registration_note", lang);
  const highlights =
    lang === "de"
      ? anchor.highlights_de.length > 0
        ? anchor.highlights_de
        : anchor.highlights_en
      : anchor.highlights_en.length > 0
      ? anchor.highlights_en
      : anchor.highlights_de;

  const monthSpan = formatAnchorMonthSpan(anchor, lang);
  const nextYear = anchor.nextOccurrenceDate.slice(0, 4);
  const statusClass = anchor.isConfirmed ? "badge--radar-confirmed" : "badge--radar-expected";
  const statusLabel = anchor.isConfirmed
    ? t(lang, "radarStatusConfirmed")
    : t(lang, "radarStatusExpected");
  const cadenceLabel =
    anchor.cadence === "biennial"
      ? t(lang, "radarCadenceBiennial")
      : t(lang, "radarCadenceAnnual");
  const sectorLabel = anchor.sector ? t(lang, `sec_${anchor.sector}`) : "";

  const reminderEvent = buildAnchorReminderEvent(anchor, {
    referenceDate: referenceIsoDate,
    lang,
    cityName,
  });
  const gcalUrl = buildGoogleCalendarUrl(reminderEvent, { lang });

  const watchDateLabel = anchor.watchIsActiveNow
    ? t(lang, "radarWatchNow")
    : formatIsoDateShort(anchor.bookingWatchDate, lang);
  const leadHint = formatLeadHint(anchor.reminder_lead_days, lang);

  return `
    <article class="radar-card" data-anchor-id="${escapeHtml(anchor.id)}">
      <div class="radar-card__top">
        <span class="radar-month-tag">${escapeHtml(monthSpan)} ${escapeHtml(nextYear)}</span>
        <span class="badge ${statusClass}">${escapeHtml(statusLabel)}</span>
        <span class="badge badge--cadence">${escapeHtml(cadenceLabel)}</span>
        ${
          anchor.free_entry
            ? `<span class="badge badge--free">${escapeHtml(t(lang, "tag_free_entry"))}</span>`
            : ""
        }
        ${
          sectorLabel
            ? `<span class="badge badge--sector">${escapeHtml(sectorLabel)}</span>`
            : ""
        }
      </div>

      ${timing ? `<p class="radar-card__timing">${escapeHtml(timing)}</p>` : ""}

      <h3 class="radar-card__title">${escapeHtml(primary)}</h3>
      ${secondary ? `<p class="radar-card__de">${escapeHtml(secondary)}</p>` : ""}

      ${hook ? `<p class="radar-card__hook">${escapeHtml(hook)}</p>` : ""}

      ${
        highlights.length > 0
          ? `<div class="radar-highlights">
               ${highlights
                 .map((chip) => `<span class="radar-highlight-chip">${escapeHtml(chip)}</span>`)
                 .join("")}
             </div>`
          : ""
      }

      <div class="radar-watch-box">
        <div class="radar-watch-box__head">
          <span class="radar-watch-box__label">${escapeHtml(t(lang, "radarWatchLabel"))}</span>
          <strong class="radar-watch-box__date">${escapeHtml(watchDateLabel)}</strong>
          <span class="radar-watch-box__lead">· ${escapeHtml(leadHint)}</span>
        </div>
        ${regNote ? `<p class="radar-watch-box__note">${escapeHtml(regNote)}</p>` : ""}
      </div>

      <div class="radar-card__actions">
        <button
          type="button"
          class="btn btn--secondary btn--sm"
          data-radar-ics="${escapeHtml(anchor.id)}"
        >
          ↓ ${escapeHtml(t(lang, "radarReminderIcs"))}
        </button>
        <a
          class="btn btn--ghost btn--sm"
          href="${escapeHtml(gcalUrl)}"
          target="_blank"
          rel="noopener noreferrer"
        >
          + ${escapeHtml(t(lang, "radarGoogleCal"))}
        </a>
        ${
          anchor.official_url
            ? `<a
                 class="btn btn--link btn--sm"
                 href="${escapeHtml(anchor.official_url)}"
                 target="_blank"
                 rel="noopener noreferrer"
               >${escapeHtml(t(lang, "radarOfficialPage"))} ↗</a>`
            : ""
        }
      </div>
    </article>
  `;
}

/**
 * Renders the full 12-Month Season Radar view into `container`.
 * @param {HTMLElement} container
 * @param {Object} options
 */
export function renderSeasonRadarView(
  container,
  {
    anchors = [],
    selectedMonth = null,
    query = "",
    lang = "en",
    cityName = "",
    referenceIsoDate = getTodayIsoDate(),
    onSelectMonth,
    onResetMonth,
  }
) {
  const refIso = normalizeIsoDate(referenceIsoDate) || getTodayIsoDate();
  const currentMonth = Number(refIso.slice(5, 7));
  const byMonth = groupAnchorsByMonth(anchors);
  const visibleAnchors = filterAnnualAnchors(anchors, {
    month: selectedMonth,
    query,
    referenceIsoDate: refIso,
  });

  const anchorLookup = new Map(visibleAnchors.map((a) => [a.id, a]));
  const longMonths = MONTHS_LONG[lang] || MONTHS_LONG.en;

  const activeFilterBarHtml =
    selectedMonth !== null
      ? `<div class="radar-active-filter">
           <span>${escapeHtml(
             t(lang, "radarFilteringMonth", { month: longMonths[selectedMonth - 1] || "" })
           )}</span>
           <button type="button" class="btn btn--ghost btn--sm" data-radar-month-reset>
             ${escapeHtml(t(lang, "radarAllMonths"))}
           </button>
         </div>`
      : "";

  const cardsHtml =
    visibleAnchors.length > 0
      ? `<div class="radar-grid">
           ${visibleAnchors
             .map((anchor) =>
               renderAnchorCard(anchor, {
                 lang,
                 referenceIsoDate: refIso,
                 cityName,
               })
             )
             .join("")}
         </div>`
      : `<div class="empty-card">
           <h3>${escapeHtml(
             query ? t(lang, "radarEmptySearchTitle") : t(lang, "radarEmptyTitle")
           )}</h3>
           <p>${escapeHtml(
             query ? t(lang, "radarEmptySearchBody") : t(lang, "radarEmptyBody")
           )}</p>
         </div>`;

  container.innerHTML = `
    <div class="radar-shell">
      ${renderHorizonBar(byMonth, { currentMonth, selectedMonth, lang })}
      ${activeFilterBarHtml}
      ${cardsHtml}
    </div>
  `;

  container.querySelectorAll("[data-radar-month]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const m = Number(btn.dataset.radarMonth);
      if (onSelectMonth) {
        onSelectMonth(selectedMonth === m ? null : m);
      }
    });
  });

  container.querySelectorAll("[data-radar-month-reset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (onResetMonth) onResetMonth();
    });
  });

  container.querySelectorAll("[data-radar-ics]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const anchor = anchorLookup.get(btn.dataset.radarIcs);
      if (!anchor) return;
      const reminderEvt = buildAnchorReminderEvent(anchor, {
        referenceDate: refIso,
        lang,
        cityName,
      });
      downloadEventIcs(reminderEvt, lang);
    });
  });
}

/**
 * Renders the compact "Coming Later This Year · 12-Month Season Radar" teaser strip
 * shown beneath the Year-Round section inside the Calendar view.
 * Returns an empty string when a city has no annual anchors.
 * @param {Array<Object>} anchors
 * @param {{lang?: string, referenceIsoDate?: string, limit?: number}=} options
 * @returns {string}
 */
export function renderSeasonRadarTeaserHtml(
  anchors = [],
  { lang = "en", referenceIsoDate = getTodayIsoDate(), limit = 4 } = {}
) {
  if (!Array.isArray(anchors) || anchors.length === 0) return "";

  const refIso = normalizeIsoDate(referenceIsoDate) || getTodayIsoDate();
  const highlights = getUpcomingRadarHighlights(anchors, refIso, limit);
  if (highlights.length === 0) return "";

  const cardsHtml = highlights
    .map((anchor) => {
      const { primary, secondary } = getBilingualTitles(anchor, lang);
      const hook = pickLocalized(anchor, "hook", lang);
      const monthSpan = formatAnchorMonthSpan(anchor, lang);
      const nextYear = anchor.nextOccurrenceDate.slice(0, 4);
      const statusClass = anchor.isConfirmed ? "badge--radar-confirmed" : "badge--radar-expected";
      const statusLabel = anchor.isConfirmed
        ? t(lang, "radarStatusConfirmed")
        : t(lang, "radarStatusExpected");
      const cadenceLabel =
        anchor.cadence === "biennial"
          ? t(lang, "radarCadenceBiennial")
          : t(lang, "radarCadenceAnnual");
      const watchDateLabel = anchor.watchIsActiveNow
        ? t(lang, "radarWatchNow")
        : formatIsoDateShort(anchor.bookingWatchDate, lang);

      return `
        <article class="strip-card radar-teaser-card">
          <div class="strip-card__badges">
            <span class="radar-month-tag radar-month-tag--sm">${escapeHtml(monthSpan)} ${escapeHtml(
              nextYear
            )}</span>
            <span class="badge ${statusClass}">${escapeHtml(statusLabel)}</span>
            <span class="badge badge--cadence">${escapeHtml(cadenceLabel)}</span>
          </div>
          <h4 class="strip-card__title">${escapeHtml(primary)}</h4>
          ${secondary ? `<p class="strip-card__de">${escapeHtml(secondary)}</p>` : ""}
          ${hook ? `<p class="strip-card__sched radar-teaser-card__hook">${escapeHtml(hook)}</p>` : ""}
          <div class="radar-teaser-card__watch">
            <span>${escapeHtml(t(lang, "radarWatchLabel"))}:</span>
            <strong>${escapeHtml(watchDateLabel)}</strong>
          </div>
          <div class="strip-card__actions">
            <button
              type="button"
              class="btn btn--secondary btn--sm"
              data-teaser-radar-ics="${escapeHtml(anchor.id)}"
            >↓ ${escapeHtml(t(lang, "radarReminderIcs"))}</button>
            <button
              type="button"
              class="btn btn--link btn--sm"
              data-open-radar-month="${anchor.month}"
            >${escapeHtml(t(lang, "radarTeaserExploreMonth"))} →</button>
          </div>
        </article>
      `;
    })
    .join("");

  return `
    <section class="radar-teaser-strip" aria-labelledby="radar-teaser-heading">
      <div class="section-head radar-teaser-strip__head">
        <div>
          <h3 id="radar-teaser-heading">${escapeHtml(t(lang, "radarTeaserTitle"))}</h3>
          <p class="section-sub">${escapeHtml(t(lang, "radarTeaserSubtitle"))}</p>
        </div>
        <button type="button" class="btn btn--primary btn--sm" data-open-radar-view>
          ${escapeHtml(t(lang, "radarTeaserViewAll"))} →
        </button>
      </div>
      <div class="strip-grid">${cardsHtml}</div>
    </section>
  `;
}

/**
 * Binds click handlers on the Calendar Season Radar teaser strip.
 * @param {HTMLElement} container
 * @param {Object} options
 */
export function bindSeasonRadarTeaserEvents(
  container,
  { anchors = [], lang = "en", cityName = "", referenceIsoDate = getTodayIsoDate(), onOpenRadar }
) {
  if (!container) return;
  const refIso = normalizeIsoDate(referenceIsoDate) || getTodayIsoDate();
  const anchorLookup = new Map((anchors || []).map((a) => [a.id, a]));

  container.querySelector("[data-open-radar-view]")?.addEventListener("click", () => {
    if (onOpenRadar) onOpenRadar(null);
  });

  container.querySelectorAll("[data-open-radar-month]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const m = Number(btn.dataset.openRadarMonth);
      if (onOpenRadar) onOpenRadar(Number.isInteger(m) ? m : null);
    });
  });

  container.querySelectorAll("[data-teaser-radar-ics]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const anchor = anchorLookup.get(btn.dataset.teaserRadarIcs);
      if (!anchor) return;
      const reminderEvt = buildAnchorReminderEvent(anchor, {
        referenceDate: refIso,
        lang,
        cityName,
      });
      downloadEventIcs(reminderEvt, lang);
    });
  });
}
