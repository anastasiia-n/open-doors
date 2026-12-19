import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  buildCityAnnualAnchorsUrls,
  buildCityDataUrls,
  resolveSelectedCitySlug,
} from "../js/app.js";
import {
  buildMonthCalendarEntries,
  buildMonthGrid,
  getEuropeanWeekday,
  getInitialMonth,
} from "../js/calendar.js";
import {
  CATEGORY_IDS,
  DEFAULT_CATEGORY_IDS,
  DEFAULT_SECTOR_IDS,
  SECTOR_IDS,
  applyFilters,
  countActiveFilters,
  createDefaultFilters,
  deserializeFiltersFromStorage,
  filterEvents,
  filterRecurringTours,
  isSchoolOrKitaItem,
  normalizeDataset,
  normalizeEvent,
  normalizeTour,
  serializeFiltersForStorage,
} from "../js/filters.js";
import {
  formatCityAppTitle,
  formatDistanceKm,
  getBilingualTitles,
  getLocalizedCityName,
} from "../js/i18n.js";
import {
  addDaysToIsoDate,
  buildAnchorReminderEvent,
  buildGoogleCalendarUrl,
  buildIcsContent,
  escapeIcsText,
} from "../js/ics.js";
import { spreadOverlappingPoints } from "../js/map.js";
import {
  computeBookingWatchDate,
  computeNextOccurrenceDate,
  filterAnnualAnchors,
  getUpcomingRadarHighlights,
  groupAnchorsByMonth,
  normalizeAnnualAnchors,
} from "../js/season_radar.js";

const CURRENT_DIR = dirname(fileURLToPath(import.meta.url));
const MANIFEST_PATH = resolve(CURRENT_DIR, "../data/cities.json");
const SAMPLE_DATASET_PATH = resolve(CURRENT_DIR, "../data/munich/events.json");
const MUNICH_ANCHORS_PATH = resolve(CURRENT_DIR, "../data/munich/annual_anchors.json");

/* ics.js tests */

test("ics.js: generates valid RFC 5545 timed event with Europe/Berlin timezone", () => {
  const evt = {
    id: "evt_20270116_hff",
    title_de: "Tag der offenen Tür, HFF München; Studio",
    title_en: "Open Doors Day, HFF Munich; Studio",
    summary_de: "Blick hinter die Kulissen.\nEintritt frei.",
    summary_en: "Behind the scenes.\nFree entry.",
    start_date: "2027-01-16",
    end_date: "2027-01-16",
    start_time: "09:30",
    end_time: "16:00",
    venue_name: "HFF München",
    address: "Bernd-Eichinger-Platz 1, 80333 München",
    city: "München",
    lat: 48.1449,
    lon: 11.5672,
    primary_source_url: "https://www.hff-muenchen.de/de_DE/suche",
  };

  const ics = buildIcsContent(evt, {
    lang: "en",
    now: new Date("2026-12-18T19:00:00Z"),
  });

  // Unfold RFC 5545 folded lines for assertion convenience
  const unfolded = ics.replace(/\r\n /g, "");

  assert.ok(ics.includes("\r\n"), "ICS must use CRLF line endings");
  assert.ok(unfolded.includes("BEGIN:VCALENDAR\r\n"));
  assert.ok(unfolded.includes("VERSION:2.0\r\n"));
  assert.ok(unfolded.includes("BEGIN:VTIMEZONE\r\n"));
  assert.ok(unfolded.includes("TZID:Europe/Berlin\r\n"));
  assert.ok(unfolded.includes("UID:evt_20270116_hff@open-doors.local\r\n"));
  assert.ok(unfolded.includes("DTSTAMP:20261218T190000Z\r\n"));
  assert.ok(unfolded.includes("DTSTART;TZID=Europe/Berlin:20270116T093000\r\n"));
  assert.ok(unfolded.includes("DTEND;TZID=Europe/Berlin:20270116T160000\r\n"));
  assert.ok(
    unfolded.includes("SUMMARY:Open Doors Day\\, HFF Munich\\; Studio\r\n"),
    "Commas and semicolons must be escaped"
  );
  assert.ok(
    unfolded.includes("DESCRIPTION:Behind the scenes.\\nFree entry."),
    "Newlines in description must be escaped as \\n"
  );
  assert.ok(
    unfolded.includes("LOCATION:HFF München\\, Bernd-Eichinger-Platz 1\\, 80333 München\r\n")
  );
  assert.ok(unfolded.includes("URL:https://www.hff-muenchen.de/de_DE/suche\r\n"));
  assert.ok(unfolded.includes("GEO:48.144900;11.567200\r\n"));
  assert.ok(unfolded.endsWith("END:VCALENDAR\r\n"));
});

