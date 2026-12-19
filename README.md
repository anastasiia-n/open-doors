# Open Doors (`Tag der offenen Tür`)

Automated, zero-manual-curation multi-city discovery, verification, and bilingual web calendar for upcoming **"Tag der offenen Tür"** events, behind-the-scenes tours, city-wide open events, and campus/school open days.

Designed for **€0/month, zero-quota operation** (no paid search API keys required) with a modular per-city plugin architecture (`cities/<slug>/`) so adding Berlin, Hamburg, or Vienna requires **zero edits to `collector/` or `web/`**.

## Currently Configured Cities

| Slug | City | Center | Radius | Official Sources |
|---|---|---|---:|---:|
| `munich` | Munich (`München`) | Marienplatz (`48.1372, 11.5756`) | `30.0 km` | 30 institutional & local pages |

## Coverage & Two-Bucket Data Model (`data/<slug>/events.json`, Schema `v1.2`)

1. **`events` (`schedule_type: "dated"`):** Strictly verified upcoming open-door events with an explicit calendar date inside `[from_date, from_date + horizon_days]` and within `<= radius_km`. Tagged with `source_kind` (`"one_off"` or `"recurring_instance"` from city concrete-date adapters), optional `parent_tour_id`, and `sector`. Ambiguous or postponed one-off pages remain strictly rejected.
2. **`recurring_tours` (`schedule_type: "recurring"`):** Verified year-round / recurring behind-the-scenes visits within `<= radius_km` (water & energy infrastructure, factories, breweries, airports/transit museums, opera/TV studios), tagged with `sector`, `booking_mode` (`online_booking` | `group_request` | `scheduled_open_days`), `recurrence_weekdays` (`0=Mon..6=Sun`), `upcoming_dates`, bilingual schedule summaries, and pricing info.

| Category ID | Scope |
|---|---|
| `open_doors_classic` | Classic annual/one-off "Tag der offenen Tür" (fire brigade, police, THW, hospitals, research institutes, breweries, farms, civic offices) |
| `city_wide_open_event` | City-wide special open events (*Tag des offenen Denkmals*, *Lange Nacht der Museen/Wissenschaft*, *Offene Ateliers*) |
| `behind_the_scenes_tour` | Guided behind-the-scenes tours (airports, opera backstage, water/sewage plants, factories, TV/radio studios) |
| `school_uni_info_day` | University open campuses (*Campustag*, *Open Campus*, *Studieninfotag*), schools, Kitas, and vocational academies |

Canonical tags: `registration_required`, `free_entry`, `kid_friendly`, `city_wide_event`.

## Quick Start

### 1. Run Offline Against the Munich Seed Snapshot

CLI flags automatically default output, report, cache, and health paths to `data/<city>/...`:

```bash
python3 -m collector \
  --city munich \
  --provider seed \
  --input-snapshot data/munich/seed_snapshot.json \
  --from-date 2026-12-18

python3 scripts/sync_web_data.py
```

### 2. Run Live Zero-Quota Discovery (No Search API Keys Required)

```bash
# Optional: set GEMINI_API_KEY for LLM-assisted German->English summaries
python3 -m collector \
  --city munich \
  --provider free \
  --rotation-slot 0 \
  --horizon-days 90 \
  --allow-nominatim

python3 scripts/sync_web_data.py
```

### 3. Preview the Multi-City Static Web App Locally

```bash
python3 -m http.server 8000 --directory web
# Open http://localhost:8000/ (or http://localhost:8000/?city=munich)
```

### 4. Run All Tests

```bash
python3 -m unittest discover -s tests -v
node --test web/tests/frontend.test.mjs
node --check web/js/*.js
```

## How to Add a New City

Adding a new city (e.g. `berlin`, `hamburg`, or `vienna`) requires **zero edits to `collector/` or `web/`**:

1. **Create `cities/<slug>/config.py`:**
   - Define a `CityConfig` with `slug`, `name_de`, `name_en`, `center_name`, `center_lat`, `center_lon`, `radius_km`, `surrounding_towns`, `postal_code_prefixes`, `landmark_terms`, and official `direct_sources`.
   - Optionally add a `KNOWN_COORDINATES` dict (neighborhoods, postal codes, and surrounding towns) for fast offline geocoding fallback.
