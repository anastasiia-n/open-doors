/**
 * Bilingual i18n dictionary, HTML escaping, and metric formatting helpers
 * (English default with German toggle).
 */

export const SUPPORTED_LANGS = ["en", "de"];

export const STRINGS = {
  en: {
    appTitleGeneric: "Open Doors",
    appTitleCity: "{city} Open Doors",
    appSubtitle: "Tag der offenen Tür & Behind-the-Scenes Discovery",
    mastheadEyebrow: "City Discovery Guide",
    citySelectorLabel: "Select city",
    cityBadgeLabel: "Active city",
    windowLabel: "Window",
    radiusLabel: "Radius",
    fromCenter: "from {center}",
    lastChecked: "Last checked",
    langToggleLabel: "Switch language",

    tabCalendar: "Calendar",
    tabList: "List",
    tabMap: "Map",
    tabRadar: "Season Radar",

    searchPlaceholder: "Search venues, events, breweries…",
    searchRadarPlaceholder: "Search annual open doors, reactors, studios…",
    clearSearch: "Clear search",
    bulkAllOn: "All on",
    bulkAllOff: "All off",
    bulkToggleAria: "Toggle all {group}",
    resetFilters: "Reset filters",
    filtersLabel: "Filters",
    filtersToggleShow: "Filters",
    filtersToggleHide: "Hide filters",
    tapDayHint: "Tap a highlighted day to view its events.",
    filterCategories: "Categories",
    filterSectors: "Sectors",
    filterAttributes: "Quick traits",
    filterDistance: "Max distance",
    distanceValue: "≤ {km} km",
    resultsSummary: "{events} dated · {tours} year-round",
    resultsSummaryLong: "Showing {events} upcoming dated events and {tours} year-round tours",

    cat_open_doors_classic: "Classic Open Doors",
    cat_behind_the_scenes_tour: "Behind the Scenes",
    cat_city_wide_open_event: "City-Wide Events",

    sec_water_energy_infra: "Water & Energy",
    sec_factory_industry: "Factories",
    sec_brewery_food: "Breweries",
    sec_aviation_transit: "Transit & Aviation",
    sec_media_culture: "Media & Culture",
    sec_science_research: "Science & Research",
    sec_emergency_civic: "Emergency & Civic",

    attrFree: "Free entry",
    attrNoReg: "No registration needed",
    attrKidFriendly: "Kid-friendly",
    tag_free_entry: "Free entry",
    tag_registration_required: "Registration required",
    tag_no_registration: "No registration noted",
    tag_kid_friendly: "Kid-friendly",
    tag_city_wide_event: "City-wide",

    booking_online_booking: "Online booking",
    booking_group_request: "Group request",
    booking_scheduled_open_days: "Open Sundays / Days",

    kind_one_off: "One-Off Open Day",
    kind_recurring_instance: "Concrete Tour Date",
    kind_projected_recurring: "Weekly Recurring Tour",
    kind_year_round: "Year-Round Visit",

    prevMonth: "Previous month",
    nextMonth: "Next month",
    showWeeklyTours: "Show weekly recurring tours",
    showWeeklyToursHint: "Overlay recurring weekday tours (Mon–Sun)",
    legendOneOff: "One-Off Open Day",
    legendTourDate: "Concrete Tour Date",
    legendProjected: "Projected Weekly Tour",
    moreOnDay: "+{count} more",
    dayModalTitle: "Events on {date}",
    yearRoundStripTitle: "Year-Round & Book Anytime",
    yearRoundStripSubtitle:
      "Factories, utilities, breweries, transit & studios open via booking or select Sundays",
    noEventsInMonth: "No dated events match your filters in this month.",

    upcomingSectionTitle: "Upcoming Dated Events",
    upcomingSectionSubtitle:
      "Verified open doors days and concrete tour dates within the discovery window",
    yearRoundSectionTitle: "Year-Round Behind-the-Scenes Visits",
    yearRoundSectionSubtitle:
      "Bookable industrial, infrastructure, brewery, and cultural facility tours",
    allDay: "All day / time TBA",
    timeFrom: "from {time}",
    upcomingDatesLabel: "Upcoming concrete dates",
    pricingLabel: "Pricing",
    scheduleLabel: "Schedule",
    emptyEventsTitle: "No dated events match these filters",
    emptyEventsBody:
      "Try turning on more categories or sectors, widening the distance slider, or resetting filters.",
    emptyToursTitle: "No year-round tours match these filters",
    emptyToursBody: "Clear active sector or attribute filters to see all behind-the-scenes venues.",

    mapLegendOneOff: "One-Off Open Day",
    mapLegendTourInstance: "Concrete Tour Date",
    mapLegendYearRound: "Year-Round Venue",
    mapRadiusCaption: "Dashed circle shows active {km} km search radius around {center}",
    mapOfflineTitle: "Interactive map tiles unavailable offline",
    mapOfflineBody:
      "Leaflet / OpenStreetMap could not be loaded (offline or blocked). Browse all geocoded venues below sorted by distance from {center}.",
    mapOpenOsm: "Open in OSM",
    mapNoCoords: "No geocoded items match your current filters.",

    detailsButton: "Details",
    detailsAndCalendar: "Details & Calendar",
    downloadIcs: "Download .ics",
    addGoogleCal: "Google Calendar",
    officialSource: "Official source",
    additionalSources: "Additional sources",
    originalGermanTitle: "Original German title",
    venueLabel: "Venue",
    addressLabel: "Address",
    distanceLabel: "Distance",
    dateTimeLabel: "Date & Time",
    bookingModeLabel: "Booking",
    sectorLabel: "Sector",
    categoriesLabel: "Categories",
    confidenceLabel: "Verification",
    projectedNotice:
      "Projected recurring weekday slot — confirm exact tour times & availability on the official booking page before visiting.",
    closeDrawer: "Close details",
    loadingData: "Loading Open Doors events…",
    loadErrorTitle: "Could not load city events data",
    loadErrorBody:
      "Serve the app via a local HTTP server (e.g. python3 -m http.server) so the browser can fetch ./data/cities.json and ./data/<city>/events.json.",

    footerNote:
      "Verified public open doors & behind-the-scenes visits in the {city} metro region. Always confirm hours on the official venue link before travelling.",
    schemaLabel: "Schema",

    radarTitle: "12-Month Season Radar",
    radarSubtitle:
      "Once-a-year & biennial Locked-Door highlights across all 12 months — set early booking-watch reminders before slots sell out.",
    radarSummaryLong: "Showing {shown} of {total} annual open-door anchors across 12 months",
    radarSummaryShort: "{shown}/{total} annual anchors",
    radarAllMonths: "All 12 months",
    radarFilteringMonth: "Showing {month}",
    radarNowBadge: "Now",
    radarPeakHint: "Peak waves: May–Jun & Sep–Oct",
    radarQuietMonth: "Quiet",
    radarStatusConfirmed: "Confirmed",
    radarStatusExpected: "Expected",
    radarCadenceAnnual: "Annual",
    radarCadenceBiennial: "Biennial",
    radarWatchLabel: "Booking watch",
    radarWatchLead: "~{weeks} wk ahead",
    radarWatchLeadDays: "{days} days ahead",
    radarWatchNow: "Watch now",
    radarTargetLabel: "Next target",
    radarReminderIcs: "Early Reminder (.ics)",
    radarGoogleCal: "Google Calendar",
    radarOfficialPage: "Official Page",
    radarEmptyTitle: "No annual anchors in this month",
    radarEmptyBody:
      "This month is typically quiet for city-wide open days — switch to All 12 months or explore year-round tours in the Calendar tab.",
    radarEmptySearchTitle: "No annual anchors match your search",
    radarEmptySearchBody: "Try clearing the search query or selecting All 12 months.",
    radarTeaserTitle: "Coming Later This Year · 12-Month Season Radar",
    radarTeaserSubtitle:
      "Flagship annual & biennial open doors beyond the live 90-day window — set a booking-watch reminder early.",
    radarTeaserViewAll: "View all 12 months",
    radarTeaserExploreMonth: "See in radar",
    radarHorizonAria: "Filter annual anchors by month",
  },

  de: {
    appTitleGeneric: "Tag der offenen Tür",
    appTitleCity: "Tag der offenen Tür {city}",
    appSubtitle: "Offene Türen & Blicke hinter die Kulissen",
    mastheadEyebrow: "Stadtführer & Entdecker-Kalender",
    citySelectorLabel: "Stadt wählen",
    cityBadgeLabel: "Aktive Stadt",
    windowLabel: "Zeitraum",
    radiusLabel: "Umkreis",
    fromCenter: "ab {center}",
    lastChecked: "Zuletzt geprüft",
    langToggleLabel: "Sprache wechseln",

    tabCalendar: "Kalender",
    tabList: "Liste",
    tabMap: "Karte",
    tabRadar: "Jahres-Radar",

    searchPlaceholder: "Orte, Events, Brauereien suchen…",
    searchRadarPlaceholder: "Jahres-Highlights, Reaktoren, Ateliers suchen…",
    clearSearch: "Suche leeren",
    bulkAllOn: "Alle an",
    bulkAllOff: "Alle aus",
    bulkToggleAria: "Alle {group} umschalten",
    resetFilters: "Filter zurücksetzen",
    filtersLabel: "Filter",
    filtersToggleShow: "Filter",
    filtersToggleHide: "Filter ausblenden",
    tapDayHint: "Tippe auf einen markierten Tag für die Termine.",
    filterCategories: "Kategorien",
    filterSectors: "Bereiche",
    filterAttributes: "Merkmale",
    filterDistance: "Max. Entfernung",
    distanceValue: "≤ {km} km",
    resultsSummary: "{events} Termine · {tours} Ganzjährig",
    resultsSummaryLong: "{events} anstehende Termine und {tours} ganzjährige Führungen",

    cat_open_doors_classic: "Klassischer Tag der offenen Tür",
    cat_behind_the_scenes_tour: "Hinter den Kulissen",
    cat_city_wide_open_event: "Stadtweite Aktionstage",

    sec_water_energy_infra: "Wasser & Energie",
    sec_factory_industry: "Werke & Industrie",
    sec_brewery_food: "Brauereien & Genuss",
    sec_aviation_transit: "Verkehr & Flughafen",
    sec_media_culture: "Medien & Kultur",
    sec_science_research: "Wissenschaft & Forschung",
    sec_emergency_civic: "Blaulicht & Stadt",

    attrFree: "Eintritt frei",
    attrNoReg: "Ohne Anmeldung",
    attrKidFriendly: "Kinderfreundlich",
    tag_free_entry: "Eintritt frei",
    tag_registration_required: "Anmeldung erforderlich",
    tag_no_registration: "Keine Anmeldung vermerkt",
    tag_kid_friendly: "Kinderfreundlich",
    tag_city_wide_event: "Stadtweit",

    booking_online_booking: "Online-Buchung",
    booking_group_request: "Gruppenanfrage",
    booking_scheduled_open_days: "Offene Sonntage / Tage",

    kind_one_off: "Einmaliger Tag der offenen Tür",
    kind_recurring_instance: "Konkreter Führungstermin",
    kind_projected_recurring: "Wöchentliche Führung",
    kind_year_round: "Ganzjährig besuchbar",

    prevMonth: "Vorheriger Monat",
    nextMonth: "Nächster Monat",
    showWeeklyTours: "Wöchentliche Führungen einblenden",
    showWeeklyToursHint: "Regelmäßige Wochentags-Führungen im Kalender anzeigen",
    legendOneOff: "Einmaliger Aktionstag",
    legendTourDate: "Konkreter Führungstermin",
    legendProjected: "Wöchentliche Führung",
    moreOnDay: "+{count} weitere",
    dayModalTitle: "Termine am {date}",
    yearRoundStripTitle: "Ganzjährig & jederzeit buchbar",
    yearRoundStripSubtitle:
      "Werke, Klärwerke, Stadtwerke, Brauereien, Flughäfen & Studios mit regulären Führungen",
    noEventsInMonth: "Keine datierten Termine in diesem Monat für die aktuellen Filter.",

    upcomingSectionTitle: "Anstehende datierte Termine",
    upcomingSectionSubtitle:
      "Verifizierte Tage der offenen Tür und konkrete Führungstermine im Suchzeitraum",
    yearRoundSectionTitle: "Ganzjährige Blicke hinter die Kulissen",
    yearRoundSectionSubtitle: "Buchbare Werks-, Infrastruktur-, Brauerei- und Kulturführungen",
    allDay: "Ganztägig / Zeit offen",
    timeFrom: "ab {time} Uhr",
    upcomingDatesLabel: "Nächste konkrete Termine",
    pricingLabel: "Eintritt / Preis",
    scheduleLabel: "Termine / Turnus",
    emptyEventsTitle: "Keine datierten Termine gefunden",
    emptyEventsBody:
      "Aktiviere weitere Kategorien oder Bereiche, vergrößere den Umkreis oder setze die Filter zurück.",
    emptyToursTitle: "Keine ganzjährigen Führungen gefunden",
    emptyToursBody: "Entferne aktive Bereichs- oder Merkmalsfilter, um alle Orte anzuzeigen.",

    mapLegendOneOff: "Einmaliger Tag der offenen Tür",
    mapLegendTourInstance: "Konkreter Führungstermin",
    mapLegendYearRound: "Ganzjähriger Besuchsort",
    mapRadiusCaption: "Gestrichelter Kreis zeigt den aktiven {km}-km-Umkreis um {center}",
    mapOfflineTitle: "Kartenkacheln offline nicht verfügbar",
    mapOfflineBody:
      "Leaflet / OpenStreetMap konnte nicht geladen werden (offline oder blockiert). Alle geokodierten Orte sind unten nach Entfernung ab {center} sortiert.",
    mapOpenOsm: "In OSM öffnen",
    mapNoCoords: "Keine geokodierten Einträge für die aktuellen Filter.",

    detailsButton: "Details",
    detailsAndCalendar: "Details & Kalender",
    downloadIcs: ".ics herunterladen",
    addGoogleCal: "Google Kalender",
    officialSource: "Offizielle Quelle",
    additionalSources: "Weitere Quellen",
    originalGermanTitle: "Deutscher Originaltitel",
    venueLabel: "Veranstaltungsort",
    addressLabel: "Adresse",
    distanceLabel: "Entfernung",
    dateTimeLabel: "Datum & Uhrzeit",
    bookingModeLabel: "Buchung",
    sectorLabel: "Bereich",
    categoriesLabel: "Kategorien",
    confidenceLabel: "Prüfstatus",
    projectedNotice:
      "Regelmäßiger Wochentags-Turnus — bitte vorab genaue Uhrzeiten und Verfügbarkeit auf der offiziellen Buchungsseite prüfen.",
    closeDrawer: "Details schließen",
    loadingData: "Lade Veranstaltungen…",
    loadErrorTitle: "Veranstaltungsdaten konnten nicht geladen werden",
    loadErrorBody:
      "Bitte über einen lokalen HTTP-Server starten (z. B. python3 -m http.server), damit der Browser ./data/cities.json und ./data/<city>/events.json laden kann.",

    footerNote:
      "Verifizierte Tage der offenen Tür und Führungen hinter die Kulissen im Großraum {city}. Bitte Zeiten vor der Anreise direkt beim Veranstalter prüfen.",
    schemaLabel: "Schema",

    radarTitle: "12-Monats-Jahresradar",
    radarSubtitle:
      "Jährliche & zweijährliche Höhepunkte hinter sonst verschlossenen Türen — rechtzeitig Anmelde-Erinnerungen setzen, bevor Plätze vergriffen sind.",
    radarSummaryLong: "{shown} von {total} jährlichen Aktionstagen im 12-Monats-Überblick",
    radarSummaryShort: "{shown}/{total} Jahres-Termine",
    radarAllMonths: "Alle 12 Monate",
    radarFilteringMonth: "Filter: {month}",
    radarNowBadge: "Jetzt",
    radarPeakHint: "Hochsaison: Mai–Jun & Sep–Okt",
    radarQuietMonth: "Ruhig",
    radarStatusConfirmed: "Bestätigt",
    radarStatusExpected: "Erwartet",
    radarCadenceAnnual: "Jährlich",
    radarCadenceBiennial: "Alle 2 Jahre",
    radarWatchLabel: "Anmelde-Radar",
    radarWatchLead: "~{weeks} Wo. vorher",
    radarWatchLeadDays: "{days} Tage vorher",
    radarWatchNow: "Jetzt prüfen",
    radarTargetLabel: "Nächster Termin",
    radarReminderIcs: "Früh-Reminder (.ics)",
    radarGoogleCal: "Google Kalender",
    radarOfficialPage: "Offizielle Seite",
    radarEmptyTitle: "Keine jährlichen Großevents in diesem Monat",
    radarEmptyBody:
      "In diesem Monat finden traditionell kaum stadtweite Aktionstage statt — zeige alle 12 Monate oder entdecke ganzjährige Führungen im Kalender.",
    radarEmptySearchTitle: "Keine Jahres-Highlights für diese Suche",
    radarEmptySearchBody: "Leere das Suchfeld oder wähle „Alle 12 Monate“.",
    radarTeaserTitle: "Später im Jahr · 12-Monats-Jahresradar",
    radarTeaserSubtitle:
      "Die wichtigsten jährlichen & zweijährlichen Tage der offenen Tür jenseits des 90-Tage-Fensters — jetzt frühzeitig vormerken.",
    radarTeaserViewAll: "Alle 12 Monate ansehen",
    radarTeaserExploreMonth: "Im Radar öffnen",
    radarHorizonAria: "Jährliche Aktionstage nach Monat filtern",
  },
};

