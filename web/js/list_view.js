/**
 * List View renderer: month-grouped dated event cards, year-round tour cards, and shared badges.
 */

import { parseIsoDate } from "./calendar.js";
import {
  MONTHS_SHORT,
  WEEKDAYS_SHORT,
  escapeHtml,
  formatDistanceKm,
  formatIsoDateShort,
  formatTimeRange,
  getBilingualTitles,
  getMonthLabel,
  pickLocalized,
  t,
} from "./i18n.js";
import { buildGoogleCalendarUrl } from "./ics.js";

/**
 * Returns the CSS modifier class for a tour booking mode badge.
 * @param {string} mode
 * @returns {string}
 */
export function getBookingBadgeClass(mode) {
  if (mode === "online_booking") return "badge--booking-online";
  if (mode === "scheduled_open_days") return "badge--booking-open";
  return "badge--booking-group";
}

/**
 * Renders HTML tag and sector badges for an event or recurring tour.
 * @param {Object} item
 * @param {string} lang
 * @returns {string}
 */
export function renderTagBadges(item, lang) {
  const badges = [];
  const tags = Array.isArray(item.tags) ? item.tags : [];

  if (tags.includes("free_entry")) {
    badges.push(`<span class="badge badge--free">${escapeHtml(t(lang, "tag_free_entry"))}</span>`);
  }
  if (tags.includes("registration_required")) {
    badges.push(
      `<span class="badge badge--reg">${escapeHtml(t(lang, "tag_registration_required"))}</span>`
    );
  }
  if (tags.includes("kid_friendly")) {
    badges.push(`<span class="badge badge--kid">${escapeHtml(t(lang, "tag_kid_friendly"))}</span>`);
  }
  if (tags.includes("city_wide_event")) {
    badges.push(
      `<span class="badge badge--citywide">${escapeHtml(t(lang, "tag_city_wide_event"))}</span>`
    );
  }
  if (item.sector) {
    badges.push(
      `<span class="badge badge--sector">${escapeHtml(t(lang, `sec_${item.sector}`))}</span>`
    );
  }
  return badges.join("");
}

function groupEventsByMonth(eventsSorted, lang) {
  const monthGroups = new Map();
  for (const evt of eventsSorted) {
    const parsed = parseIsoDate(evt.start_date);
    const key = parsed ? `${parsed.year}-${String(parsed.month).padStart(2, "0")}` : "other";
    if (!monthGroups.has(key)) {
      monthGroups.set(key, {
        label: parsed ? getMonthLabel(parsed.year, parsed.month, lang) : evt.start_date,
        items: [],
      });
    }
    monthGroups.get(key).items.push(evt);
  }
  return Array.from(monthGroups.values());
}