test("ics.js: timed event without end_time defaults to +2h duration", () => {
  const evt = {
    id: "evt_open_end",
    title_en: "Morning Open Day",
    start_date: "2027-01-30",
    end_date: "2027-01-30",
    start_time: "10:00",
    end_time: null,
    venue_name: "Ernst-Barlach-Schulen",
  };
  const ics = buildIcsContent(evt, { lang: "en" });
  const unfolded = ics.replace(/\r\n /g, "");
  assert.ok(unfolded.includes("DTSTART;TZID=Europe/Berlin:20270130T100000\r\n"));
  assert.ok(unfolded.includes("DTEND;TZID=Europe/Berlin:20270130T120000\r\n"));
});

test("ics.js: generates valid all-day VALUE=DATE event with exclusive DTEND", () => {
  const evt = {
    id: "evt_allday_bmc",
    title_de: "BMC Tag der offenen Tür",
    title_en: "BMC Open Doors Day",
    summary_en: "Open biomedical labs.",
    start_date: "2027-01-31",
    end_date: "2027-01-31",
    start_time: null,
    end_time: null,
    venue_name: "BMC LMU",
    city: "Planegg-Martinsried",
  };

  const ics = buildIcsContent(evt, { lang: "en" });
  const unfolded = ics.replace(/\r\n /g, "");

  assert.ok(!unfolded.includes("BEGIN:VTIMEZONE"), "All-day events omit VTIMEZONE");
  assert.ok(unfolded.includes("DTSTART;VALUE=DATE:20270131\r\n"));
  assert.ok(
    unfolded.includes("DTEND;VALUE=DATE:20270201\r\n"),
    "Month rollover exclusive DTEND should be 2027-02-01"
  );
  assert.equal(addDaysToIsoDate("2027-01-31", 1), "2027-02-01");
  assert.equal(escapeIcsText("a,b;c\\d\ne"), "a\\,b\\;c\\\\d\\ne");
});

test("ics.js: generates accurate Google Calendar URLs for timed and all-day events", () => {
  const timedUrl = buildGoogleCalendarUrl({
    title_en: "TUM Open Campus",
    start_date: "2027-03-12",
    end_date: "2027-03-12",
    start_time: "13:00",
    end_time: "18:00",
    venue_name: "Campus Garching",
    city: "Garching bei München",
    primary_source_url: "https://www.tum.de/open-campus",
  });

  const parsedTimed = new URL(timedUrl);
  assert.equal(parsedTimed.origin + parsedTimed.pathname, "https://calendar.google.com/calendar/render");
  assert.equal(parsedTimed.searchParams.get("action"), "TEMPLATE");
  assert.equal(parsedTimed.searchParams.get("text"), "TUM Open Campus");
  assert.equal(parsedTimed.searchParams.get("dates"), "20270312T130000/20270312T180000");
  assert.equal(parsedTimed.searchParams.get("ctz"), "Europe/Berlin");
  assert.ok(parsedTimed.searchParams.get("location").includes("Campus Garching"));

  const allDayUrl = buildGoogleCalendarUrl({
    title_en: "LMU Campus Day",
    start_date: "2027-01-30",
    end_date: "2027-01-30",
    start_time: null,
    end_time: null,
    venue_name: "LMU München",
  });
  const parsedAllDay = new URL(allDayUrl);
  assert.equal(parsedAllDay.searchParams.get("dates"), "20270130/20270131");
  assert.equal(parsedAllDay.searchParams.get("ctz"), null);
});

/* filters.js tests */

const FIXTURE_EVENTS = [
  normalizeEvent({
    id: "e1",
    title_de: "Kita Schatzkiste Tag der offenen Tür",
    title_en: "Kita Schatzkiste Open Doors",
    summary_en: "Kindergarten visit in Schwabing",
    start_date: "2027-01-26",
    venue_name: "Kita Schatzkiste",
    city: "München",
    distance_km: 4.5,
    categories: ["school_uni_info_day"],
    tags: ["kid_friendly", "free_entry"],
  }),
  normalizeEvent({
    id: "e2",
    title_de: "BMC Tag der offenen Tür",
    title_en: "BMC Biomedical Research Open Day",
    summary_en: "Explore research labs in Martinsried",
    start_date: "2027-02-20",
    venue_name: "Biomedizinisches Centrum LMU",
    city: "Planegg-Martinsried",
    distance_km: 9.1,
    categories: ["open_doors_classic", "behind_the_scenes_tour"],
    tags: ["kid_friendly"],
    sector: "science_research",
  }),
  normalizeEvent({
    id: "e3",
    title_de: "Flughafen München Sonderführung",
    title_en: "Munich Airport Concrete Tour Date",
    summary_en: "Runway and fire station behind the scenes",
    start_date: "2027-02-21",
    venue_name: "Flughafen München",
    city: "Flughafen München",
    distance_km: 28.2,
    categories: ["behind_the_scenes_tour"],
    tags: ["registration_required"],
    source_kind: "recurring_instance",
    parent_tour_id: "tour_airport",
    sector: "aviation_transit",
  }),
];

