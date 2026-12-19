/**
 * Slide-over Event & Tour Detail Drawer renderer.
 */

import {
  escapeHtml,
  formatDistanceKm,
  formatIsoDateLong,
  formatTimeRange,
  formatTimestamp,
  getBilingualTitles,
  getLocalizedCityName,
  pickLocalized,
  t,
} from "./i18n.js";
import { buildGoogleCalendarUrl } from "./ics.js";
import { getBookingBadgeClass, renderTagBadges } from "./list_view.js";

function getDrawerKindMeta(item, isTour, isProjected) {
  if (isTour) return { kindKey: "kind_year_round", kindClass: "pill-badge--year-round" };
  if (isProjected) {
    return { kindKey: "kind_projected_recurring", kindClass: "pill-badge--projected" };
  }
  if (item.source_kind === "recurring_instance") {
    return { kindKey: "kind_recurring_instance", kindClass: "pill-badge--tour-date" };
  }
  return { kindKey: "kind_one_off", kindClass: "pill-badge--one-off" };
}

function renderDrawerFacts(item, { isDated, isProjected, dateDisplay, schedule, distLabel, city, lang }) {
  const rows = [
    `<div class="fact-row">
       <dt>${escapeHtml(isDated ? t(lang, "dateTimeLabel") : t(lang, "scheduleLabel"))}</dt>
       <dd>${escapeHtml(dateDisplay)}</dd>
     </div>`,
  ];

  if (isProjected && schedule) {
    rows.push(
      `<div class="fact-row">
         <dt>${escapeHtml(t(lang, "scheduleLabel"))}</dt>
         <dd>${escapeHtml(schedule)}</dd>
       </div>`
    );
  }
  if (item.venue_name) {
    rows.push(
      `<div class="fact-row">
         <dt>${escapeHtml(t(lang, "venueLabel"))}</dt>
         <dd>${escapeHtml(item.venue_name)}</dd>
       </div>`
    );
  }
  if (item.address || item.city) {
    rows.push(
      `<div class="fact-row">
         <dt>${escapeHtml(t(lang, "addressLabel"))}</dt>
         <dd>${escapeHtml(item.address || item.city)}</dd>
       </div>`
    );
  }
  if (distLabel) {
    const centerName = city?.center_name || getLocalizedCityName(city, lang);
    const centerText = centerName ? t(lang, "fromCenter", { center: centerName }) : "";
    rows.push(
      `<div class="fact-row">
         <dt>${escapeHtml(t(lang, "distanceLabel"))}</dt>
         <dd>${escapeHtml(distLabel)}${centerText ? ` (${escapeHtml(centerText)})` : ""}</dd>
       </div>`
    );
  }
  if (item.booking_mode) {
    rows.push(
      `<div class="fact-row">
         <dt>${escapeHtml(t(lang, "bookingModeLabel"))}</dt>
         <dd>
           <span class="badge ${getBookingBadgeClass(item.booking_mode)}">
             ${escapeHtml(t(lang, `booking_${item.booking_mode}`))}
           </span>
         </dd>
       </div>`
    );
  }
  if (item.price_info) {
    rows.push(
      `<div class="fact-row">
         <dt>${escapeHtml(t(lang, "pricingLabel"))}</dt>
         <dd>${escapeHtml(item.price_info)}</dd>
       </div>`
    );
  }
  if (item.sector) {
    rows.push(
      `<div class="fact-row">
         <dt>${escapeHtml(t(lang, "sectorLabel"))}</dt>
         <dd>${escapeHtml(t(lang, `sec_${item.sector}`))}</dd>
       </div>`
    );
  }
  if (item.last_checked_at) {
    rows.push(
      `<div class="fact-row">
         <dt>${escapeHtml(t(lang, "lastChecked"))}</dt>
         <dd>${escapeHtml(formatTimestamp(item.last_checked_at, lang))}</dd>
       </div>`
    );
  }
  return `<dl class="drawer-facts">${rows.join("")}</dl>`;
}

function renderDrawerSources(item, lang) {
  const sources =
    Array.isArray(item.source_urls) && item.source_urls.length > 0
      ? item.source_urls
      : item.primary_source_url
      ? [item.primary_source_url]
      : [];
  const extraSources = sources.filter((u) => u && u !== item.primary_source_url);

  return `
    <div class="drawer-sources">
      ${
        item.primary_source_url
          ? `<a
               class="btn btn--primary btn--block"
               href="${escapeHtml(item.primary_source_url)}"
               target="_blank"
               rel="noopener noreferrer"
             >${escapeHtml(t(lang, "officialSource"))} ↗</a>`
          : ""
      }
      ${
        extraSources.length > 0
          ? `<div class="extra-sources">
               <span class="extra-sources__label">${escapeHtml(t(lang, "additionalSources"))}</span>
               <ul>
                 ${extraSources
                   .map(
                     (u) =>
                       `<li><a href="${escapeHtml(
                         u
                       )}" target="_blank" rel="noopener noreferrer">${escapeHtml(u)}</a></li>`
                   )
                   .join("")}
               </ul>
             </div>`
          : ""
      }
    </div>
  `;
}

