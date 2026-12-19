/**
 * RFC 5545 `.ics` calendar file generator and Google Calendar quick-add URL builder.
 * Pure ES module; DOM APIs are only touched when `downloadEventIcs` is called.
 */

import { formatIsoDateShort, pickLocalized } from "./i18n.js";

const TIMEZONE_ID = "Europe/Berlin";
const MAX_ICS_LINE_OCTETS = 75;
const DEFAULT_TIMED_DURATION_HOURS = 2;

const BERLIN_VTIMEZONE = [
  "BEGIN:VTIMEZONE",
  "TZID:Europe/Berlin",
  "X-LIC-LOCATION:Europe/Berlin",
  "BEGIN:DAYLIGHT",
  "TZOFFSETFROM:+0100",
  "TZOFFSETTO:+0200",
  "TZNAME:CEST",
  "DTSTART:19700329T020000",
  "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU",
  "END:DAYLIGHT",
  "BEGIN:STANDARD",
  "TZOFFSETFROM:+0200",
  "TZOFFSETTO:+0100",
  "TZNAME:CET",
  "DTSTART:19701025T030000",
  "RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU",
  "END:STANDARD",
  "END:VTIMEZONE",
];

/**
 * Escapes commas, semicolons, backslashes, and newlines per RFC 5545 §3.3.11.
 * @param {*} value
 * @returns {string}
 */
export function escapeIcsText(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/\\/g, "\\\\")
    .replace(/\r\n/g, "\n")
    .replace(/\r/g, "\n")
    .replace(/\n/g, "\\n")
    .replace(/;/g, "\\;")
    .replace(/,/g, "\\,");
}

/**
 * Folds an iCalendar content line to <= 75 UTF-8 octets per RFC 5545 §3.1.
 * Uses UTF-8 byte counts rather than string length because German umlauts are multi-byte.
 * @param {string} line
 * @returns {string}
 */
export function foldIcsLine(line) {
  const encoder = new TextEncoder();
  if (encoder.encode(line).length <= MAX_ICS_LINE_OCTETS) return line;

  const chunks = [];
  let current = "";
  let currentBytes = 0;

  for (const ch of line) {
    const chBytes = encoder.encode(ch).length;
    if (currentBytes + chBytes > MAX_ICS_LINE_OCTETS && current.length > 0) {
      chunks.push(current);
      current = " " + ch;
      currentBytes = 1 + chBytes;
    } else {
      current += ch;
      currentBytes += chBytes;
    }
  }
  if (current.length > 0) chunks.push(current);
  return chunks.join("\r\n");
}

/**
 * Adds `days` to an ISO `YYYY-MM-DD` date string using UTC calendar arithmetic.
 * @param {string} isoDate
 * @param {number} days
 * @returns {string}
 */
export function addDaysToIsoDate(isoDate, days) {
  const [y, m, d] = String(isoDate).split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + days));
  const yy = String(dt.getUTCFullYear()).padStart(4, "0");
  const mm = String(dt.getUTCMonth() + 1).padStart(2, "0");
  const dd = String(dt.getUTCDate()).padStart(2, "0");
  return `${yy}-${mm}-${dd}`;
}

/**
 * Shifts an `HH:MM` timestamp forward, clamping at `23:59` so same-day events stay on one date.
 * @param {string} hhmm
 * @param {number=} hoursToAdd
 * @returns {string}
 */
export function addHoursToTime(hhmm, hoursToAdd = DEFAULT_TIMED_DURATION_HOURS) {
  const match = /^(\d{1,2}):(\d{2})$/.exec(String(hhmm || "").trim());
  if (!match) return "18:00";
  const totalMinutes = Number(match[1]) * 60 + Number(match[2]) + hoursToAdd * 60;
  const clamped = Math.min(totalMinutes, 23 * 60 + 59);
  const hh = String(Math.floor(clamped / 60)).padStart(2, "0");
  const mm = String(clamped % 60).padStart(2, "0");
  return `${hh}:${mm}`;
}

function toIcsDate(isoDate) {
  return String(isoDate).replace(/-/g, "");
}

function toIcsTime(hhmm) {
  const match = /^(\d{1,2}):(\d{2})$/.exec(String(hhmm || "").trim());
  if (!match) return null;
  return `${match[1].padStart(2, "0")}${match[2].padStart(2, "0")}00`;
}

function resolveTimedEndIcs(event) {
  // Open-ended timed events (e.g. "ab 10:00 Uhr") default to +2h so calendar clients render a block.
  return toIcsTime(event.end_time) || toIcsTime(addHoursToTime(event.start_time));
}