const FIXTURE_TOURS = [
  normalizeTour({
    id: "tour_bmw",
    title_de: "BMW Werk München – Werksführung",
    title_en: "BMW Plant Munich – Factory Tour",
    schedule_summary_en: "Mon–Fri plant tours",
    booking_mode: "online_booking",
    price_info: "Paid ticket",
    sector: "factory_industry",
    venue_name: "BMW Group Werk München",
    city: "München",
    distance_km: 4.7,
    categories: ["behind_the_scenes_tour"],
    tags: ["registration_required"],
    recurrence_weekdays: [0, 1, 2, 3, 4],
  }),
  normalizeTour({
    id: "tour_klaerwerk",
    title_de: "Klärwerk Gut Großlappen",
    title_en: "Wastewater Treatment Plant Gut Großlappen",
    schedule_summary_en: "Free guided tours by registration",
    booking_mode: "group_request",
    price_info: "Free",
    sector: "water_energy_infra",
    venue_name: "Klärwerk Gut Großlappen",
    city: "München",
    distance_km: 9.7,
    categories: ["behind_the_scenes_tour", "school_uni_info_day"],
    tags: ["registration_required", "free_entry"],
  }),
];

test("filters.js: normalizes v1.1 defaults and v1.2 optional fields cleanly", () => {
  assert.equal(FIXTURE_EVENTS[0].source_kind, "one_off");
  assert.equal(FIXTURE_EVENTS[0].parent_tour_id, null);
  assert.equal(FIXTURE_EVENTS[0].sector, null);
  assert.equal(FIXTURE_EVENTS[2].source_kind, "recurring_instance");
  assert.equal(FIXTURE_EVENTS[2].parent_tour_id, "tour_airport");
  assert.deepEqual(FIXTURE_TOURS[0].recurrence_weekdays, [0, 1, 2, 3, 4]);
  assert.deepEqual(FIXTURE_TOURS[1].recurrence_weekdays, []);
  assert.deepEqual(FIXTURE_TOURS[1].upcoming_dates, []);
});

test("filters.js: defaults include all Locked-Door categories & sectors, exclude legacy Schools/Kitas, and All-on/All-off/attributes/distance/query work", () => {
  const defaults = createDefaultFilters(35);
  assert.deepEqual(defaults.categories, DEFAULT_CATEGORY_IDS);
  assert.deepEqual(defaults.sectors, DEFAULT_SECTOR_IDS);
  assert.equal(CATEGORY_IDS.includes("school_uni_info_day"), false);
  assert.equal(SECTOR_IDS.includes("education_community"), false);
  assert.equal(defaults.categories.includes("school_uni_info_day"), false);
  assert.equal(defaults.sectors.includes("education_community"), false);
  assert.equal(countActiveFilters(defaults, 35), 0);

  // Legacy Kita item (e1) is excluded while BMC research lab (e2), Airport (e3), and both non-edu tours pass
  assert.equal(isSchoolOrKitaItem(FIXTURE_EVENTS[0]), true);
  assert.equal(isSchoolOrKitaItem(FIXTURE_EVENTS[1]), false);
  assert.equal(isSchoolOrKitaItem(FIXTURE_TOURS[1]), false);

  const defaultRes = applyFilters(
    { events: FIXTURE_EVENTS, recurring_tours: FIXTURE_TOURS },
    defaults
  );
  assert.deepEqual(
    defaultRes.events.map((e) => e.id),
    ["e2", "e3"]
  );
  assert.deepEqual(
    defaultRes.recurringTours.map((t) => t.id),
    ["tour_bmw", "tour_klaerwerk"]
  );

  // All-on matches defaults (0 diff) and still excludes legacy Kita item (e1)
  const allOnFilters = {
    ...defaults,
    categories: [...CATEGORY_IDS],
    sectors: [...SECTOR_IDS],
  };
  assert.equal(countActiveFilters(allOnFilters, 35), 0);
  const allOnRes = applyFilters(
    { events: FIXTURE_EVENTS, recurring_tours: FIXTURE_TOURS },
    allOnFilters
  );
  assert.deepEqual(
    allOnRes.events.map((e) => e.id),
    ["e2", "e3"]
  );

  // All-off for categories or sectors returns 0 items
  const allCatsOff = applyFilters(
    { events: FIXTURE_EVENTS, recurring_tours: FIXTURE_TOURS },
    { ...defaults, categories: [] }
  );
  assert.equal(allCatsOff.events.length, 0);
  assert.equal(allCatsOff.recurringTours.length, 0);

  const allSectorsOff = applyFilters(
    { events: FIXTURE_EVENTS, recurring_tours: FIXTURE_TOURS },
    { ...defaults, sectors: [] }
  );
  assert.equal(allSectorsOff.events.length, 0);
  assert.equal(allSectorsOff.recurringTours.length, 0);

  // Category filter (narrowing to behind_the_scenes_tour)
  const btsEvents = filterEvents(FIXTURE_EVENTS, {
    ...defaults,
    categories: ["behind_the_scenes_tour"],
  });
  assert.deepEqual(
    btsEvents.map((e) => e.id),
    ["e2", "e3"]
  );

  // Sector filter (narrowing to water_energy_infra)
  const waterTours = filterRecurringTours(FIXTURE_TOURS, {
    ...defaults,
    sectors: ["water_energy_infra"],
  });
  assert.deepEqual(
    waterTours.map((t) => t.id),
    ["tour_klaerwerk"]
  );

  // freeOnly
  const freeOnly = applyFilters(
    { events: FIXTURE_EVENTS, recurring_tours: FIXTURE_TOURS },
    { ...allOnFilters, freeOnly: true }
  );
  assert.deepEqual(
    freeOnly.events.map((e) => e.id),
    []
  );
  assert.deepEqual(
    freeOnly.recurringTours.map((t) => t.id),
    ["tour_klaerwerk"]
  );

  // noRegistrationOnly
  const noReg = filterEvents(FIXTURE_EVENTS, {
    ...allOnFilters,
    noRegistrationOnly: true,
  });
  assert.deepEqual(
    noReg.map((e) => e.id),
    ["e2"]
  );

  // maxDistanceKm (metric km)
  const within10km = filterEvents(FIXTURE_EVENTS, {
    ...allOnFilters,
    maxDistanceKm: 10,
  });
  assert.deepEqual(
    within10km.map((e) => e.id),
    ["e2"]
  );

  // Text search
  const queryHit = applyFilters(
    { events: FIXTURE_EVENTS, recurring_tours: FIXTURE_TOURS },
    { ...defaults, query: "martinsried" }
  );
  assert.deepEqual(
    queryHit.events.map((e) => e.id),
    ["e2"]
  );
  assert.equal(queryHit.recurringTours.length, 0);
});

