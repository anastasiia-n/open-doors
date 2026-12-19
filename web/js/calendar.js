/**
 * European Monday-first monthly calendar math, optional weekly recurring tour
 * projection, and Calendar View DOM renderer.
 */

import {
  WEEKDAYS_SHORT,
  escapeHtml,
  formatDistanceKm,
  formatIsoDateLong,
  getBilingualTitles,
  getMonthLabel,
  getMonthShortLabel,
  pickLocalized,
  t,
} from "./i18n.js";

const MAX_PILLS_PER_DAY = 3;

const ENTRY_KIND_ORDER = {
  one_off: 0,
  recurring_instance: 1,
  projected_recurring: 2,
};

/**
 * Parses an ISO `YYYY-MM-DD` string into numeric `{ year, month, day }` parts.
 * @param {?string} isoDate
 * @returns {?{year: number, month: number, day: number}}
 */
export function parseIsoDate(isoDate) {
  if (!isoDate || typeof isoDate !== "string") return null;
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate.trim());
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  if (month < 1 || month > 12 || day < 1 || day > 31) return null;
  return { year, month, day };
}

/**
 * Formats numeric `(year, month, day)` components into an ISO `YYYY-MM-DD` string.
 * @param {number} year
 * @param {number} month
 * @param {number} day
 * @returns {string}
 */
