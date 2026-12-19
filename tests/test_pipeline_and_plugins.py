"""Unit & integration tests for zero-quota discovery parsers, multi-city plugins, CLI, and web sync."""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import tempfile
import unittest

from cities import CityPlugin, get_city_config, get_city_plugin, list_cities, list_city_slugs
from cities.munich import CITY_PLUGIN as MUNICH_PLUGIN, MUNICH_CONFIG
from collector.cli import _parse_args, default_city_paths, resolve_cli_paths, run_collector
from collector.extract import extract_event_from_candidate
from collector.models import CityConfig, get_city_config as models_get_city_config
from collector.queries import build_discovery_queries
from collector.search import (
    DuckDuckGoProvider,
    FileSeedProvider,
    GoogleNewsRSSProvider,
    parse_ical_vevents,
    parse_rss_or_atom_xml,
)
from scripts.sync_web_data import sync_all_cities


class TestZeroQuotaParsersAndQueries(unittest.TestCase):
    def test_google_news_rss_parser(self) -> None:
        rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel><title>Google News</title>
        <item>
          <title>Tag der offenen Tür im Klärwerk München am 27. Februar 2027</title>
          <link>https://www.muenchen.de/aktuell/klaerwerk-tdot-2027</link>
          <description>&lt;p&gt;Kostenloser Blick hinter die Kulissen der Stadtentwässerung München.&lt;/p&gt;</description>
          <pubDate>Thu, 17 Dec 2026 10:00:00 GMT</pubDate>
        </item>
        </channel></rss>"""
        cands = parse_rss_or_atom_xml(rss_xml, query="test", provider="google_news_rss")
        self.assertEqual(len(cands), 1)
        self.assertIn("Klärwerk München", cands[0].title)
        url = GoogleNewsRSSProvider().build_rss_url('"Tag der offenen Tür" München 2027')
        self.assertIn("news.google.com/rss/search", url)
        self.assertIn("ceid=DE%3Ade", url)

    def test_ical_vevent_parser_and_extraction(self) -> None:
        ics = (
            "BEGIN:VCALENDAR\r\n"
            "VERSION:2.0\r\n"
            "BEGIN:VEVENT\r\n"
            "SUMMARY:Tag der offenen Tür – Sternwarte Garching\r\n"
            "DTSTART:20270306T100000\r\n"
            "DTEND:20270306T160000\r\n"
            "LOCATION:Karl-Schwarzschild-Str. 1, 85748 Garching bei München\r\n"
            "DESCRIPTION:Kostenloser Eintritt, keine Anmeldung erforderlich. Kinderprogramm.\r\n"
            "URL:https://www.eso.org/public/events/garching-open-day-2027\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )
        cands = parse_ical_vevents(ics, source_url="https://www.eso.org/events.ics")
        self.assertEqual(len(cands), 1)
        evt, rej = extract_event_from_candidate(cands[0], MUNICH_CONFIG, date(2026, 12, 18), 90)
        self.assertIsNone(rej)
        assert evt is not None
        self.assertEqual(evt.start_date, "2027-03-06")
        self.assertEqual(evt.start_time, "10:00")
        self.assertEqual(evt.end_time, "16:00")
        self.assertEqual(evt.city, "Garching bei München")

    def test_duckduckgo_html_parser(self) -> None:
        sample_html = (
            '<div class="result"><a class="result__a" '
            'href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.lmu.de%2Fcampustag">Campustag - LMU München</a>'
            '<a class="result__snippet">Der nächste LMU-Campustag findet am 30. Januar 2027 statt.</a></div>'
        )
        rows = DuckDuckGoProvider.parse_duckduckgo_html(sample_html)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["url"], "https://www.lmu.de/campustag")
        self.assertIn("30. Januar 2027", rows[0]["snippet"])

    def test_rotating_queries_cover_all_slots(self) -> None:
        all_q = build_discovery_queries(MUNICH_CONFIG, date(2026, 12, 18), 90)
        self.assertGreaterEqual(len(all_q), 9)
        slot0 = build_discovery_queries(MUNICH_CONFIG, date(2026, 12, 18), 90, rotation_slot=0)
        slot1 = build_discovery_queries(MUNICH_CONFIG, date(2026, 12, 18), 90, rotation_slot=1)
        slot2 = build_discovery_queries(MUNICH_CONFIG, date(2026, 12, 18), 90, rotation_slot=2)
        self.assertEqual(len(slot0) + len(slot1) + len(slot2), len(all_q))
        self.assertTrue(any("2027" in q.query for q in all_q))

    def test_end_to_end_seed_snapshot_pipeline(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        snapshot = repo_root / "data" / "munich" / "seed_snapshot.json"
        self.assertTrue(snapshot.exists(), "Seed snapshot must exist")
        with tempfile.TemporaryDirectory() as tmpdir:
            out_json = Path(tmpdir) / "events.json"
            out_md = Path(tmpdir) / "report.md"
            cache_json = Path(tmpdir) / "cache.json"
            payload = run_collector(
                city=MUNICH_CONFIG,
                from_date=date(2026, 12, 18),
                horizon_days=90,
                provider=FileSeedProvider(snapshot),
                geocode_cache_path=cache_json,
                output_path=out_json,
                report_path=out_md,
                use_llm="never",
                allow_nominatim=False,
            )
            self.assertTrue(out_json.exists())
            self.assertTrue(out_md.exists())
            events = payload["events"]
            self.assertEqual(payload["schema_version"], "1.2")
            # Locked-Door guard filters legacy schools/Kitas out of the seed snapshot while keeping labs, civic & MVHS tours.
            self.assertGreaterEqual(len(events), 12)
            one_off_events = [e for e in events if e["source_kind"] == "one_off"]
            rec_instances = [e for e in events if e["source_kind"] == "recurring_instance"]
            self.assertGreaterEqual(len(one_off_events), 2)
            self.assertEqual(len(rec_instances), 10)
            self.assertGreater(
                payload["stats"]["rejection_breakdown"].get("school_or_kita_excluded", 0),
                0,
            )
            for ev in events:
                self.assertGreaterEqual(ev["start_date"], "2026-12-18")
                self.assertLessEqual(ev["start_date"], "2027-03-18")
                self.assertLessEqual(ev["distance_km"], 30.0)
                self.assertTrue(ev["title_de"])
                self.assertTrue(ev["title_en"])
                self.assertTrue(ev["primary_source_url"])
                self.assertIn(ev["source_kind"], ("one_off", "recurring_instance"))
                self.assertIsNotNone(ev["sector"])

            tours = payload["recurring_tours"]
            self.assertEqual(len(tours), 10)
            sectors = {t["sector"] for t in tours}
            self.assertTrue(
                {"water_energy_infra", "factory_industry", "brewery_food", "aviation_transit", "media_culture"}
                <= sectors
            )
            mvg_tour = next(t for t in tours if "mvg museum" in t["venue_name"].lower())
            self.assertEqual(
                mvg_tour["upcoming_dates"],
                ["2027-01-10", "2027-01-24", "2027-02-14", "2027-02-28", "2027-03-14"],
            )
            swm_tour = next(t for t in tours if "swm" in t["title_de"].lower())
            self.assertEqual(swm_tour["upcoming_dates"], ["2027-03-03"])
            bmw_tour = next(t for t in tours if "bmw" in t["venue_name"].lower())
            self.assertEqual(bmw_tour["recurrence_weekdays"], [0, 1, 2, 3, 4])
            for tour in tours:
                self.assertEqual(tour["schedule_type"], "recurring")
                self.assertLessEqual(tour["distance_km"], 30.0)
                self.assertTrue(tour["schedule_summary_de"])
                self.assertTrue(tour["schedule_summary_en"])
                self.assertIsInstance(tour["recurrence_weekdays"], list)
                self.assertIsInstance(tour["upcoming_dates"], list)


class TestMultiCityPluginRegistryAndSync(unittest.TestCase):
    def test_city_plugin_discovery_and_alias_lookup(self) -> None:
        plugins = list_cities()
        self.assertGreaterEqual(len(plugins), 1)
        self.assertIn("munich", list_city_slugs())

        plugin = get_city_plugin("München")
        self.assertIsInstance(plugin, CityPlugin)
        self.assertIs(plugin, MUNICH_PLUGIN)
        self.assertEqual(get_city_config("muenchen").slug, "munich")
        self.assertEqual(models_get_city_config("munich").center_name, "Marienplatz")
        self.assertIn("mvg_museum", plugin.adapters)
        self.assertIn("mvhs_tours", plugin.adapters)
        self.assertIn("80331", plugin.known_coordinates)

        with self.assertRaises(ValueError):
            get_city_plugin("atlantis")

    def test_queries_use_city_landmark_terms_without_munich_hardcoding(self) -> None:
        berlin = CityConfig(
            slug="berlin",
            name_de="Berlin",
            name_en="Berlin",
            center_name="Alexanderplatz",
            center_lat=52.5219,
            center_lon=13.4132,
            radius_km=30.0,
            surrounding_towns=("Potsdam", "Oranienburg", "Bernau"),
            landmark_terms=("BVG", "Berliner Wasserbetriebe", "Flughafen BER"),
        )
        queries = build_discovery_queries(berlin, date(2026, 12, 18), 90)
        joined = "\n".join(q.query for q in queries)
        self.assertIn("Berlin", joined)
        self.assertIn("BVG", joined)
        self.assertIn("Berliner Wasserbetriebe", joined)
        self.assertNotIn("Staatsoper", joined)
        self.assertNotIn("mvhs.de", joined)
        self.assertNotIn("München", joined)

    def test_cli_defaults_resolve_to_city_scoped_paths(self) -> None:
        defaults = default_city_paths("berlin")
        self.assertEqual(defaults["output"], Path("data/berlin/events.json"))
        self.assertEqual(defaults["report"], Path("data/berlin/report.md"))
        self.assertEqual(defaults["geocode_cache"], Path("data/berlin/geocode_cache.json"))
        self.assertEqual(defaults["llm_cache"], Path("data/berlin/llm_cache.json"))
        self.assertEqual(defaults["health_ledger"], Path("data/berlin/source_health.json"))
        self.assertEqual(defaults["health_status"], Path("data/berlin/health_status.json"))
        self.assertEqual(defaults["health_alert"], Path("data/berlin/health_alert.md"))

        args = _parse_args(["--city", "munich", "--output", "/tmp/custom.json"])
        resolved = resolve_cli_paths(args, "munich")
        self.assertEqual(resolved["output"], Path("/tmp/custom.json"))
        self.assertEqual(resolved["report"], Path("data/munich/report.md"))

    def test_sync_web_data_copies_per_city_files_and_generates_cities_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            data_dir = root / "data"
            web_data_dir = root / "web" / "data"
            (data_dir / "munich").mkdir(parents=True)
            (data_dir / "berlin").mkdir(parents=True)
            web_data_dir.mkdir(parents=True)
            # Legacy top-level file should be removed automatically.
            (web_data_dir / "events.json").write_text('{"events": []}', encoding="utf-8")

            munich_payload = {
                "schema_version": "1.2",
                "generated_at": "2026-12-18T20:00:00+00:00",
                "city": {
                    "slug": "munich",
                    "name_de": "München",
                    "name_en": "Munich",
                    "center_name": "Marienplatz",
                    "radius_km": 30.0,
                },
                "events": [{"id": "evt_1"}, {"id": "evt_2"}],
                "recurring_tours": [{"id": "tour_1"}],
            }
            berlin_payload = {
                "schema_version": "1.2",
                "generated_at": "2026-12-18T20:05:00+00:00",
                "city": {
                    "slug": "berlin",
                    "name_de": "Berlin",
                    "name_en": "Berlin",
                    "center_name": "Alexanderplatz",
                    "radius_km": 25.0,
                },
                "events": [{"id": "evt_b1"}],
                "recurring_tours": [],
            }
            (data_dir / "munich" / "events.json").write_text(
                json.dumps(munich_payload), encoding="utf-8"
            )
            (data_dir / "berlin" / "events.json").write_text(
                json.dumps(berlin_payload), encoding="utf-8"
            )

            manifest = sync_all_cities(data_dir=data_dir, web_data_dir=web_data_dir)
            self.assertFalse((web_data_dir / "events.json").exists())
            self.assertTrue((web_data_dir / "munich" / "events.json").exists())
            self.assertTrue((web_data_dir / "berlin" / "events.json").exists())
            self.assertTrue((web_data_dir / "cities.json").exists())

            self.assertEqual(manifest["default_city"], "munich")
            self.assertEqual([c["slug"] for c in manifest["cities"]], ["berlin", "munich"])
            munich_meta = next(c for c in manifest["cities"] if c["slug"] == "munich")
            self.assertEqual(munich_meta["dated_events_count"], 2)
            self.assertEqual(munich_meta["recurring_tours_count"], 1)
            self.assertEqual(munich_meta["data_path"], "./data/munich/events.json")
            self.assertNotIn("annual_anchors_path", munich_meta)
            self.assertNotIn("annual_anchor_count", munich_meta)

    def test_sync_web_data_copies_optional_annual_anchors_and_records_manifest_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            data_dir = root / "data"
            cities_dir = root / "cities"
            web_data_dir = root / "web" / "data"
            (data_dir / "munich").mkdir(parents=True)
            (data_dir / "berlin").mkdir(parents=True)
            (cities_dir / "munich").mkdir(parents=True)

            (data_dir / "munich" / "events.json").write_text(
                json.dumps(
                    {
                        "schema_version": "1.2",
                        "city": {"slug": "munich", "name_de": "München", "name_en": "Munich"},
                        "events": [{"id": "evt_1"}],
                        "recurring_tours": [],
                    }
                ),
                encoding="utf-8",
            )
            (data_dir / "berlin" / "events.json").write_text(
                json.dumps(
                    {
                        "schema_version": "1.2",
                        "city": {"slug": "berlin", "name_de": "Berlin", "name_en": "Berlin"},
                        "events": [],
                        "recurring_tours": [],
                    }
                ),
                encoding="utf-8",
            )
            (cities_dir / "munich" / "annual_anchors.json").write_text(
                json.dumps(
                    {
                        "schema_version": "1.0",
                        "city_slug": "munich",
                        "anchors": [
                            {
                                "id": "munich_denkmal",
                                "month": 9,
                                "title_en": "European Heritage Open Day",
                                "title_de": "Tag des offenen Denkmals",
                                "official_url": "https://www.muenchen.de/",
                            },
                            {
                                "id": "munich_garching",
                                "month": 10,
                                "title_en": "Garching Open Day",
                                "title_de": "Forschungscampus Garching",
                                "official_url": "https://forschungscampus-garching.de/",
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )

            manifest = sync_all_cities(
                data_dir=data_dir,
                web_data_dir=web_data_dir,
                cities_dir=cities_dir,
            )
            self.assertTrue((web_data_dir / "munich" / "annual_anchors.json").exists())
            self.assertFalse((web_data_dir / "berlin" / "annual_anchors.json").exists())

            munich_meta = next(c for c in manifest["cities"] if c["slug"] == "munich")
            berlin_meta = next(c for c in manifest["cities"] if c["slug"] == "berlin")
            self.assertEqual(
                munich_meta["annual_anchors_path"], "./data/munich/annual_anchors.json"
            )
            self.assertEqual(munich_meta["annual_anchor_count"], 2)
            self.assertNotIn("annual_anchors_path", berlin_meta)
            self.assertNotIn("annual_anchor_count", berlin_meta)


if __name__ == "__main__":
    unittest.main()