function renderEventCard(evt, lang) {
  const { primary, secondary } = getBilingualTitles(evt, lang);
  const summary = pickLocalized(evt, "summary", lang);
  const parsed = parseIsoDate(evt.start_date);
  const dayNum = parsed ? parsed.day : "";
  const monShort = parsed ? (MONTHS_SHORT[lang] || MONTHS_SHORT.en)[parsed.month - 1] : "";
  const dt = parsed ? new Date(Date.UTC(parsed.year, parsed.month - 1, parsed.day)) : null;
  const wdShort = dt
    ? (WEEKDAYS_SHORT[lang] || WEEKDAYS_SHORT.en)[(dt.getUTCDay() + 6) % 7]
    : "";

  const kindKey =
    evt.source_kind === "recurring_instance" ? "kind_recurring_instance" : "kind_one_off";
  const kindClass =
    evt.source_kind === "recurring_instance" ? "pill-badge--tour-date" : "pill-badge--one-off";
  const distLabel = formatDistanceKm(evt.distance_km, lang);
  const timeLabel = formatTimeRange(evt.start_time, evt.end_time, lang);
  const gcalUrl = buildGoogleCalendarUrl(evt, { lang });
  const catLabels = (evt.categories || [])
    .map((c) => `<span class="badge badge--cat">${escapeHtml(t(lang, `cat_${c}`))}</span>`)
    .join("");

  return `
    <article class="event-card">
      <div class="event-card__date-rail">
        <span class="date-rail__wd">${escapeHtml(wdShort)}</span>
        <span class="date-rail__day">${escapeHtml(dayNum)}</span>
        <span class="date-rail__mon">${escapeHtml(monShort)}</span>
      </div>

      <div class="event-card__body">
        <div class="event-card__top-meta">
          <span class="pill-badge ${kindClass}">${escapeHtml(t(lang, kindKey))}</span>
          <span class="meta-text">${escapeHtml(timeLabel)}</span>
          ${
            distLabel
              ? `<span class="meta-text meta-text--dist">${escapeHtml(distLabel)}</span>`
              : ""
          }
        </div>

        <h4 class="event-card__title">
          <button type="button" class="title-btn" data-open-event="${escapeHtml(evt.id)}">
            ${escapeHtml(primary)}
          </button>
        </h4>
        ${secondary ? `<p class="event-card__de">${escapeHtml(secondary)}</p>` : ""}

        <p class="event-card__venue">
          <strong>${escapeHtml(evt.venue_name || "")}</strong>
          ${evt.address ? ` · ${escapeHtml(evt.address)}` : evt.city ? ` · ${escapeHtml(evt.city)}` : ""}
        </p>

        ${summary ? `<p class="event-card__summary">${escapeHtml(summary)}</p>` : ""}

        <div class="badge-row">
          ${catLabels}
          ${renderTagBadges(evt, lang)}
        </div>

        <div class="event-card__actions">
          <button type="button" class="btn btn--secondary btn--sm" data-download-ics="${escapeHtml(
            evt.id
          )}">
            ↓ ${escapeHtml(t(lang, "downloadIcs"))}
          </button>
          <a
            class="btn btn--ghost btn--sm"
            href="${escapeHtml(gcalUrl)}"
            target="_blank"
            rel="noopener noreferrer"
          >
            + ${escapeHtml(t(lang, "addGoogleCal"))}
          </a>
          ${
            evt.primary_source_url
              ? `<a
                   class="btn btn--link btn--sm"
                   href="${escapeHtml(evt.primary_source_url)}"
                   target="_blank"
                   rel="noopener noreferrer"
                 >${escapeHtml(t(lang, "officialSource"))} ↗</a>`
              : ""
          }
          <button type="button" class="btn btn--ghost btn--sm" data-open-event="${escapeHtml(
            evt.id
          )}">
            ${escapeHtml(t(lang, "detailsButton"))}
          </button>
        </div>
      </div>
    </article>
  `;
}

function renderTourCard(tour, lang) {
  const { primary, secondary } = getBilingualTitles(tour, lang);
  const schedule = pickLocalized(tour, "schedule_summary", lang);
  const summary = pickLocalized(tour, "summary", lang);
  const distLabel = formatDistanceKm(tour.distance_km, lang);
  const upcomingHtml =
    Array.isArray(tour.upcoming_dates) && tour.upcoming_dates.length > 0
      ? `<div class="tour-upcoming">
           <span class="tour-upcoming__label">${escapeHtml(t(lang, "upcomingDatesLabel"))}:</span>
           <div class="tour-upcoming__chips">
             ${tour.upcoming_dates
               .slice(0, 5)
               .map((iso) => `<span class="date-chip">${escapeHtml(formatIsoDateShort(iso, lang))}</span>`)
               .join("")}
           </div>
         </div>`
      : "";

  return `
    <article class="tour-card">
      <div class="tour-card__head">
        <span class="badge ${getBookingBadgeClass(tour.booking_mode)}">
          ${escapeHtml(t(lang, `booking_${tour.booking_mode}`))}
        </span>
        ${distLabel ? `<span class="meta-text meta-text--dist">${escapeHtml(distLabel)}</span>` : ""}
      </div>

      <h4 class="tour-card__title">
        <button type="button" class="title-btn" data-open-tour="${escapeHtml(tour.id)}">
          ${escapeHtml(primary)}
        </button>
      </h4>
      ${secondary ? `<p class="event-card__de">${escapeHtml(secondary)}</p>` : ""}

      <p class="tour-card__venue">
        <strong>${escapeHtml(tour.venue_name || "")}</strong>
        ${tour.address ? ` · ${escapeHtml(tour.address)}` : tour.city ? ` · ${escapeHtml(tour.city)}` : ""}
      </p>

      ${
        schedule
          ? `<div class="tour-detail-line">
               <span class="tour-detail-line__label">${escapeHtml(t(lang, "scheduleLabel"))}:</span>
               <span>${escapeHtml(schedule)}</span>
             </div>`
          : ""
      }
      ${
        tour.price_info
          ? `<div class="tour-detail-line">
               <span class="tour-detail-line__label">${escapeHtml(t(lang, "pricingLabel"))}:</span>
               <span>${escapeHtml(tour.price_info)}</span>
             </div>`
          : ""
      }
      ${upcomingHtml}
      ${summary ? `<p class="tour-card__summary">${escapeHtml(summary)}</p>` : ""}

      <div class="badge-row">${renderTagBadges(tour, lang)}</div>

      <div class="tour-card__actions">
        <button type="button" class="btn btn--ghost btn--sm" data-open-tour="${escapeHtml(
          tour.id
        )}">${escapeHtml(t(lang, "detailsButton"))}</button>
        ${
          tour.primary_source_url
            ? `<a
                 class="btn btn--primary btn--sm"
                 href="${escapeHtml(tour.primary_source_url)}"
                 target="_blank"
                 rel="noopener noreferrer"
               >${escapeHtml(t(lang, "officialSource"))} ↗</a>`
            : ""
        }
      </div>
    </article>
  `;
}