export const WEEKDAYS_SHORT = {
  en: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
  de: ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"],
};

export const MONTHS_LONG = {
  en: [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
  ],
  de: [
    "Januar", "Februar", "März", "April", "Mai", "Juni",
    "Juli", "August", "September", "Oktober", "November", "Dezember",
  ],
};

export const MONTHS_SHORT = {
  en: ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
  de: ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"],
};

/**
 * Escapes HTML special characters for safe interpolation inside template strings.
 * @param {*} value
 * @returns {string}
 */
export function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

/**
 * Looks up a localized UI string and interpolates `{placeholder}` tokens.
 * @param {string} lang
 * @param {string} key
 * @param {Record<string, string|number>=} vars
 * @returns {string}
 */
export function t(lang, key, vars = {}) {
  const dict = STRINGS[lang] || STRINGS.en;
  let template = dict[key] ?? STRINGS.en[key] ?? key;
  for (const [k, v] of Object.entries(vars)) {
    template = template.replaceAll(`{${k}}`, String(v));
  }
  return template;
}

/**
 * Selects `${fieldBase}_${lang}` with automatic fallback to the other language.
 * @param {?Object} item
 * @param {string} fieldBase
 * @param {string} lang
 * @returns {string}
 */
export function pickLocalized(item, fieldBase, lang) {
  if (!item) return "";
  const primary = item[`${fieldBase}_${lang}`];
  if (primary && String(primary).trim()) return String(primary).trim();
  const fallbackLang = lang === "en" ? "de" : "en";
  const fallback = item[`${fieldBase}_${fallbackLang}`];
  return fallback ? String(fallback).trim() : "";
}