function formatUtcStamp(dateObj) {
  const dt = dateObj instanceof Date && !Number.isNaN(dateObj.getTime()) ? dateObj : new Date();
  const y = String(dt.getUTCFullYear()).padStart(4, "0");
  const m = String(dt.getUTCMonth() + 1).padStart(2, "0");
  const d = String(dt.getUTCDate()).padStart(2, "0");
  const hh = String(dt.getUTCHours()).padStart(2, "0");
  const mm = String(dt.getUTCMinutes()).padStart(2, "0");
  const ss = String(dt.getUTCSeconds()).padStart(2, "0");
  return `${y}${m}${d}T${hh}${mm}${ss}Z`;
}

/**
 * Formats a concise, non-redundant venue + address/city string for calendar LOCATION fields.
 * @param {?Object} event
 * @returns {string}
 */
export function formatEventLocation(event) {
  const parts = [];
  if (event?.venue_name) parts.push(event.venue_name.trim());
  if (event?.address) {
    if (!parts.some((p) => event.address.includes(p))) {
      parts.push(event.address.trim());
    }
  } else if (event?.city) {
    if (!parts.some((p) => p.toLowerCase().includes(event.city.toLowerCase()))) {
      parts.push(event.city.trim());
    }
  }
  return parts.join(", ");
}

function buildDescription(event, lang) {
  const summary = pickLocalized(event, "summary", lang);
  const lines = [];
  if (summary) lines.push(summary);
  if (
    lang === "en" &&
    event?.title_de &&
    event.title_de.trim().toLowerCase() !== (event.title_en || "").trim().toLowerCase()
  ) {
    lines.push(`Original German title: ${event.title_de.trim()}`);
  }
  if (event?.isProjected) {
    lines.push(
      lang === "de"
        ? "Hinweis: Regelmäßiger Wochentags-Turnus — bitte genaue Zeiten auf der offiziellen Buchungsseite prüfen."
        : "Note: Projected recurring weekday tour — confirm exact times & booking availability on the official page."
    );
  }
  if (event?.primary_source_url) {
    lines.push(
      lang === "de"
        ? `Offizielle Quelle: ${event.primary_source_url}`
        : `Official source: ${event.primary_source_url}`
    );
  }
  return lines.join("\n\n");
}

/**
 * Generates an RFC 5545 compliant `.ics` document string for a dated event.
 * @param {Object} event
 * @param {{lang?: string, now?: Date}=} options
 * @returns {string}
 */
export function buildIcsContent(event, { lang = "en", now = new Date() } = {}) {
  if (!event || !event.start_date) {
    throw new Error("Cannot generate .ics without event.start_date");
  }

  const title = pickLocalized(event, "title", lang) || event.venue_name || "Open Doors";
  const description = buildDescription(event, lang);
  const location = formatEventLocation(event);
  const startDate = event.start_date;
  const endDate = event.end_date || startDate;
  const startTimeIcs = toIcsTime(event.start_time);
  const isTimed = Boolean(startTimeIcs);

  const uidSafe = String(event.id || `${startDate}-${title}`)
    .replace(/[^a-zA-Z0-9._-]/g, "-")
    .slice(0, 80);

  const lines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//Open Doors//Discovery Calendar//EN",
    "CALSCALE:GREGORIAN",
    "METHOD:PUBLISH",
  ];

  // Omit VTIMEZONE on all-day VALUE=DATE events because floating dates have no timezone offset.
  if (isTimed) {
    lines.push(...BERLIN_VTIMEZONE);
  }

  lines.push("BEGIN:VEVENT");
  lines.push(`UID:${uidSafe}@open-doors.local`);
  lines.push(`DTSTAMP:${formatUtcStamp(now)}`);

  if (isTimed) {
    const resolvedEndTime = resolveTimedEndIcs(event);
    lines.push(`DTSTART;TZID=${TIMEZONE_ID}:${toIcsDate(startDate)}T${startTimeIcs}`);
    lines.push(`DTEND;TZID=${TIMEZONE_ID}:${toIcsDate(endDate)}T${resolvedEndTime}`);
  } else {
    // RFC 5545 §3.6.1 defines all-day DTEND as non-inclusive, so a 1-day event ends on start + 1.
    const exclusiveEnd = addDaysToIsoDate(endDate, 1);
    lines.push(`DTSTART;VALUE=DATE:${toIcsDate(startDate)}`);
    lines.push(`DTEND;VALUE=DATE:${toIcsDate(exclusiveEnd)}`);
  }

  lines.push(`SUMMARY:${escapeIcsText(title)}`);
  if (description) lines.push(`DESCRIPTION:${escapeIcsText(description)}`);
  if (location) lines.push(`LOCATION:${escapeIcsText(location)}`);
  if (event.primary_source_url) lines.push(`URL:${event.primary_source_url}`);

  if (
    event.lat !== null &&
    event.lat !== undefined &&
    event.lon !== null &&
    event.lon !== undefined &&
    Number.isFinite(Number(event.lat)) &&
    Number.isFinite(Number(event.lon))
  ) {
    lines.push(`GEO:${Number(event.lat).toFixed(6)};${Number(event.lon).toFixed(6)}`);
  }

  if (
    event.alarmDaysBefore !== null &&
    event.alarmDaysBefore !== undefined &&
    Number.isFinite(Number(event.alarmDaysBefore)) &&
    Number(event.alarmDaysBefore) >= 0
  ) {
    const alarmDays = Math.round(Number(event.alarmDaysBefore));
    const trigger = alarmDays === 0 ? "TRIGGER:PT9H" : `TRIGGER:-P${alarmDays}D`;
    lines.push("BEGIN:VALARM");
    lines.push("ACTION:DISPLAY");
    lines.push(trigger);
    lines.push(`DESCRIPTION:${escapeIcsText(title)}`);
    lines.push("END:VALARM");
  }

  lines.push("END:VEVENT");
  lines.push("END:VCALENDAR");

  return lines.map(foldIcsLine).join("\r\n") + "\r\n";
}