export function formatIsoDate(year, month, day) {
  const y = String(year).padStart(4, "0");
  const m = String(month).padStart(2, "0");
  const d = String(day).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

/**
 * Returns the European weekday index (`0 = Monday .. 6 = Sunday`), matching
 * Python's `date.weekday()` and schema v1.2 `recurrence_weekdays`.
 * @param {number} year
 * @param {number} month
 * @param {number} day
 * @returns {number}
 */
export function getEuropeanWeekday(year, month, day) {
  const dt = new Date(Date.UTC(year, month - 1, day));
  return (dt.getUTCDay() + 6) % 7;
}

/**
 * Shifts a `(year, month)` pair forward or backward by `delta` months.
 * @param {number} year
 * @param {number} month
 * @param {number} delta
 * @returns {{year: number, month: number}}
 */
export function shiftMonth(year, month, delta) {
  const total = year * 12 + (month - 1) + delta;
  const nextYear = Math.floor(total / 12);
  const nextMonth = (((total % 12) + 12) % 12) + 1;
  return { year: nextYear, month: nextMonth };
}

/**
 * Builds a Monday-first European month grid covering complete 7-day weeks.
 * @param {number} year
 * @param {number} month
 * @returns {Array<{isoDate: string, year: number, month: number, day: number, weekday: number, inCurrentMonth: boolean}>}
 */
export function buildMonthGrid(year, month) {
  const firstWeekday = getEuropeanWeekday(year, month, 1);
  const daysInMonth = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const totalCells = Math.ceil((firstWeekday + daysInMonth) / 7) * 7;

  const cells = [];
  for (let i = 0; i < totalCells; i += 1) {
    const dayOffset = i - firstWeekday + 1;
    const dt = new Date(Date.UTC(year, month - 1, dayOffset));
    const cy = dt.getUTCFullYear();
    const cm = dt.getUTCMonth() + 1;
    const cd = dt.getUTCDate();
    cells.push({
      isoDate: formatIsoDate(cy, cm, cd),
      year: cy,
      month: cm,
      day: cd,
      weekday: i % 7,
      inCurrentMonth: cy === year && cm === month,
    });
  }
  return cells;
}

/**
 * Picks the earliest month containing a concrete event, falling back to
 * `window.from_date` or the current system month.
 * @param {Array<Object>=} events
 * @param {?Object=} windowObj
 * @returns {{year: number, month: number}}
 */
export function getInitialMonth(events = [], windowObj = null) {
  const validDates = (events || [])
    .map((e) => e?.start_date)
    .filter((d) => typeof d === "string" && /^\d{4}-\d{2}-\d{2}$/.test(d))
    .sort();

  if (validDates.length > 0) {
    const parsed = parseIsoDate(validDates[0]);
    if (parsed) return { year: parsed.year, month: parsed.month };
  }

  const fromParsed = parseIsoDate(windowObj?.from_date);
  if (fromParsed) {
    return { year: fromParsed.year, month: fromParsed.month };
  }

  const now = new Date();
  return { year: now.getFullYear(), month: now.getMonth() + 1 };
}

/**
 * Builds sorted quick-jump month descriptors spanning the discovery window and all events.
 * @param {Array<Object>=} events
 * @param {?Object=} windowObj
 * @returns {Array<{key: string, year: number, month: number, concreteCount: number}>}
 */
export function getAvailableMonths(events = [], windowObj = null) {
  const monthCounts = new Map();

  for (const evt of events || []) {
    const parsed = parseIsoDate(evt?.start_date);
    if (!parsed) continue;
    const key = `${String(parsed.year).padStart(4, "0")}-${String(parsed.month).padStart(2, "0")}`;
    monthCounts.set(key, (monthCounts.get(key) || 0) + 1);
  }

  const fromParsed = parseIsoDate(windowObj?.from_date);
  const toParsed = parseIsoDate(windowObj?.to_date);
  const keys = new Set(monthCounts.keys());

  if (fromParsed && toParsed) {
    let cur = { year: fromParsed.year, month: fromParsed.month };
    let guard = 0;
    while (
      (cur.year < toParsed.year || (cur.year === toParsed.year && cur.month <= toParsed.month)) &&
      guard < 24
    ) {
      keys.add(`${String(cur.year).padStart(4, "0")}-${String(cur.month).padStart(2, "0")}`);
      cur = shiftMonth(cur.year, cur.month, 1);
      guard += 1;
    }
  }

  if (keys.size === 0) {
    const initial = getInitialMonth(events, windowObj);
    keys.add(`${String(initial.year).padStart(4, "0")}-${String(initial.month).padStart(2, "0")}`);
  }

  return Array.from(keys)
    .sort()
    .map((key) => {
      const [y, m] = key.split("-").map(Number);
      return {
        key,
        year: y,
        month: m,
        concreteCount: monthCounts.get(key) || 0,
      };
    });
}

function enumerateIsoDatesInclusive(startIso, endIso, maxSpanDays = 31) {
  const start = parseIsoDate(startIso);
  if (!start) return [];
  const end = parseIsoDate(endIso) || start;
  const dates = [];
  const cur = new Date(Date.UTC(start.year, start.month - 1, start.day));
  const endMs = Date.UTC(end.year, end.month - 1, end.day);
  let count = 0;
  while (cur.getTime() <= endMs && count < maxSpanDays) {
    dates.push(formatIsoDate(cur.getUTCFullYear(), cur.getUTCMonth() + 1, cur.getUTCDate()));
    cur.setUTCDate(cur.getUTCDate() + 1);
    count += 1;
  }
  return dates;
}

/**
 * Populates a month grid with concrete dated events and (optionally) projected
 * weekly recurring tours from `recurring_tours.recurrence_weekdays`.
 *
 * Skips any projected tour on dates where a concrete `recurring_instance` already
 * exists for the same `parent_tour_id` so the same tour is never shown twice on one day.
 * @param {Object} params
 * @returns {{cells: Array<Object>, byDate: Record<string, Array<Object>>}}
 */
export function buildMonthCalendarEntries({
  year,
  month,
  events = [],
  recurringTours = [],
  showWeeklyRecurring = false,
  windowObj = null,
}) {
  const cells = buildMonthGrid(year, month);
  const gridDateSet = new Set(cells.map((c) => c.isoDate));
  const byDate = {};
  for (const cell of cells) {
    byDate[cell.isoDate] = [];
  }

  const concreteParentByDate = new Map();

  for (const evt of events || []) {
    if (!evt?.start_date) continue;
    const entryKind =
      evt.source_kind === "recurring_instance" ? "recurring_instance" : "one_off";
    const spanDates = enumerateIsoDatesInclusive(evt.start_date, evt.end_date || evt.start_date);

    for (const iso of spanDates) {
      if (!gridDateSet.has(iso)) continue;
      byDate[iso].push({
        ...evt,
        entryKind,
        isProjected: false,
        calendarDate: iso,
      });

      if (entryKind === "recurring_instance" && evt.parent_tour_id) {
        if (!concreteParentByDate.has(iso)) {
          concreteParentByDate.set(iso, new Set());
        }
        concreteParentByDate.get(iso).add(evt.parent_tour_id);
      }
    }
  }

  // Weekly recurring projection is OFF by default so rare one-off open days aren't drowned out.
  if (showWeeklyRecurring && Array.isArray(recurringTours) && recurringTours.length > 0) {
    const winFrom = windowObj?.from_date || null;
    const winTo = windowObj?.to_date || null;

    for (const cell of cells) {
      if (!cell.inCurrentMonth) continue;
      if (winFrom && cell.isoDate < winFrom) continue;
      if (winTo && cell.isoDate > winTo) continue;

      const existingParents = concreteParentByDate.get(cell.isoDate);

      for (const tour of recurringTours) {
        const weekdays = Array.isArray(tour?.recurrence_weekdays)
          ? tour.recurrence_weekdays
          : [];
        if (weekdays.length === 0 || !weekdays.includes(cell.weekday)) continue;
        if (existingParents && existingParents.has(tour.id)) continue;

        byDate[cell.isoDate].push({
          ...tour,
          id: `proj_${tour.id}_${cell.isoDate}`,
          originalTourId: tour.id,
          parent_tour_id: tour.id,
          entryKind: "projected_recurring",
          source_kind: "projected_recurring",
          isProjected: true,
          start_date: cell.isoDate,
          end_date: cell.isoDate,
          start_time: null,
          end_time: null,
          calendarDate: cell.isoDate,
        });
      }
    }
  }

  for (const iso of Object.keys(byDate)) {
    byDate[iso].sort((a, b) => {
      const kindDiff =
        (ENTRY_KIND_ORDER[a.entryKind] ?? 9) - (ENTRY_KIND_ORDER[b.entryKind] ?? 9);
      if (kindDiff !== 0) return kindDiff;
      const ta = a.start_time || "99:99";
      const tb = b.start_time || "99:99";
      if (ta !== tb) return ta.localeCompare(tb);
      return (a.title_en || a.title_de || "").localeCompare(b.title_en || b.title_de || "");
    });
  }

  return { cells, byDate };
}

function getBookingBadgeClass(mode) {
  if (mode === "online_booking") return "badge--booking-online";
  if (mode === "scheduled_open_days") return "badge--booking-open";
  return "badge--booking-group";
}

function getEntryKindClass(entryKind, prefix) {
  if (entryKind === "recurring_instance") return `${prefix}--tour-date`;
  if (entryKind === "projected_recurring") return `${prefix}--projected`;
  return `${prefix}--one-off`;
}

function renderMonthChips(availableMonths, currentMonthKey, lang) {
  return availableMonths
    .map((m) => {
      const active = m.key === currentMonthKey;
      const countBadge =
        m.concreteCount > 0 ? `<span class="month-chip__count">${m.concreteCount}</span>` : "";
      return `
        <button
          type="button"
          class="month-chip ${active ? "is-active" : ""}"
          data-jump-year="${m.year}"
          data-jump-month="${m.month}"
          aria-pressed="${active ? "true" : "false"}"
        >
          <span>${escapeHtml(getMonthShortLabel(m.year, m.month, lang))}</span>
          ${countBadge}
        </button>
      `;
    })
    .join("");
}

function renderCalendarCell(cell, entries, selectedDayIso, lang, entryLookup) {
  const visible = entries.slice(0, MAX_PILLS_PER_DAY);
  const overflowCount = entries.length - visible.length;
  const isSelected = selectedDayIso === cell.isoDate;

  const pillsHtml = visible
    .map((entry) => {
      const lookupKey = `${cell.isoDate}::${entry.id}`;
      entryLookup.set(lookupKey, entry);
      const { primary } = getBilingualTitles(entry, lang);
      const timePrefix = entry.start_time
        ? `<span class="cal-pill__time">${escapeHtml(entry.start_time)}</span> `
        : "";
      const kindClass = getEntryKindClass(entry.entryKind, "cal-pill");

      return `
        <button
          type="button"
          class="cal-pill ${kindClass}"
          data-entry-key="${escapeHtml(lookupKey)}"
          title="${escapeHtml(primary)}"
        >
          ${timePrefix}<span class="cal-pill__title">${escapeHtml(primary)}</span>
        </button>
      `;
    })
    .join("");

  const overflowHtml =
    overflowCount > 0
      ? `<button type="button" class="cal-more-btn" data-day-iso="${cell.isoDate}">
           ${escapeHtml(t(lang, "moreOnDay", { count: overflowCount }))}
         </button>`
      : "";

  const mobileDotsHtml =
    entries.length > 0
      ? `<div class="cal-mobile-dots" aria-hidden="true">
           ${entries
             .slice(0, 4)
             .map(
               (entry) =>
                 `<span class="cal-mobile-dot ${getEntryKindClass(
                   entry.entryKind,
                   "cal-mobile-dot"
                 )}"></span>`
             )
             .join("")}
           ${entries.length > 4 ? `<span class="cal-mobile-dot-more">+</span>` : ""}
         </div>`
      : "";

  const cellClasses = [
    "cal-cell",
    cell.inCurrentMonth ? "is-in-month" : "is-outside-month",
    cell.weekday >= 5 ? "is-weekend" : "",
    entries.length > 0 ? "has-events" : "",
    isSelected ? "is-selected" : "",
  ]
    .filter(Boolean)
    .join(" ");

  return `
    <div
      class="${cellClasses}"
      data-cell-date="${cell.isoDate}"
      ${entries.length > 0 ? `data-day-cell-iso="${cell.isoDate}"` : ""}
    >
      <div class="cal-cell__head">
        <button
          type="button"
          class="cal-day-num"
          data-day-iso="${cell.isoDate}"
          aria-label="${escapeHtml(formatIsoDateLong(cell.isoDate, lang))}"
        >${cell.day}</button>
        ${
          entries.length > 0
            ? `<span class="cal-day-dots" aria-hidden="true">${entries.length}</span>`
            : ""
        }
      </div>
      ${mobileDotsHtml}
      <div class="cal-cell__body">
        ${pillsHtml}
        ${overflowHtml}
      </div>
    </div>
  `;
}

function renderDayAgenda(selectedDayIso, dayEntries, lang, entryLookup) {
  if (!selectedDayIso || !dayEntries || dayEntries.length === 0) return "";

  const itemsHtml = dayEntries
    .map((entry) => {
      const lookupKey = `${selectedDayIso}::${entry.id}`;
      entryLookup.set(lookupKey, entry);
      const { primary, secondary } = getBilingualTitles(entry, lang);
      const kindClass = getEntryKindClass(entry.entryKind, "pill-badge");
      const kindLabel = t(lang, `kind_${entry.entryKind}`);

      return `
        <button type="button" class="day-agenda__item" data-entry-key="${escapeHtml(lookupKey)}">
          <div class="day-agenda__meta">
            <span class="pill-badge ${kindClass}">${escapeHtml(kindLabel)}</span>
            ${
              entry.start_time
                ? `<span class="day-agenda__time">${escapeHtml(entry.start_time)}${
                    entry.end_time ? `–${escapeHtml(entry.end_time)}` : ""
                  }</span>`
                : ""
            }
            ${
              entry.distance_km !== null && entry.distance_km !== undefined
                ? `<span class="day-agenda__dist">${escapeHtml(
                    formatDistanceKm(entry.distance_km, lang)
                  )}</span>`
                : ""
            }
          </div>
          <div class="day-agenda__title">${escapeHtml(primary)}</div>
          ${secondary ? `<div class="day-agenda__sub">${escapeHtml(secondary)}</div>` : ""}
          <div class="day-agenda__venue">${escapeHtml(entry.venue_name || entry.city || "")}</div>
        </button>
      `;
    })
    .join("");

  const heading = t(lang, "dayModalTitle", { date: formatIsoDateLong(selectedDayIso, lang) });
  return `
    <section class="day-agenda" aria-label="${escapeHtml(heading)}">
      <div class="day-agenda__header">
        <h3>${escapeHtml(heading)}</h3>
        <button type="button" class="icon-close-btn" data-close-day-agenda aria-label="${escapeHtml(
          t(lang, "closeDrawer")
        )}">×</button>
      </div>
      <div class="day-agenda__list">${itemsHtml}</div>
    </section>
  `;
}

function renderYearRoundStrip(recurringTours, lang, tourLookup) {
  const stripCardsHtml = (recurringTours || [])
    .map((tour) => {
      tourLookup.set(tour.id, tour);
      const { primary, secondary } = getBilingualTitles(tour, lang);
      const schedule = pickLocalized(tour, "schedule_summary", lang);
      const bookingLabel = t(lang, `booking_${tour.booking_mode}`);
      const sectorLabel = tour.sector ? t(lang, `sec_${tour.sector}`) : "";
      const distLabel = formatDistanceKm(tour.distance_km, lang);

      return `
        <article class="strip-card">
          <div class="strip-card__badges">
            <span class="badge ${getBookingBadgeClass(tour.booking_mode)}">${escapeHtml(
              bookingLabel
            )}</span>
            ${sectorLabel ? `<span class="badge badge--sector">${escapeHtml(sectorLabel)}</span>` : ""}
            ${distLabel ? `<span class="strip-card__dist">${escapeHtml(distLabel)}</span>` : ""}
          </div>
          <h4 class="strip-card__title">${escapeHtml(primary)}</h4>
          ${secondary ? `<p class="strip-card__de">${escapeHtml(secondary)}</p>` : ""}
          ${schedule ? `<p class="strip-card__sched">${escapeHtml(schedule)}</p>` : ""}
          <div class="strip-card__actions">
            <button type="button" class="btn btn--ghost btn--sm" data-tour-id="${escapeHtml(
              tour.id
            )}">${escapeHtml(t(lang, "detailsButton"))}</button>
            ${
              tour.primary_source_url
                ? `<a class="btn btn--link btn--sm" href="${escapeHtml(
                    tour.primary_source_url
                  )}" target="_blank" rel="noopener noreferrer">${escapeHtml(
                    t(lang, "officialSource")
                  )} ↗</a>`
                : ""
            }
          </div>
        </article>
      `;
    })
    .join("");

  return `
    <section class="year-round-strip" aria-labelledby="year-round-strip-heading">
      <div class="section-head">
        <div>
          <h3 id="year-round-strip-heading">${escapeHtml(t(lang, "yearRoundStripTitle"))}</h3>
          <p class="section-sub">${escapeHtml(t(lang, "yearRoundStripSubtitle"))}</p>
        </div>
        <span class="count-pill">${(recurringTours || []).length}</span>
      </div>
      ${
        stripCardsHtml
          ? `<div class="strip-grid">${stripCardsHtml}</div>`
          : `<div class="empty-card">
               <h4>${escapeHtml(t(lang, "emptyToursTitle"))}</h4>
               <p>${escapeHtml(t(lang, "emptyToursBody"))}</p>
             </div>`
      }
    </section>
  `;
}

function bindCalendarEvents(
  container,
  { year, month, byDate, entryLookup, tourLookup, onChangeMonth, onToggleWeekly, onSelectEntry, onSelectDay, onSelectTour }
) {
  container.querySelector("[data-cal-prev]")?.addEventListener("click", () => {
    const prev = shiftMonth(year, month, -1);
    onChangeMonth(prev.year, prev.month);
  });

  container.querySelector("[data-cal-next]")?.addEventListener("click", () => {
    const next = shiftMonth(year, month, 1);
    onChangeMonth(next.year, next.month);
  });

  container.querySelectorAll("[data-jump-year]").forEach((btn) => {
    btn.addEventListener("click", () => {
      onChangeMonth(Number(btn.dataset.jumpYear), Number(btn.dataset.jumpMonth));
    });
  });

  container.querySelector("[data-toggle-weekly]")?.addEventListener("change", (e) => {
    onToggleWeekly(Boolean(e.target.checked));
  });

  container.querySelectorAll("[data-entry-key]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const entry = entryLookup.get(btn.dataset.entryKey);
      if (entry) onSelectEntry(entry);
    });
  });

  const openDayEntries = (iso) => {
    const dayEntries = byDate[iso] || [];
    if (dayEntries.length === 1) {
      onSelectEntry(dayEntries[0]);
    } else if (dayEntries.length > 1) {
      onSelectDay(iso);
    }
  };

  container.querySelectorAll("[data-day-iso]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      openDayEntries(btn.dataset.dayIso);
    });
  });

  container.querySelectorAll("[data-day-cell-iso]").forEach((cellEl) => {
    cellEl.addEventListener("click", (e) => {
      if (e.target.closest("button")) return;
      openDayEntries(cellEl.dataset.dayCellIso);
    });
  });

  container.querySelector("[data-close-day-agenda]")?.addEventListener("click", () => {
    onSelectDay(null);
  });

  container.querySelectorAll("[data-tour-id]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const tour = tourLookup.get(btn.dataset.tourId);
      if (tour) onSelectTour(tour);
    });
  });
}

/**
 * Renders the full Calendar View and compact Year-Round strip into `container`.
 * @param {HTMLElement} container
 * @param {Object} options
 */
export function renderCalendarView(
  container,
  {
    year,
    month,
    events,
    recurringTours,
    allFilteredEvents,
    windowObj,
    showWeeklyRecurring,
    lang,
    selectedDayIso,
    onChangeMonth,
    onToggleWeekly,
    onSelectEntry,
    onSelectDay,
    onSelectTour,
  }
) {
  const { cells, byDate } = buildMonthCalendarEntries({
    year,
    month,
    events,
    recurringTours,
    showWeeklyRecurring,
    windowObj,
  });

  const availableMonths = getAvailableMonths(allFilteredEvents || events, windowObj);
  const currentMonthKey = `${String(year).padStart(4, "0")}-${String(month).padStart(2, "0")}`;
  const weekdays = WEEKDAYS_SHORT[lang] || WEEKDAYS_SHORT.en;
  const entryLookup = new Map();
  const tourLookup = new Map();

  const totalMonthConcrete = cells
    .filter((c) => c.inCurrentMonth)
    .reduce(
      (sum, c) => sum + (byDate[c.isoDate] || []).filter((e) => !e.isProjected).length,
      0
    );

  const hasProjectableTours = (recurringTours || []).some(
    (tour) => Array.isArray(tour.recurrence_weekdays) && tour.recurrence_weekdays.length > 0
  );

  const weekdayHeadersHtml = weekdays
    .map(
      (wd, idx) =>
        `<div class="cal-weekday ${idx >= 5 ? "is-weekend" : ""}">${escapeHtml(wd)}</div>`
    )
    .join("");

  const cellsHtml = cells
    .map((cell) =>
      renderCalendarCell(cell, byDate[cell.isoDate] || [], selectedDayIso, lang, entryLookup)
    )
    .join("");

  container.innerHTML = `
    <div class="cal-shell">
      <div class="cal-toolbar">
        <div class="cal-nav">
          <button type="button" class="btn btn--icon" data-cal-prev aria-label="${escapeHtml(
            t(lang, "prevMonth")
          )}">‹</button>
          <h2 class="cal-month-title">${escapeHtml(getMonthLabel(year, month, lang))}</h2>
          <button type="button" class="btn btn--icon" data-cal-next aria-label="${escapeHtml(
            t(lang, "nextMonth")
          )}">›</button>
        </div>

        <div class="cal-month-chips" role="group" aria-label="Jump to month">
          ${renderMonthChips(availableMonths, currentMonthKey, lang)}
        </div>

        <label class="switch-control ${hasProjectableTours ? "" : "is-muted"}" title="${escapeHtml(
          t(lang, "showWeeklyToursHint")
        )}">
          <input type="checkbox" data-toggle-weekly ${showWeeklyRecurring ? "checked" : ""} />
          <span class="switch-track" aria-hidden="true"></span>
          <span class="switch-label">${escapeHtml(t(lang, "showWeeklyTours"))}</span>
        </label>
      </div>

      <div class="cal-legend">
        <span class="legend-item">
          <span class="legend-dot legend-dot--one-off"></span>
          ${escapeHtml(t(lang, "legendOneOff"))}
        </span>
        <span class="legend-item">
          <span class="legend-dot legend-dot--tour-date"></span>
          ${escapeHtml(t(lang, "legendTourDate"))}
        </span>
        <span class="legend-item ${showWeeklyRecurring ? "" : "is-dimmed"}">
          <span class="legend-dot legend-dot--projected"></span>
          ${escapeHtml(t(lang, "legendProjected"))}
        </span>
      </div>

      ${
        totalMonthConcrete === 0 && !showWeeklyRecurring
          ? `<div class="cal-empty-banner">${escapeHtml(t(lang, "noEventsInMonth"))}</div>`
          : ""
      }

      <div class="cal-grid-wrap">
        <div class="cal-weekdays" role="row">${weekdayHeadersHtml}</div>
        <div class="cal-grid" role="grid">${cellsHtml}</div>
      </div>

      ${
        (totalMonthConcrete > 0 || showWeeklyRecurring) && !selectedDayIso
          ? `<p class="cal-mobile-hint">${escapeHtml(t(lang, "tapDayHint"))}</p>`
          : ""
      }

      ${renderDayAgenda(selectedDayIso, byDate[selectedDayIso], lang, entryLookup)}
      ${renderYearRoundStrip(recurringTours, lang, tourLookup)}
    </div>
  `;

  bindCalendarEvents(container, {
    year,
    month,
    byDate,
    entryLookup,
    tourLookup,
    onChangeMonth,
    onToggleWeekly,
    onSelectEntry,
    onSelectDay,
    onSelectTour,
  });
}