/**
 * Returns `{ primary, secondary }` where `secondary` is the original German title
 * displayed subtly beneath the English title when the two differ.
 * @param {?Object} item
 * @param {string} lang
 * @returns {{primary: string, secondary: ?string}}
 */
export function getBilingualTitles(item, lang) {
  const de = (item?.title_de || "").trim();
  const en = (item?.title_en || "").trim();
  if (lang === "de") {
    return { primary: de || en, secondary: null };
  }
  const primary = en || de;
  const secondary = de && de.toLowerCase() !== primary.toLowerCase() ? de : null;
  return { primary, secondary };
}

/**
 * Formats a metric distance in kilometers (1 decimal below 10 km, integer >= 10 km).
 * @param {?number} distanceKm
 * @param {string=} lang
 * @returns {string}
 */
export function formatDistanceKm(distanceKm, lang = "en") {
  if (distanceKm === null || distanceKm === undefined || Number.isNaN(Number(distanceKm))) {
    return "";
  }
  const val = Number(distanceKm);
  const rounded = val < 10 ? val.toFixed(1) : Math.round(val).toString();
  const formatted = lang === "de" ? rounded.replace(".", ",") : rounded;
  return `${formatted} km`;
}

/**
 * Formats an ISO `YYYY-MM-DD` date with European weekday and full month name.
 * @param {string} isoDate
 * @param {string=} lang
 * @returns {string}
 */
