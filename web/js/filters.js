/**
 * Schema normalization (v1.1 & v1.2) and shared multi-view filtering logic.
 * Pure ES module with zero DOM dependencies so it runs directly in Node tests.
 */

export const CATEGORY_IDS = [
  "open_doors_classic",
  "behind_the_scenes_tour",
  "city_wide_open_event",
];

export const DEFAULT_CATEGORY_IDS = [...CATEGORY_IDS];

export const SECTOR_IDS = [
  "water_energy_infra",
  "factory_industry",
  "brewery_food",
  "aviation_transit",
  "media_culture",
  "science_research",
  "emergency_civic",
];

export const DEFAULT_SECTOR_IDS = [...SECTOR_IDS];

const NON_EDUCATION_SECTORS = new Set(SECTOR_IDS);
const VALID_CATEGORIES = new Set(CATEGORY_IDS);
const VALID_SECTORS = new Set(SECTOR_IDS);
const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const SCHOOL_KITA_TEXT_RE =
  /\b(kita|kindergarten|integrationskindergarten|grundschule|realschule|gymnasium|fachoberschule|montessori|schulkalender|lyc[eé]e|berufsschule|kinderkrippe|kindertageseinrichtung|hort)\b/i;

function toNumberOrNull(value) {
  if (value === null || value === undefined) return null;
  const num = Number(value);
  return Number.isFinite(num) ? num : null;
}

function normalizeSourceUrls(raw) {
  if (Array.isArray(raw.source_urls)) return raw.source_urls;
  return raw.primary_source_url ? [raw.primary_source_url] : [];
}

function toSet(values) {
  if (!values) return new Set();
  if (values instanceof Set) return values;
  if (Array.isArray(values)) return new Set(values);
  return new Set();
}

/**
 * Creates a fresh filter state object using metric kilometers for distance bounds.
 * All active Locked-Door categories and sectors start ON by default.
 * @param {number=} maxDistanceKm
 * @returns {Object}
 */
export function createDefaultFilters(maxDistanceKm = 30) {
  return {
    query: "",
    categories: [...DEFAULT_CATEGORY_IDS],
    sectors: [...DEFAULT_SECTOR_IDS],
    freeOnly: false,
    noRegistrationOnly: false,
    kidFriendlyOnly: false,
    maxDistanceKm: Number.isFinite(Number(maxDistanceKm)) ? Number(maxDistanceKm) : 30,
  };
}

/**
 * Serializes persistent filter selections for `localStorage` (omitting transient search text).
 * @param {?Object} filters
 * @returns {string}
 */
export function serializeFiltersForStorage(filters) {
  const f = filters || {};
  return JSON.stringify({
    categories: Array.isArray(f.categories)
      ? f.categories.filter((c) => VALID_CATEGORIES.has(c))
      : [...DEFAULT_CATEGORY_IDS],
    sectors: Array.isArray(f.sectors)
      ? f.sectors.filter((s) => VALID_SECTORS.has(s))
      : [...DEFAULT_SECTOR_IDS],
    freeOnly: Boolean(f.freeOnly),
    noRegistrationOnly: Boolean(f.noRegistrationOnly),
    kidFriendlyOnly: Boolean(f.kidFriendlyOnly),
    maxDistanceKm: Number.isFinite(Number(f.maxDistanceKm)) ? Number(f.maxDistanceKm) : 30,
  });
}

/**
 * Restores saved filter selections from a JSON string with defensive validation
 * and fallback to `createDefaultFilters(defaultDistanceKm)`.
 * @param {?string} rawJson
 * @param {number=} defaultDistanceKm
 * @returns {Object}
 */