test("filters.js: localStorage serialization/deserialization round-trips selections and strips removed school/education IDs", () => {
  const custom = {
    query: "should not be persisted",
    categories: ["open_doors_classic", "behind_the_scenes_tour"],
    sectors: [], // explicit All-off must be preserved
    freeOnly: true,
    noRegistrationOnly: false,
    kidFriendlyOnly: true,
    maxDistanceKm: 15,
  };

  const serialized = serializeFiltersForStorage(custom);
  const restored = deserializeFiltersFromStorage(serialized, 30);
  assert.equal(restored.query, "");
  assert.deepEqual(restored.categories, ["open_doors_classic", "behind_the_scenes_tour"]);
  assert.deepEqual(restored.sectors, []);
  assert.equal(restored.freeOnly, true);
  assert.equal(restored.noRegistrationOnly, false);
  assert.equal(restored.kidFriendlyOnly, true);
  assert.equal(restored.maxDistanceKm, 15);

  // Invalid JSON or legacy school/education IDs fall back / strip safely
  const fallback = deserializeFiltersFromStorage("{not-json", 25);
  assert.deepEqual(fallback, createDefaultFilters(25));

  const cleaned = deserializeFiltersFromStorage(
    JSON.stringify({
      categories: ["open_doors_classic", "school_uni_info_day", "unknown_cat"],
      sectors: ["brewery_food", "education_community", "bad_sector"],
      maxDistanceKm: 99,
    }),
    30
  );
  assert.deepEqual(cleaned.categories, ["open_doors_classic"]);
  assert.deepEqual(cleaned.sectors, ["brewery_food"]);
  assert.equal(cleaned.maxDistanceKm, 35);
});