/**
 * Renders (or clears) the Event/Tour Detail slide-over drawer into `root`.
 * @param {HTMLElement} root
 * @param {{ drawerItem: ?{ item: Object, isTour: boolean }, lang: string, city: ?Object, onClose: Function, onDownloadIcs: Function }} options
 */
export function renderDrawer(root, { drawerItem, lang, city, onClose, onDownloadIcs }) {
  if (!root) return;

  if (!drawerItem) {
    root.innerHTML = "";
    document.body.classList.remove("has-drawer-open");
    return;
  }

  document.body.classList.add("has-drawer-open");
  const { item, isTour } = drawerItem;
  const { primary, secondary } = getBilingualTitles(item, lang);
  const summary = pickLocalized(item, "summary", lang);
  const schedule = pickLocalized(item, "schedule_summary", lang);
  const isDated = Boolean(item.start_date) && !isTour;
  const isProjected = Boolean(item.isProjected);
  const { kindKey, kindClass } = getDrawerKindMeta(item, isTour, isProjected);
  const distLabel = formatDistanceKm(item.distance_km, lang);

  const dateDisplay = isDated
    ? `${formatIsoDateLong(item.start_date, lang)}${
        item.end_date && item.end_date !== item.start_date
          ? ` – ${formatIsoDateLong(item.end_date, lang)}`
          : ""
      } · ${formatTimeRange(item.start_time, item.end_time, lang)}`
    : schedule || t(lang, "kind_year_round");

  const catBadges = (item.categories || [])
    .map((c) => `<span class="badge badge--cat">${escapeHtml(t(lang, `cat_${c}`))}</span>`)
    .join("");
  const gcalUrl = isDated ? buildGoogleCalendarUrl(item, { lang }) : null;

  root.innerHTML = `
    <div class="drawer-backdrop" data-close-drawer>
      <aside
        class="drawer-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="drawer-title"
      >
        <div class="drawer-header">
          <span class="pill-badge ${kindClass}">${escapeHtml(t(lang, kindKey))}</span>
          <button
            type="button"
            class="icon-close-btn"
            data-close-drawer
            aria-label="${escapeHtml(t(lang, "closeDrawer"))}"
          >×</button>
        </div>

        <div class="drawer-content">
          <h2 id="drawer-title" class="drawer-title">${escapeHtml(primary)}</h2>
          ${
            secondary
              ? `<div class="drawer-original-de">
                   <span class="drawer-original-de__label">${escapeHtml(
                     t(lang, "originalGermanTitle")
                   )}:</span>
                   <span>${escapeHtml(secondary)}</span>
                 </div>`
              : ""
          }
          ${
            isProjected
              ? `<div class="drawer-notice">${escapeHtml(t(lang, "projectedNotice"))}</div>`
              : ""
          }
          ${summary ? `<p class="drawer-summary">${escapeHtml(summary)}</p>` : ""}
          ${
            isDated
              ? `<div class="drawer-cal-actions">
                   <button type="button" class="btn btn--primary" data-drawer-ics>
                     ↓ ${escapeHtml(t(lang, "downloadIcs"))}
                   </button>
                   <a
                     class="btn btn--secondary"
                     href="${escapeHtml(gcalUrl)}"
                     target="_blank"
                     rel="noopener noreferrer"
                   >
                     + ${escapeHtml(t(lang, "addGoogleCal"))} ↗
                   </a>
                 </div>`
              : ""
          }

          ${renderDrawerFacts(item, {
            isDated,
            isProjected,
            dateDisplay,
            schedule,
            distLabel,
            city,
            lang,
          })}

          <div class="drawer-badges">
            ${catBadges}
            ${renderTagBadges(item, lang)}
          </div>

          ${renderDrawerSources(item, lang)}
        </div>
      </aside>
    </div>
  `;

  root.querySelectorAll("[data-close-drawer]").forEach((el) => {
    el.addEventListener("click", (e) => {
      if (e.target === el) onClose();
    });
  });

  root.querySelector("[data-drawer-ics]")?.addEventListener("click", () => {
    onDownloadIcs(item);
  });
}