/**
 * Generates a Google Calendar quick-add template URL for a dated event.
 * @param {Object} event
 * @param {{lang?: string}=} options
 * @returns {string}
 */
export function buildGoogleCalendarUrl(event, { lang = "en" } = {}) {
  if (!event || !event.start_date) {
    throw new Error("Cannot build Google Calendar URL without event.start_date");
  }

  const title = pickLocalized(event, "title", lang) || event.venue_name || "Open Doors";
  const details = buildDescription(event, lang);
  const location = formatEventLocation(event);
  const startDate = event.start_date;
  const endDate = event.end_date || startDate;
  const startTimeIcs = toIcsTime(event.start_time);

  const params = new URLSearchParams();
  params.set("action", "TEMPLATE");
  params.set("text", title);

  if (startTimeIcs) {
    const resolvedEndTime = resolveTimedEndIcs(event);
    params.set(
      "dates",
      `${toIcsDate(startDate)}T${startTimeIcs}/${toIcsDate(endDate)}T${resolvedEndTime}`
    );
    params.set("ctz", TIMEZONE_ID);
  } else {
    // Google Calendar all-day URLs also require an exclusive end date (+1 day).
    const exclusiveEnd = addDaysToIsoDate(endDate, 1);
    params.set("dates", `${toIcsDate(startDate)}/${toIcsDate(exclusiveEnd)}`);
  }

  if (details) params.set("details", details);
  if (location) params.set("location", location);

  return `https://calendar.google.com/calendar/render?${params.toString()}`;
}

/**
 * Converts an event title into a safe ASCII filename slug.
 * @param {string} str
 * @returns {string}
 */