test("filters.js: parses real synced web/data/cities.json & web/data/munich/events.json without errors", () => {
  const manifest = JSON.parse(readFileSync(MANIFEST_PATH, "utf8"));
  assert.equal(manifest.default_city, "munich");
  assert.ok(Array.isArray(manifest.cities) && manifest.cities.length >= 1);
  const munichEntry = manifest.cities.find((c) => c.slug === "munich");
  assert.ok(munichEntry, "Manifest must include munich entry");
  assert.equal(munichEntry.data_path, "./data/munich/events.json");

  const raw = JSON.parse(readFileSync(SAMPLE_DATASET_PATH, "utf8"));
  const dataset = normalizeDataset(raw);
  assert.ok(dataset.events.length > 0, "Sample dataset should contain dated events");
  assert.ok(dataset.recurring_tours.length > 0, "Sample dataset should contain recurring tours");

  // Default filters keep non-education Locked-Door events and never exceed total events
  const defaultFiltered = applyFilters(dataset, createDefaultFilters(dataset.city.radius_km));
  assert.ok(defaultFiltered.events.length > 0);
  assert.ok(defaultFiltered.events.length <= dataset.events.length);
  assert.equal(defaultFiltered.recurringTours.length, dataset.recurring_tours.length);

  // Turning all active categories & sectors ON shows every non-school Locked-Door item
  const allOn = applyFilters(dataset, {
    ...createDefaultFilters(dataset.city.radius_km),
    categories: [...CATEGORY_IDS],
    sectors: [...SECTOR_IDS],
  });
  const expectedEligibleEvents = dataset.events.filter((e) => !isSchoolOrKitaItem(e));
  assert.equal(allOn.events.length, expectedEligibleEvents.length);
  assert.equal(allOn.recurringTours.length, dataset.recurring_tours.length);
});

/* calendar.js tests */

test("calendar.js: Monday-first European month grid math", () => {
  // 2027-01-01 is Friday (weekday = 4)
  assert.equal(getEuropeanWeekday(2027, 1, 1), 4);
  const jan2027 = buildMonthGrid(2027, 1);
  assert.equal(jan2027.length, 35, "Jan 2027 spans 5 full Mon-Sun weeks");
  assert.equal(jan2027[0].isoDate, "2026-12-28", "First cell is Monday Dec 28, 2026");
  assert.equal(jan2027[0].weekday, 0);
  assert.equal(jan2027[0].inCurrentMonth, false);
  assert.equal(jan2027[4].isoDate, "2027-01-01");
  assert.equal(jan2027[4].inCurrentMonth, true);
  assert.equal(jan2027[jan2027.length - 1].isoDate, "2027-01-31");
  assert.equal(jan2027[jan2027.length - 1].weekday, 6, "Last cell is Sunday");

  // 2027-02-01 is Monday (weekday = 0), 28 days -> exactly 28 cells (4 full weeks)
  const feb2027 = buildMonthGrid(2027, 2);
  assert.equal(feb2027.length, 28);
  assert.equal(feb2027[0].isoDate, "2027-02-01");
  assert.equal(feb2027[27].isoDate, "2027-02-28");
});

test("calendar.js: concrete placement, toggle-off vs toggle-on projection, and duplicate avoidance", () => {
  const concreteEvents = [
    normalizeEvent({
      id: "evt_oneoff",
      title_en: "BMC Open Day",
      start_date: "2027-02-20",
      end_date: "2027-02-20",
      start_time: "10:00",
      source_kind: "one_off",
    }),
    normalizeEvent({
      id: "evt_bmw_concrete",
      title_en: "BMW Plant Special Guided Slot",
      start_date: "2027-02-03", // Wednesday (weekday = 2)
      end_date: "2027-02-03",
      start_time: "14:00",
      source_kind: "recurring_instance",
      parent_tour_id: "tour_bmw",
    }),
  ];

  const tours = [
    normalizeTour({
      id: "tour_bmw",
      title_en: "BMW Plant Tour",
      recurrence_weekdays: [0, 1, 2, 3, 4], // Mon-Fri
    }),
  ];

  // Toggle OFF (default): no projected entries appear
  const offRes = buildMonthCalendarEntries({
    year: 2027,
    month: 2,
    events: concreteEvents,
    recurringTours: tours,
    showWeeklyRecurring: false,
  });

  assert.equal(offRes.byDate["2027-02-20"].length, 1);
  assert.equal(offRes.byDate["2027-02-20"][0].entryKind, "one_off");
  assert.equal(offRes.byDate["2027-02-03"].length, 1);
  assert.equal(offRes.byDate["2027-02-03"][0].entryKind, "recurring_instance");
  assert.equal(offRes.byDate["2027-02-01"].length, 0, "Monday should have 0 projected tours when toggle is OFF");

  // Toggle ON: projects Mon-Fri across Feb 2027 EXCEPT 2027-02-03 where concrete recurring_instance exists
  const onRes = buildMonthCalendarEntries({
    year: 2027,
    month: 2,
    events: concreteEvents,
    recurringTours: tours,
    showWeeklyRecurring: true,
  });

  // 2027-02-01 (Monday) gets projected BMW tour
  assert.equal(onRes.byDate["2027-02-01"].length, 1);
  assert.equal(onRes.byDate["2027-02-01"][0].entryKind, "projected_recurring");
  assert.equal(onRes.byDate["2027-02-01"][0].isProjected, true);

  // 2027-02-06 (Saturday) does NOT get Mon-Fri tour
  assert.equal(onRes.byDate["2027-02-06"].length, 0);

  // 2027-02-03 (Wednesday) has ONLY the concrete recurring_instance, NOT a duplicate projected copy!
  assert.equal(onRes.byDate["2027-02-03"].length, 1);
  assert.equal(onRes.byDate["2027-02-03"][0].id, "evt_bmw_concrete");
  assert.equal(onRes.byDate["2027-02-03"][0].entryKind, "recurring_instance");
});