export function formatIsoDateLong(isoDate, lang = "en") {
  if (!isoDate || typeof isoDate !== "string") return "";
  const parts = isoDate.split("-").map(Number);
  if (parts.length !== 3 || parts.some(Number.isNaN)) return isoDate;
  const [y, m, d] = parts;
  const dt = new Date(Date.UTC(y, m - 1, d));
  // Shift JS Sunday-first getUTCDay() into European Monday-first index (0=Mon..6=Sun).
  const euDay = (dt.getUTCDay() + 6) % 7;
  const weekday = (WEEKDAYS_SHORT[lang] || WEEKDAYS_SHORT.en)[euDay];
  const monthName = (MONTHS_LONG[lang] || MONTHS_LONG.en)[m - 1] || "";
  return lang === "de" ? `${weekday}, ${d}. ${monthName} ${y}` : `${weekday}, ${d} ${monthName} ${y}`;
}

/**
 * Formats an ISO `YYYY-MM-DD` date with abbreviated month name.
 * @param {string} isoDate
 * @param {string=} lang
 * @returns {string}
 */
export function formatIsoDateShort(isoDate, lang = "en") {
  if (!isoDate || typeof isoDate !== "string") return "";
  const parts = isoDate.split("-").map(Number);
  if (parts.length !== 3 || parts.some(Number.isNaN)) return isoDate;
  const [y, m, d] = parts;
  const monthShort = (MONTHS_SHORT[lang] || MONTHS_SHORT.en)[m - 1] || "";
  return lang === "de" ? `${d}. ${monthShort} ${y}` : `${d} ${monthShort} ${y}`;
}