export function deserializeFiltersFromStorage(rawJson, defaultDistanceKm = 30) {
  const defaults = createDefaultFilters(defaultDistanceKm);
  if (!rawJson || typeof rawJson !== "string") return defaults;

  let parsed = null;
  try {
    parsed = JSON.parse(rawJson);
  } catch {
    return defaults;
  }
  if (!parsed || typeof parsed !== "object") return defaults;

  const categories = Array.isArray(parsed.categories)
    ? Array.from(new Set(parsed.categories.filter((c) => VALID_CATEGORIES.has(c))))
    : defaults.categories;

  const sectors = Array.isArray(parsed.sectors)
    ? Array.from(new Set(parsed.sectors.filter((s) => VALID_SECTORS.has(s))))
    : defaults.sectors;

  const rawDist = Number(parsed.maxDistanceKm);
  const maxDistanceKm = Number.isFinite(rawDist)
    ? Math.max(0, Math.min(35, rawDist))
    : defaults.maxDistanceKm;

  return {
    query: "",
    categories,
    sectors,
    freeOnly: typeof parsed.freeOnly === "boolean" ? parsed.freeOnly : defaults.freeOnly,
    noRegistrationOnly:
      typeof parsed.noRegistrationOnly === "boolean"
        ? parsed.noRegistrationOnly
        : defaults.noRegistrationOnly,
    kidFriendlyOnly:
      typeof parsed.kidFriendlyOnly === "boolean"
        ? parsed.kidFriendlyOnly
        : defaults.kidFriendlyOnly,
    maxDistanceKm,
  };
}

/**
 * Normalizes a dated event item across schema v1.1 and v1.2.
 * @param {?Object} raw
 * @returns {?Object}
 */
export function normalizeEvent(raw) {
  if (!raw || typeof raw !== "object") return null;
  const sourceKind =
    raw.source_kind === "recurring_instance" ? "recurring_instance" : "one_off";
  return {
    ...raw,
    id: String(raw.id || ""),
    title_de: raw.title_de || "",
    title_en: raw.title_en || "",
    summary_de: raw.summary_de || "",
    summary_en: raw.summary_en || "",
    start_date: raw.start_date || "",
    end_date: raw.end_date || raw.start_date || "",
    start_time: raw.start_time || null,
    end_time: raw.end_time || null,
    venue_name: raw.venue_name || "",
    address: raw.address || null,
    city: raw.city || "",
    lat: toNumberOrNull(raw.lat),
    lon: toNumberOrNull(raw.lon),
    distance_km: toNumberOrNull(raw.distance_km),
    categories: Array.isArray(raw.categories) ? raw.categories : [],
    tags: Array.isArray(raw.tags) ? raw.tags : [],
    primary_source_url: raw.primary_source_url || "",
    source_urls: normalizeSourceUrls(raw),
    confidence_score: toNumberOrNull(raw.confidence_score),
    last_checked_at: raw.last_checked_at || null,
    schedule_type: raw.schedule_type || "dated",
    source_kind: sourceKind,
    parent_tour_id: raw.parent_tour_id ?? null,
    sector: raw.sector ?? null,
  };
}

/**
 * Normalizes a recurring tour item across schema v1.1 and v1.2.
 * @param {?Object} raw
 * @returns {?Object}
 */
export function normalizeTour(raw) {
  if (!raw || typeof raw !== "object") return null;
  const weekdays = Array.isArray(raw.recurrence_weekdays)
    ? raw.recurrence_weekdays
        .map((d) => Number(d))
        .filter((d) => Number.isInteger(d) && d >= 0 && d <= 6)
    : [];
  const upcomingDates = Array.isArray(raw.upcoming_dates)
    ? raw.upcoming_dates.filter((d) => typeof d === "string" && ISO_DATE_RE.test(d)).sort()
    : [];

  return {
    ...raw,
    id: String(raw.id || ""),
    title_de: raw.title_de || "",
    title_en: raw.title_en || "",
    summary_de: raw.summary_de || "",
    summary_en: raw.summary_en || "",
    schedule_summary_de: raw.schedule_summary_de || "",
    schedule_summary_en: raw.schedule_summary_en || "",
    booking_mode: raw.booking_mode || "online_booking",
    price_info: raw.price_info || "",
    sector: raw.sector ?? null,
    venue_name: raw.venue_name || "",
    address: raw.address || null,
    city: raw.city || "",
    lat: toNumberOrNull(raw.lat),
    lon: toNumberOrNull(raw.lon),
    distance_km: toNumberOrNull(raw.distance_km),
    categories: Array.isArray(raw.categories) ? raw.categories : [],
    tags: Array.isArray(raw.tags) ? raw.tags : [],
    primary_source_url: raw.primary_source_url || "",
    source_urls: normalizeSourceUrls(raw),
    confidence_score: toNumberOrNull(raw.confidence_score),
    last_checked_at: raw.last_checked_at || null,
    schedule_type: raw.schedule_type || "recurring",
    recurrence_weekdays: weekdays,
    upcoming_dates: upcomingDates,
  };
}