export function slugifyFilename(str) {
  return (
    String(str || "event")
      .toLowerCase()
      .normalize("NFKD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 60) || "open-doors-event"
  );
}

function normalizeReferenceIso(referenceDate) {
  if (typeof referenceDate === "string" && /^\d{4}-\d{2}-\d{2}$/.test(referenceDate.trim())) {
    return referenceDate.trim();
  }
  const dt =
    referenceDate instanceof Date && !Number.isNaN(referenceDate.getTime())
      ? referenceDate
      : new Date();
  const y = String(dt.getUTCFullYear()).padStart(4, "0");
  const m = String(dt.getUTCMonth() + 1).padStart(2, "0");
  const d = String(dt.getUTCDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function resolveAnchorTargetDate(anchor, refIso) {
  const confirmed =
    typeof anchor?.confirmed_date === "string" && /^\d{4}-\d{2}-\d{2}$/.test(anchor.confirmed_date)
      ? anchor.confirmed_date
      : null;
  const confirmedEnd =
    typeof anchor?.confirmed_end_date === "string" &&
    /^\d{4}-\d{2}-\d{2}$/.test(anchor.confirmed_end_date)
      ? anchor.confirmed_end_date
      : confirmed;

  if (confirmed && confirmedEnd && confirmedEnd >= refIso) {
    return { targetDate: confirmed, isConfirmed: true };
  }

  const refYear = Number(refIso.slice(0, 4));
  const month = Math.max(1, Math.min(12, Math.trunc(Number(anchor?.month) || 1)));
  const day = Math.max(1, Math.min(28, Math.trunc(Number(anchor?.typical_day) || 15)));
  const mm = String(month).padStart(2, "0");
  const dd = String(day).padStart(2, "0");

  let year = refYear;
  if (`${String(year).padStart(4, "0")}-${mm}-${dd}` < refIso) {
    year += 1;
  }
  if (anchor?.cadence === "biennial") {
    const parity = anchor.biennial_parity;
    if (parity === "odd" && year % 2 === 0) year += 1;
    if (parity === "even" && year % 2 !== 0) year += 1;
  }
  return {
    targetDate: `${String(year).padStart(4, "0")}-${mm}-${dd}`,
    isConfirmed: false,
  };
}

/**
 * Builds an all-day Booking Watch reminder event object for an annual Season Radar anchor.
 * The returned object is directly compatible with `buildIcsContent`, `downloadEventIcs`,
 * and `buildGoogleCalendarUrl`, and includes an automatic `VALARM` notification.
 * @param {Object} anchor
 * @param {{referenceDate?: string|Date, lang?: string, cityName?: string}=} options
 * @returns {Object}
 */
export function buildAnchorReminderEvent(
  anchor,
  { referenceDate = new Date(), lang = "en", cityName = "" } = {}
) {
  if (!anchor || typeof anchor !== "object") {
    throw new Error("Cannot build anchor reminder without anchor object");
  }

  const refIso = normalizeReferenceIso(referenceDate);
  const { targetDate, isConfirmed } = resolveAnchorTargetDate(anchor, refIso);
  const leadDays = Math.max(0, Math.round(Number(anchor.reminder_lead_days ?? 21) || 0));
  const rawWatchDate = addDaysToIsoDate(targetDate, -leadDays);
  const reminderDate = rawWatchDate < refIso ? refIso : rawWatchDate;

  const titleEnBase = anchor.title_en || anchor.title_de || "Open Doors Annual Event";
  const titleDeBase = anchor.title_de || anchor.title_en || "Tag der offenen Tür";
  const timingEn = anchor.typical_timing_en || formatIsoDateShort(targetDate, "en");
  const timingDe = anchor.typical_timing_de || formatIsoDateShort(targetDate, "de");
  const targetFmtEn = formatIsoDateShort(targetDate, "en");
  const targetFmtDe = formatIsoDateShort(targetDate, "de");

  const summaryEnLines = [
    isConfirmed
      ? `Confirmed event date: ${targetFmtEn} (${timingEn}).`
      : `Expected event window: ${timingEn} (projected target: ${targetFmtEn}).`,
  ];
  if (anchor.hook_en) summaryEnLines.push(anchor.hook_en);
  if (anchor.registration_note_en) summaryEnLines.push(`Booking watch: ${anchor.registration_note_en}`);

  const summaryDeLines = [
    isConfirmed
      ? `Bestätigter Termin: ${targetFmtDe} (${timingDe}).`
      : `Erwarteter Zeitraum: ${timingDe} (geschätzter Zieltermin: ${targetFmtDe}).`,
  ];
  if (anchor.hook_de) summaryDeLines.push(anchor.hook_de);
  if (anchor.registration_note_de) {
    summaryDeLines.push(`Anmelde-Hinweis: ${anchor.registration_note_de}`);
  }

  return {
    id: `radar_watch_${anchor.id || "anchor"}_${targetDate}`,
    start_date: reminderDate,
    end_date: reminderDate,
    start_time: null,
    end_time: null,
    target_date: targetDate,
    watch_date: rawWatchDate,
    is_confirmed: isConfirmed,
    alarmDaysBefore: reminderDate === refIso ? 0 : 1,
    title_en: `Booking Watch: ${titleEnBase}`,
    title_de: `Anmelde-Reminder: ${titleDeBase}`,
    summary_en: summaryEnLines.join("\n"),
    summary_de: summaryDeLines.join("\n"),
    venue_name: cityName || "",
    city: cityName || "",
    primary_source_url: anchor.official_url || "",
    lang_hint: lang,
  };
}

/**
 * Triggers a client-side `.ics` download in the browser.
 * @param {Object} event
 * @param {string=} lang
 */
export function downloadEventIcs(event, lang = "en") {
  const icsText = buildIcsContent(event, { lang });
  const blob = new Blob([icsText], { type: "text/calendar;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  const title = pickLocalized(event, "title", lang);
  link.href = url;
  link.download = `${event.start_date}-${slugifyFilename(title)}.ics`;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