/**
 * Renders the List View (upcoming month-grouped dated events + year-round tours).
 * @param {HTMLElement} container
 * @param {{ events: Array<Object>, recurringTours: Array<Object> }} filtered
 * @param {{ lang: string, onOpenEvent: Function, onOpenTour: Function, onDownloadIcs: Function }} options
 */
export function renderListView(container, filtered, { lang, onOpenEvent, onOpenTour, onDownloadIcs }) {
  const eventsSorted = [...filtered.events].sort((a, b) => {
    const d = (a.start_date || "").localeCompare(b.start_date || "");
    return d !== 0 ? d : (a.start_time || "99:99").localeCompare(b.start_time || "99:99");
  });
  const toursSorted = [...filtered.recurringTours].sort(
    (a, b) => (a.distance_km ?? 999) - (b.distance_km ?? 999)
  );

  const eventLookup = new Map(eventsSorted.map((evt) => [evt.id, evt]));
  const tourLookup = new Map(toursSorted.map((tour) => [tour.id, tour]));

  const eventsSectionHtml =
    eventsSorted.length === 0
      ? `<div class="empty-card">
           <h3>${escapeHtml(t(lang, "emptyEventsTitle"))}</h3>
           <p>${escapeHtml(t(lang, "emptyEventsBody"))}</p>
         </div>`
      : groupEventsByMonth(eventsSorted, lang)
          .map(
            (group) => `
              <div class="month-group">
                <h3 class="month-group__heading">${escapeHtml(group.label)}</h3>
                <div class="event-list">
                  ${group.items.map((evt) => renderEventCard(evt, lang)).join("")}
                </div>
              </div>
            `
          )
          .join("");

  const toursSectionHtml =
    toursSorted.length === 0
      ? `<div class="empty-card">
           <h3>${escapeHtml(t(lang, "emptyToursTitle"))}</h3>
           <p>${escapeHtml(t(lang, "emptyToursBody"))}</p>
         </div>`
      : `<div class="tour-grid">${toursSorted.map((tour) => renderTourCard(tour, lang)).join("")}</div>`;

  container.innerHTML = `
    <div class="list-shell">
      <section class="list-section" aria-labelledby="upcoming-events-heading">
        <div class="section-head">
          <div>
            <h2 id="upcoming-events-heading">${escapeHtml(t(lang, "upcomingSectionTitle"))}</h2>
            <p class="section-sub">${escapeHtml(t(lang, "upcomingSectionSubtitle"))}</p>
          </div>
          <span class="count-pill">${eventsSorted.length}</span>
        </div>
        ${eventsSectionHtml}
      </section>

      <section class="list-section" aria-labelledby="year-round-heading">
        <div class="section-head">
          <div>
            <h2 id="year-round-heading">${escapeHtml(t(lang, "yearRoundSectionTitle"))}</h2>
            <p class="section-sub">${escapeHtml(t(lang, "yearRoundSectionSubtitle"))}</p>
          </div>
          <span class="count-pill">${toursSorted.length}</span>
        </div>
        ${toursSectionHtml}
      </section>
    </div>
  `;

  container.querySelectorAll("[data-open-event]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const evt = eventLookup.get(btn.dataset.openEvent);
      if (evt) onOpenEvent(evt);
    });
  });

  container.querySelectorAll("[data-download-ics]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const evt = eventLookup.get(btn.dataset.downloadIcs);
      if (evt) onDownloadIcs(evt);
    });
  });

  container.querySelectorAll("[data-open-tour]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const tour = tourLookup.get(btn.dataset.openTour);
      if (tour) onOpenTour(tour);
    });
  });
}