test("calendar.js: getInitialMonth picks earliest concrete event month", () => {
  const initial = getInitialMonth(
    [{ start_date: "2027-02-20" }, { start_date: "2027-01-16" }],
    { from_date: "2026-12-18", to_date: "2027-03-18" }
  );
  assert.deepEqual(initial, { year: 2027, month: 1 });
});

/* map.js & i18n.js helper tests */

test("map.js: spreadOverlappingPoints separates identical coordinates", () => {
  const pts = spreadOverlappingPoints([
    { id: "a", lat: 48.1372, lon: 11.5756 },
    { id: "b", lat: 48.1372, lon: 11.5756 },
    { id: "c", lat: 48.2000, lon: 11.6000 },
  ]);
  assert.equal(pts.length, 3);
  const a = pts.find((p) => p.id === "a");
  const b = pts.find((p) => p.id === "b");
  const c = pts.find((p) => p.id === "c");
  assert.notEqual(`${a.displayLat},${a.displayLon}`, `${b.displayLat},${b.displayLon}`);
  assert.equal(c.displayLat, 48.2);
  assert.equal(c.displayLon, 11.6);
});

test("i18n.js: bilingual titles and metric distance formatting", () => {
  const item = {
    title_de: "Tag der offenen Tür – HFF München",
    title_en: "Open Doors Day – HFF Munich",
  };
  assert.deepEqual(getBilingualTitles(item, "en"), {
    primary: "Open Doors Day – HFF Munich",
    secondary: "Tag der offenen Tür – HFF München",
  });
  assert.deepEqual(getBilingualTitles(item, "de"), {
    primary: "Tag der offenen Tür – HFF München",
    secondary: null,
  });
  assert.equal(formatDistanceKm(4.7, "en"), "4.7 km");
  assert.equal(formatDistanceKm(4.7, "de"), "4,7 km");
  assert.equal(formatDistanceKm(15.5, "en"), "16 km");
});

test("app.js & i18n.js: multi-city manifest resolution, ?city= override, and dynamic city headers", () => {
  const manifest = {
    default_city: "munich",
    cities: [
      {
        slug: "munich",
        name_de: "München",
        name_en: "Munich",
        data_path: "./data/munich/events.json",
      },
      {
        slug: "vienna",
        name_de: "Wien",
        name_en: "Vienna",
        data_path: "./data/vienna/events.json",
      },
    ],
  };

  assert.equal(resolveSelectedCitySlug(manifest, ""), "munich");
  assert.equal(resolveSelectedCitySlug(manifest, "?city=vienna"), "vienna");
  assert.equal(resolveSelectedCitySlug(manifest, "?city=VIENNA"), "vienna");
  assert.equal(resolveSelectedCitySlug(manifest, "?city=unknown"), "munich");

  assert.deepEqual(buildCityDataUrls("vienna", manifest.cities[1]), [
    "./data/vienna/events.json",
    "../data/vienna/events.json",
  ]);

  assert.equal(getLocalizedCityName(manifest.cities[0], "en"), "Munich");
  assert.equal(getLocalizedCityName(manifest.cities[0], "de"), "München");
  assert.equal(formatCityAppTitle(manifest.cities[0], "en"), "Munich Open Doors");
  assert.equal(formatCityAppTitle(manifest.cities[0], "de"), "Tag der offenen Tür München");
  assert.equal(formatCityAppTitle(manifest.cities[1], "en"), "Vienna Open Doors");
  assert.equal(formatCityAppTitle(manifest.cities[1], "de"), "Tag der offenen Tür Wien");
  assert.equal(formatCityAppTitle(null, "en"), "Open Doors");
  assert.equal(formatCityAppTitle(null, "de"), "Tag der offenen Tür");

  assert.deepEqual(buildCityAnnualAnchorsUrls("munich", {
    slug: "munich",
    annual_anchors_path: "./data/munich/annual_anchors.json",
  }), ["./data/munich/annual_anchors.json"]);
  assert.deepEqual(buildCityAnnualAnchorsUrls("vienna", manifest.cities[1]), []);
  assert.deepEqual(buildCityAnnualAnchorsUrls("munich", null), [
    "./data/munich/annual_anchors.json",
  ]);
});