/**
 * Normalizes an entire `events.json` dataset payload with city-agnostic defaults.
 * @param {?Object} raw
 * @returns {Object}
 */
export function normalizeDataset(raw) {
  const city = raw?.city || {
    slug: "",
    name_de: "",
    name_en: "",
    center_name: "",
    center_lat: null,
    center_lon: null,
    radius_km: 30,
  };
  const windowObj = raw?.window || {
    from_date: "",
    to_date: "",
    horizon_days: 90,
  };
  const events = Array.isArray(raw?.events)
    ? raw.events.map(normalizeEvent).filter(Boolean)
    : [];
  const recurringTours = Array.isArray(raw?.recurring_tours)
    ? raw.recurring_tours.map(normalizeTour).filter(Boolean)
    : [];

  return {
    schema_version: raw?.schema_version || "1.1",
    generated_at: raw?.generated_at || null,
    city,
    window: windowObj,
    stats: raw?.stats || {},
    events,
    recurring_tours: recurringTours,
  };
}

/**
 * Identifies school/kita/university open-day items while preserving non-education
 * industrial, utility, and cultural tours (e.g. BR or Klärwerk) that may also
 * welcome student groups under `school_uni_info_day`.
 * @param {?Object} item
 * @returns {boolean}
 */
export function isSchoolOrKitaItem(item) {
  if (!item) return false;
  if (item.sector && NON_EDUCATION_SECTORS.has(item.sector)) return false;
  if (item.sector === "education_community") return true;

  const cats = Array.isArray(item.categories) ? item.categories : [];
  if (cats.includes("school_uni_info_day")) return true;

  // Catch schools/kitas that only carry open_doors_classic (e.g. Lycée / Schulkalender).
  if (!cats.includes("behind_the_scenes_tour") && !cats.includes("city_wide_open_event")) {
    const text = `${item.title_de || ""} ${item.title_en || ""} ${item.venue_name || ""}`;
    if (SCHOOL_KITA_TEXT_RE.test(text)) return true;
  }
  return false;
}

export function getEffectiveSector(item) {
  if (!item) return null;
  if (item.sector) return item.sector;
  if (isSchoolOrKitaItem(item)) return "education_community";
  return null;
}

export function getEffectiveCategories(item) {
  if (!item) return [];
  const cats = Array.isArray(item.categories) ? item.categories : [];
  if (
    isSchoolOrKitaItem(item) &&
    !cats.includes("school_uni_info_day") &&
    !cats.includes("behind_the_scenes_tour") &&
    !cats.includes("city_wide_open_event")
  ) {
    return ["school_uni_info_day"];
  }
  return cats;
}

function isFreeItem(item) {
  const tags = Array.isArray(item?.tags) ? item.tags : [];
  if (tags.includes("free_entry")) return true;
  return (
    typeof item?.price_info === "string" &&
    /^(free|kostenlos|eintritt frei)/i.test(item.price_info.trim())
  );
}

function matchesDistance(item, maxDistanceKm) {
  const limitKm = toNumberOrNull(maxDistanceKm);
  const itemKm = toNumberOrNull(item.distance_km);
  if (limitKm === null || itemKm === null) return true;
  return itemKm <= limitKm;
}

function matchesTextQuery(item, query) {
  const trimmed = typeof query === "string" ? query.trim().toLowerCase() : "";
  if (!trimmed) return true;

  const haystack = [
    item.title_de,
    item.title_en,
    item.venue_name,
    item.summary_de,
    item.summary_en,
    item.city,
    item.address,
    item.schedule_summary_de,
    item.schedule_summary_en,
  ]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();

  return trimmed
    .split(/\s+/)
    .filter(Boolean)
    .every((token) => haystack.includes(token));
}