/**
 * Formats an event's start/end time range in 24-hour notation.
 * @param {?string} startTime
 * @param {?string} endTime
 * @param {string=} lang
 * @returns {string}
 */
export function formatTimeRange(startTime, endTime, lang = "en") {
  if (startTime && endTime) {
    return lang === "de" ? `${startTime}–${endTime} Uhr` : `${startTime}–${endTime}`;
  }
  if (startTime) {
    return t(lang, "timeFrom", { time: startTime });
  }
  return t(lang, "allDay");
}

/**
 * Formats an ISO-8601 UTC timestamp for display in the user's selected locale.
 * @param {?string} isoTs
 * @param {string=} lang
 * @returns {string}
 */
export function formatTimestamp(isoTs, lang = "en") {
  if (!isoTs) return "";
  const dt = new Date(isoTs);
  if (Number.isNaN(dt.getTime())) return isoTs;
  try {
    return new Intl.DateTimeFormat(lang === "de" ? "de-DE" : "en-GB", {
      day: "numeric",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    }).format(dt);
  } catch {
    return isoTs.slice(0, 16).replace("T", " ");
  }
}

/**
 * Returns a localized full month + year heading (e.g. "January 2027").
 * @param {number} year
 * @param {number} month 1-based month index (1..12).
 * @param {string=} lang
 * @returns {string}
 */