/* season_radar.js & anchor reminder .ics tests */

test("season_radar.js: normalizes anchors, projects annual/confirmed/biennial dates, computes watch dates & grouping", () => {
  const normalized = normalizeAnnualAnchors({
    schema_version: "1.0",
    city_slug: "munich",
    anchors: [
      {
        id: "odd_biennial",
        month: 1,
        cadence: "biennial",
        biennial_parity: "odd",
        typical_day: 15,
        reminder_lead_days: 28,
        title_en: "Long Night of Architecture",
        title_de: "Lange Nacht der Architektur",
        sector: "media_culture",
        free_entry: true,
        official_url: "https://bau-muenchen.com/",
      },
      {
        id: "even_biennial",
        month: 3,
        cadence: "biennial",
        biennial_parity: "even",
        typical_day: 7,
        reminder_lead_days: 21,
        title_en: "Day of the Archives",
        title_de: "Tag der Archive",
        sector: "media_culture",
        free_entry: true,
        official_url: "https://www.vda.archiv.net/tag-der-archive.html",
      },
      {
        id: "confirmed_pottery",
        month: 3,
        cadence: "annual",
        confirmed_date: "2027-03-13",
        confirmed_end_date: "2027-03-14",
        typical_day: 13,
        reminder_lead_days: 14,
        title_en: "Open Pottery Studios",
        title_de: "Tag der offenen Töpferei",
        sector: "media_culture",
        free_entry: true,
        official_url: "https://www.tag-der-offenen-toepferei.de/",
      },
      {
        id: "summer_span",
        month: 6,
        end_month: 7,
        cadence: "annual",
        typical_day: 28,
        reminder_lead_days: 21,
        title_en: "Summer Studios",
        title_de: "Sommerfest Ateliers",
        sector: "media_culture",
        free_entry: true,
        official_url: "https://www.domagkateliers.com/veranstaltung-uebersicht",
      },
    ],
  });

  assert.equal(normalized.city_slug, "munich");
  assert.equal(normalized.anchors.length, 4);

  const [oddBiennial, evenBiennial, confirmedPottery, summerSpan] = normalized.anchors;

  // From Dec 19, 2026:
  assert.equal(computeNextOccurrenceDate(oddBiennial, "2026-12-19"), "2027-01-15");
  assert.equal(computeNextOccurrenceDate(evenBiennial, "2026-12-19"), "2028-03-07");
  assert.equal(computeNextOccurrenceDate(confirmedPottery, "2026-12-19"), "2027-03-13");
  assert.equal(computeNextOccurrenceDate(summerSpan, "2026-12-19"), "2027-06-28");

  // Once 2027-03-14 passes, confirmedPottery projects to 2028-03-13
  assert.equal(computeNextOccurrenceDate(confirmedPottery, "2027-04-01"), "2028-03-13");
  // Odd biennial after Jan 2027 advances to odd year 2029
  assert.equal(computeNextOccurrenceDate(oddBiennial, "2027-02-01"), "2029-01-15");

  // Booking watch dates
  assert.equal(computeBookingWatchDate("2027-03-13", 14), "2027-02-27");
  assert.equal(computeBookingWatchDate("2027-09-18", 35), "2027-08-14");

  // Month grouping (spans end_month cleanly)
  const grouped = groupAnchorsByMonth(normalized.anchors);
  assert.equal(grouped[1].length, 1);
  assert.equal(grouped[2].length, 0);
  assert.equal(grouped[3].length, 2);
  assert.equal(grouped[6].length, 1);
  assert.equal(grouped[7].length, 1);

  // Upcoming highlights sorted chronologically from 2026-12-19
  const upcoming = getUpcomingRadarHighlights(normalized.anchors, "2026-12-19", 3);
  assert.deepEqual(
    upcoming.map((a) => a.id),
    ["odd_biennial", "confirmed_pottery", "summer_span"]
  );
  assert.equal(upcoming[1].isConfirmed, true);
  assert.equal(upcoming[0].isConfirmed, false);

  // Month & query filtering
  const julyHits = filterAnnualAnchors(normalized.anchors, {
    month: 7,
    referenceIsoDate: "2026-12-19",
  });
  assert.deepEqual(julyHits.map((a) => a.id), ["summer_span"]);

  const queryHits = filterAnnualAnchors(normalized.anchors, {
    query: "töpferei",
    referenceIsoDate: "2026-12-19",
  });
  assert.deepEqual(queryHits.map((a) => a.id), ["confirmed_pottery"]);
});