function countSymmetricDiff(activeValues, defaultValues) {
  const activeSet = toSet(activeValues);
  const defaultSet = toSet(defaultValues);
  let diff = 0;
  for (const val of activeSet) {
    if (!defaultSet.has(val)) diff += 1;
  }
  for (const val of defaultSet) {
    if (!activeSet.has(val)) diff += 1;
  }
  return diff;
}

/**
 * Evaluates whether a dated event or recurring tour passes all active filters.
 * Categories and sectors use inclusive ON/OFF toggles: passing an explicit array
 * (including `[]` for "All off") restricts results to items matching enabled toggles.
 * @param {?Object} item
 * @param {?Object} filters
 * @returns {boolean}
 */
export function matchesFilters(item, filters) {
  if (!item) return false;
  const f = filters || {};

  if (f.hideSchoolsKitas && isSchoolOrKitaItem(item)) return false;

  if (f.categories !== undefined && f.categories !== null) {
    const selectedCats = toSet(f.categories);
    if (selectedCats.size === 0) return false;
    const itemCats = getEffectiveCategories(item);
    if (itemCats.length > 0 && !itemCats.some((c) => selectedCats.has(c))) return false;
  }

  if (f.sectors !== undefined && f.sectors !== null) {
    const selectedSectors = toSet(f.sectors);
    if (selectedSectors.size === 0) return false;
    const itemSector = getEffectiveSector(item);
    if (itemSector && !selectedSectors.has(itemSector)) return false;
  }

  if (f.freeOnly && !isFreeItem(item)) return false;

  const tags = Array.isArray(item.tags) ? item.tags : [];
  if (f.noRegistrationOnly && tags.includes("registration_required")) return false;
  if (f.kidFriendlyOnly && !tags.includes("kid_friendly")) return false;

  if (!matchesDistance(item, f.maxDistanceKm)) return false;
  return matchesTextQuery(item, f.query);
}

/**
 * Filters a list of dated events against the active filter state.
 * @param {Array<Object>} events
 * @param {?Object} filters
 * @returns {Array<Object>}
 */
export function filterEvents(events, filters) {
  return Array.isArray(events) ? events.filter((evt) => matchesFilters(evt, filters)) : [];
}

/**
 * Filters a list of year-round recurring tours against the active filter state.
 * @param {Array<Object>} tours
 * @param {?Object} filters
 * @returns {Array<Object>}
 */
export function filterRecurringTours(tours, filters) {
  return Array.isArray(tours) ? tours.filter((tour) => matchesFilters(tour, filters)) : [];
}

/**
 * Applies the active filters to both dated events and recurring tours in a dataset.
 * @param {?Object} dataset
 * @param {?Object} filters
 * @returns {{events: Array<Object>, recurringTours: Array<Object>}}
 */
export function applyFilters(dataset, filters) {
  return {
    events: filterEvents(dataset?.events || [], filters),
    recurringTours: filterRecurringTours(dataset?.recurring_tours || [], filters),
  };
}

/**
 * Counts how many filter controls currently differ from `createDefaultFilters`.
 * @param {?Object} filters
 * @param {number=} defaultDistanceKm
 * @returns {number}
 */
export function countActiveFilters(filters, defaultDistanceKm = 30) {
  if (!filters) return 0;
  let count = 0;
  if (filters.query && filters.query.trim()) count += 1;
  if (filters.categories !== undefined && filters.categories !== null) {
    count += countSymmetricDiff(filters.categories, DEFAULT_CATEGORY_IDS);
  }
  if (filters.sectors !== undefined && filters.sectors !== null) {
    count += countSymmetricDiff(filters.sectors, DEFAULT_SECTOR_IDS);
  }
  if (filters.hideSchoolsKitas) count += 1;
  if (filters.freeOnly) count += 1;
  if (filters.noRegistrationOnly) count += 1;
  if (filters.kidFriendlyOnly) count += 1;
  if (
    filters.maxDistanceKm !== null &&
    filters.maxDistanceKm !== undefined &&
    Math.abs(Number(filters.maxDistanceKm) - Number(defaultDistanceKm)) > 0.01
  ) {
    count += 1;
  }
  return count;
}