export function getMonthLabel(year, month, lang = "en") {
  const monthName = (MONTHS_LONG[lang] || MONTHS_LONG.en)[month - 1] || "";
  return `${monthName} ${year}`;
}

/**
 * Returns a localized abbreviated month + year label (e.g. "Jan 2027").
 * @param {number} year
 * @param {number} month 1-based month index (1..12).
 * @param {string=} lang
 * @returns {string}
 */
export function getMonthShortLabel(year, month, lang = "en") {
  const monthName = (MONTHS_SHORT[lang] || MONTHS_SHORT.en)[month - 1] || "";
  return `${monthName} ${year}`;
}

/**
 * Returns the localized display name for a city object (`name_de` or `name_en`).
 * @param {?Object} city
 * @param {string=} lang
 * @returns {string}
 */
export function getLocalizedCityName(city, lang = "en") {
  if (!city) return "";
  const primary = lang === "de" ? city.name_de : city.name_en;
  const fallback = lang === "de" ? city.name_en : city.name_de;
  return String(primary || fallback || city.slug || "").trim();
}

/**
 * Builds the dynamic localized application title for a city
 * (e.g. "Munich Open Doors" / "Tag der offenen Tür München").
 * @param {?Object} city
 * @param {string=} lang
 * @returns {string}
 */
export function formatCityAppTitle(city, lang = "en") {
  const cityName = getLocalizedCityName(city, lang);
  if (!cityName) {
    return t(lang, "appTitleGeneric");
  }
  return t(lang, "appTitleCity", { city: cityName });
}