test("ics.js: buildAnchorReminderEvent generates booking-watch .ics with VALARM and Google Calendar URL", () => {
  const anchor = {
    id: "munich_tag_der_schiene",
    month: 9,
    cadence: "annual",
    typical_day: 18,
    reminder_lead_days: 35,
    typical_timing_en: "Mid-September (Fri–Sun)",
    typical_timing_de: "Mitte September (Fr–So)",
    title_en: "Day of Rail (Tag der Schiene)",
    title_de: "Tag der Schiene",
    hook_en: "Go backstage at DB signal boxes and Marienhof 25 m underground.",
    hook_de: "Hinter den Kulissen von DB-Stellwerk und Marienhof (25 m tief).",
    registration_note_en: "Slots book out within hours.",
    registration_note_de: "Plätze sind binnen Stunden ausgebucht.",
    official_url: "https://tag-der-schiene.de/",
  };

  const remEvt = buildAnchorReminderEvent(anchor, {
    referenceDate: "2026-12-19",
    lang: "en",
    cityName: "Munich",
  });

  assert.equal(remEvt.target_date, "2027-09-18");
  assert.equal(remEvt.watch_date, "2027-08-14");
  assert.equal(remEvt.start_date, "2027-08-14");
  assert.equal(remEvt.alarmDaysBefore, 1);

  const ics = buildIcsContent(remEvt, {
    lang: "en",
    now: new Date("2026-12-19T09:00:00Z"),
  });
  const unfolded = ics.replace(/\r\n /g, "");

  assert.ok(unfolded.includes("DTSTART;VALUE=DATE:20270814\r\n"));
  assert.ok(unfolded.includes("DTEND;VALUE=DATE:20270815\r\n"));
  assert.ok(unfolded.includes("SUMMARY:Booking Watch: Day of Rail (Tag der Schiene)\r\n"));
  assert.ok(unfolded.includes("URL:https://tag-der-schiene.de/\r\n"));
  assert.ok(unfolded.includes("BEGIN:VALARM\r\n"));
  assert.ok(unfolded.includes("TRIGGER:-P1D\r\n"));
  assert.ok(unfolded.includes("END:VALARM\r\n"));

  const gcal = new URL(buildGoogleCalendarUrl(remEvt, { lang: "de" }));
  assert.equal(gcal.searchParams.get("dates"), "20270814/20270815");
  assert.equal(gcal.searchParams.get("text"), "Anmelde-Reminder: Tag der Schiene");
  assert.ok(gcal.searchParams.get("details").includes("https://tag-der-schiene.de/"));
});

test("season_radar.js: real synced web/data/munich/annual_anchors.json is complete and valid", () => {
  const manifest = JSON.parse(readFileSync(MANIFEST_PATH, "utf8"));
  const munichEntry = manifest.cities.find((c) => c.slug === "munich");
  assert.ok(munichEntry, "Manifest must include munich");
  assert.equal(munichEntry.annual_anchors_path, "./data/munich/annual_anchors.json");
  assert.ok(munichEntry.annual_anchor_count >= 13 && munichEntry.annual_anchor_count <= 14);

  const raw = JSON.parse(readFileSync(MUNICH_ANCHORS_PATH, "utf8"));
  const normalized = normalizeAnnualAnchors(raw);
  assert.equal(normalized.city_slug, "munich");
  assert.equal(normalized.anchors.length, munichEntry.annual_anchor_count);

  const validSectors = new Set(SECTOR_IDS);
  const seenIds = new Set();

  for (const anchor of normalized.anchors) {
    assert.ok(anchor.id && !seenIds.has(anchor.id), `Unique anchor id required: ${anchor.id}`);
    seenIds.add(anchor.id);
    assert.ok(anchor.month >= 1 && anchor.month <= 12);
    assert.ok(["annual", "biennial"].includes(anchor.cadence));
    assert.ok(validSectors.has(anchor.sector), `Invalid sector '${anchor.sector}' on ${anchor.id}`);
    assert.ok(anchor.official_url.startsWith("https://"), `HTTPS official_url required on ${anchor.id}`);
    assert.ok(anchor.title_en.length > 0 && anchor.title_de.length > 0);
    assert.ok(anchor.hook_en.length > 0 && anchor.hook_de.length > 0);
    assert.ok(anchor.typical_timing_en.length > 0 && anchor.typical_timing_de.length > 0);
    assert.ok(anchor.registration_note_en.length > 0 && anchor.registration_note_de.length > 0);
    assert.ok(anchor.highlights_en.length >= 3 && anchor.highlights_de.length >= 3);
  }

  // Confirmed 2027-03-13 Tag der offenen Töpferei anchor must be present
  const pottery = normalized.anchors.find((a) => a.id === "munich_tag_der_offenen_toepferei");
  assert.ok(pottery, "Tag der offenen Töpferei anchor must exist");
  assert.equal(pottery.confirmed_date, "2027-03-13");
  assert.equal(pottery.confirmed_end_date, "2027-03-14");
});