2. **Optional — Create `cities/<slug>/adapters.py`:**
   - Add multi-date institutional page parsers (e.g., local VHS or transit museum open days), a `match_<slug>_adapter(candidate)` matcher, `TOUR_LINK_HINTS`, and location overrides if needed.
3. **Export `CITY_PLUGIN` in `cities/<slug>/__init__.py`:**
   - Instantiate `CityPlugin(config=..., aliases=(...), known_coordinates=..., adapters=..., ...)` and bind it to `CITY_PLUGIN`.
   - `cities/__init__.py` auto-discovers every subpackage under `cities/` exposing `CITY_PLUGIN`.
4. **Collect & Sync Data:**
   ```bash
   python3 -m collector --city <slug> --provider free --allow-nominatim
   python3 scripts/sync_web_data.py
   ```
   - Collector writes to `data/<slug>/events.json`, `report.md`, `geocode_cache.json`, `source_health.json`, `health_status.json`, and `health_alert.md`.
   - `scripts/sync_web_data.py` copies every `data/<slug>/events.json` into `web/data/<slug>/events.json` and regenerates `web/data/cities.json`.
   - As soon as `web/data/cities.json` lists more than one city, the frontend header automatically displays a city selector dropdown and supports deep links via `?city=<slug>`.
   - `.github/workflows/refresh-and-deploy.yml` automatically discovers and refreshes every registered city on schedule.

## Project Layout

```text
open-doors/
├── cities/
│   ├── __init__.py                 # CityPlugin dataclass & auto-discovery registry
│   └── munich/
│       ├── __init__.py             # Exports CITY_PLUGIN & MUNICH_CONFIG
│       ├── config.py               # Munich CityConfig, 30 direct sources, coordinates & venue patterns
│       └── adapters.py             # MVG Museum & MVHS concrete-date parsers + Munich link/location rules
├── collector/                      # 100% city-agnostic discovery & verification engine
│   ├── __init__.py
│   ├── __main__.py
│   ├── models.py                   # CityConfig, DirectSource, Event, RecurringTour, JSON schemas
│   ├── queries.py                  # Rotating German discovery query builder
│   ├── search.py                   # DirectSource (HTML/RSS/iCal), Google News RSS, DuckDuckGo, Seed
│   ├── adapters.py                 # Generic CityPlugin adapter dispatcher & parent-tour linker
│   ├── extract.py                  # HTML/JSON-LD parser, German date/time parser, rule + Gemini extractors
│   ├── verify.py                   # Date-window validator, cached Nominatim geocoder, Haversine, dedup
│   ├── health.py                   # Per-source health ledger, parse-rot detection & publish guards
│   └── cli.py                      # CLI entry point with automatic data/<city>/... defaults
├── data/
│   └── munich/
│       ├── seed_snapshot.json      # Offline Munich discovery & page-extract snapshot
│       ├── events.json             # Verified upcoming Munich events & recurring tours
│       ├── report.md               # Human-readable discovery & rejection summary
│       ├── geocode_cache.json      # Cached venue/city coordinates
│       ├── source_health.json      # Persistent per-source health ledger
│       ├── health_status.json      # Machine-readable latest run health status
│       └── health_alert.md         # Markdown alert summary for CI notifications
├── scripts/
│   └── sync_web_data.py            # Syncs data/<city>/events.json -> web/data/<city>/ + web/data/cities.json
├── web/                            # Zero-build static bilingual multi-city frontend
│   ├── index.html
│   ├── css/styles.css
│   ├── js/                         # app.js, calendar.js, filters.js, i18n.js, ics.js, map.js
│   ├── data/
│   │   ├── cities.json             # Multi-city manifest
│   │   └── munich/events.json      # Synced Munich dataset
│   └── tests/frontend.test.mjs
├── tests/
│   ├── test_collector.py
│   └── test_health_and_cache.py
├── .github/workflows/
│   └── refresh-and-deploy.yml      # Multi-city refresh, per-city health issues & Pages deploy
├── .env.example
├── requirements.txt
└── README.md
```
