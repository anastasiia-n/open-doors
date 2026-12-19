"""Unit tests for extraction, date parsing, JSON-LD, radius filtering, deduplication, and recurring tours."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import tempfile
import unittest

from cities.munich import MUNICH_CONFIG
from collector.extract import (
    clean_html_and_extract_jsonld,
    extract_event_from_candidate,
    extract_german_dates,
    extract_german_time_range,
    extract_recurring_tour_from_candidate,
)
from collector.models import RawCandidate, RecurringTour
from collector.verify import (
    CachedGeocoder,
    deduplicate_events,
    deduplicate_recurring_tours,
    haversine_km,
    validate_date_window,
    verify_events,
    verify_recurring_tours,
)
from tests.helpers import _make_event


class TestDateParsingAndContext(unittest.TestCase):
    def test_german_named_and_numeric_dates(self) -> None:
        text = "Tag der offenen Tür am Samstag, 30. Januar 2027 von 10:00 bis 16:00 Uhr."
        matches = extract_german_dates(text)
        self.assertTrue(matches)
        self.assertEqual(matches[0].start_date, date(2027, 1, 30))
        st, et = extract_german_time_range(text, matches[0].span)
        self.assertEqual((st, et), ("10:00", "16:00"))

    def test_german_multiday_range(self) -> None:
        text = "Tag der offenen Tür: 11. und 12. Juli 2026, jeweils von 11 bis 18 Uhr."
        matches = extract_german_dates(text)
        self.assertTrue(matches)
        self.assertEqual(matches[0].start_date, date(2026, 7, 11))
        self.assertEqual(matches[0].end_date, date(2026, 7, 12))
        st, et = extract_german_time_range(text, matches[0].span)
        self.assertEqual((st, et), ("11:00", "18:00"))

    def test_english_ampm_and_date(self) -> None:
        text = "TUM Open Campus Garching: 12 Mar 2027, 1:00 pm – 6:00 pm at Campus Garching."
        matches = extract_german_dates(text)
        self.assertTrue(matches)
        self.assertEqual(matches[0].start_date, date(2027, 3, 12))
        st, et = extract_german_time_range(text, matches[0].span)
        self.assertEqual((st, et), ("13:00", "18:00"))

    def test_context_prefers_event_date_over_deadline_and_relocation(self) -> None:
        text = (
            "Ab 1. Januar 2027 finden Sie die Geschäftsstelle am neuen Standort. "
            "Unser Tag der offenen Tür findet am Freitag, den 29.01.2027 von 15.00 – 17.00 Uhr statt. "
            "Einsendeschluss für Bewerbungen ist der 1. März 2027."
        )
        matches = extract_german_dates(text)
        self.assertTrue(matches)
        self.assertEqual(matches[0].start_date, date(2027, 1, 29))


class TestJSONLDExtraction(unittest.TestCase):
    def test_schema_org_event_jsonld(self) -> None:
        html_doc = """
        <!doctype html>
        <html>
        <head>
          <title>Feuerwache 4 München</title>
          <script type="application/ld+json">
          {
            "@context": "https://schema.org",
            "@type": "Event",
            "name": "Tag der offenen Tür – Feuerwache 4 Schwabing",
            "description": "Blick hinter die Kulissen der Münchner Berufsfeuerwehr mit Kinderprogramm.",
            "startDate": "2027-02-14T10:00:00+01:00",
            "endDate": "2027-02-14T17:00:00+01:00",
            "isAccessibleForFree": true,
            "location": {
              "@type": "Place",
              "name": "Feuerwache 4 Schwabing",
              "address": {
                "@type": "PostalAddress",
                "streetAddress": "Heßstraße 120",
                "postalCode": "80797",
                "addressLocality": "München"
              },
              "geo": {
                "@type": "GeoCoordinates",
                "latitude": 48.1558,
                "longitude": 11.5597
              }
            }
          }
          </script>
        </head>
        <body><h1>Tag der offenen Tür</h1></body>
        </html>
        """
        _, ld_events, html_title = clean_html_and_extract_jsonld(html_doc)
        self.assertEqual(len(ld_events), 1)
        self.assertEqual(html_title, "Feuerwache 4 München")

        cand = RawCandidate(
            url="https://stadt.muenchen.de/feuerwache-4-tdot",
            title="",
            raw_content=html_doc,
            content_type="html",
        )
        evt, rej = extract_event_from_candidate(cand, MUNICH_CONFIG, date(2026, 12, 18), 90)
        self.assertIsNone(rej)
        self.assertIsNotNone(evt)
        assert evt is not None
        self.assertEqual(evt.start_date, "2027-02-14")
        self.assertEqual(evt.start_time, "10:00")
        self.assertEqual(evt.end_time, "17:00")
        self.assertEqual(evt.venue_name, "Feuerwache 4 Schwabing")
        self.assertEqual(evt.city, "München")
        self.assertAlmostEqual(evt.lat or 0.0, 48.1558, places=4)
        self.assertIn("free_entry", evt.tags)
        self.assertIn("kid_friendly", evt.tags)
        self.assertIn("open_doors_classic", evt.categories)


class TestDateWindowAndStaleRejection(unittest.TestCase):
    def test_stale_past_year_rejected(self) -> None:
        from_d = date(2026, 12, 18)
        stale_cand = RawCandidate(
            url="https://www.hff-muenchen.de/de_DE/tag-der-offenen-tuer-26",
            title="Tag der offenen Tür an der HFF München am 17. Januar 2026",
            snippet="Programm zum Tag der offenen Tür am 17. Januar 2026 in München.",
        )
        evt, rej = extract_event_from_candidate(stale_cand, MUNICH_CONFIG, from_d, 90)
        self.assertIsNone(rej)
        assert evt is not None
        ok, reason, _ = validate_date_window(evt, from_d, 90)
        self.assertFalse(ok)
        self.assertEqual(reason, "past_event")

    def test_undated_tbd_page_rejected(self) -> None:
        cand = RawCandidate(
            url="https://www.dwd.de/DE/presse/willkommen/uebersicht_tdot.html",
            title="Deutscher Wetterdienst – Tag der offenen Tür",
            snippet="Der Tag der offenen Tür an der DWD-Niederlassung München, verschoben auf 2027!",
        )
        evt, rej = extract_event_from_candidate(cand, MUNICH_CONFIG, date(2026, 12, 18), 90)
        self.assertIsNone(evt)
        self.assertIsNotNone(rej)
        assert rej is not None
        self.assertEqual(rej.reason, "no_explicit_date")

    def test_horizon_boundary_inclusive_and_exclusive(self) -> None:
        from_d = date(2026, 12, 18)
        # 90 days ahead from 2026-12-18 is 2027-03-18
        ok_edge, _, _ = validate_date_window(_make_event(start_date="2027-03-18", end_date="2027-03-18"), from_d, 90)
        self.assertTrue(ok_edge)

        ok_over, reason_over, _ = validate_date_window(
            _make_event(start_date="2027-03-19", end_date="2027-03-19"), from_d, 90
        )
        self.assertFalse(ok_over)
        self.assertEqual(reason_over, "beyond_horizon")

    def test_url_slug_2026_updated_page_2027_accepted(self) -> None:
        cand = RawCandidate(
            url="https://ffw-muenchen.de/2025/12/09/tag-der-offenen-tuer-2026",
            title="Tag der offenen Tür 2027 – Freiwillige Feuerwehr München",
            snippet="Freiwillige Feuerwehr München Samstag, 30. Januar 2027 10:00 bis 16:00 Uhr Langfeldstr. 6, 80939 München",
        )
        evt, rej = extract_event_from_candidate(cand, MUNICH_CONFIG, date(2026, 12, 18), 90)
        self.assertIsNone(rej)
        assert evt is not None
        self.assertEqual(evt.start_date, "2027-01-30")
        ok, _, _ = validate_date_window(evt, date(2026, 12, 18), 90)
        self.assertTrue(ok)

    def test_locked_door_rejects_schools_kitas_and_applicant_fairs_but_keeps_research_labs(self) -> None:
        kita_cand = RawCandidate(
            url="https://example.org/kita-schatzkiste-tdot",
            title="Tag der offenen Tür – Integrationskindergarten Schatzkiste",
            snippet="Integrationskindergarten Schatzkiste lädt am 30. Januar 2027 ein, 80807 München.",
        )
        evt, rej = extract_event_from_candidate(kita_cand, MUNICH_CONFIG, date(2026, 12, 18), 90)
        self.assertIsNone(evt)
        self.assertIsNotNone(rej)
        assert rej is not None
        self.assertEqual(rej.reason, "school_or_kita_excluded")

        campustag_cand = RawCandidate(
            url="https://www.lmu.de/campustag",
            title="Campustag - LMU München",
            snippet="Der nächste LMU-Campustag für Studieninteressierte findet am 30. Januar 2027 statt. 80539 München.",
        )
        evt2, rej2 = extract_event_from_candidate(campustag_cand, MUNICH_CONFIG, date(2026, 12, 18), 90)
        self.assertIsNone(evt2)
        self.assertIsNotNone(rej2)
        assert rej2 is not None
        self.assertEqual(rej2.reason, "school_or_kita_excluded")

        bmc_cand = RawCandidate(
            url="https://www.med.lmu.de/bmc/tdot-2027",
            title="Tag der offenen Tür 2027 – Biomedizinisches Centrum (BMC) der LMU München",
            snippet="Tag der offenen Tür am 20. Februar 2027 von 10:00 bis 16:00 Uhr. Großhaderner Str. 9, 82152 Planegg-Martinsried.",
        )
        evt3, rej3 = extract_event_from_candidate(bmc_cand, MUNICH_CONFIG, date(2026, 12, 18), 90)
        self.assertIsNone(rej3)
        self.assertIsNotNone(evt3)
        assert evt3 is not None
        self.assertEqual(evt3.sector, "science_research")


class TestHaversineAndRadiusFiltering(unittest.TestCase):
    def test_haversine_metric_distances(self) -> None:
        # Marienplatz -> Garching (~15.5 km)
        d_garching = haversine_km(48.1372, 11.5756, 48.2626, 11.6680)
        self.assertGreater(d_garching, 14.0)
        self.assertLess(d_garching, 17.0)

        # Marienplatz -> Augsburg (~56.6 km > 30 km)
        d_augsburg = haversine_km(48.1372, 11.5756, 48.3705, 10.8978)
        self.assertGreater(d_augsburg, 50.0)

    def test_30km_radius_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            geocoder = CachedGeocoder(Path(tmpdir) / "cache.json", allow_network=False)
            in_range = _make_event(
                venue_name="DLR Oberpfaffenhofen",
                address="82234 Weßling",
                city="Oberpfaffenhofen",
                lat=None,
                lon=None,
                distance_km=None,
            )
            out_of_range = _make_event(
                id="evt_far",
                venue_name="Campus Burghausen",
                address="84489 Burghausen",
                city="Burghausen",
                lat=None,
                lon=None,
                distance_km=None,
                primary_source_url="https://example.de/burghausen",
                source_urls=["https://example.de/burghausen"],
            )
            verified, rejected = verify_events(
                [in_range, out_of_range],
                city_config=MUNICH_CONFIG,
                from_date=date(2026, 12, 18),
                horizon_days=90,
                geocoder=geocoder,
            )
            self.assertEqual(len(verified), 1)
            self.assertEqual(verified[0].city, "Oberpfaffenhofen")
            self.assertLessEqual(verified[0].distance_km or 999.0, 30.0)
            self.assertEqual(len(rejected), 1)
            self.assertEqual(rejected[0].reason, "outside_radius")


class TestDeduplication(unittest.TestCase):
    def test_merges_official_and_aggregator_preserving_urls(self) -> None:
        agg_evt = _make_event(
            id="evt_agg",
            title_de="BMC Tag der offenen Tür 2027",
            venue_name="Biomedizinisches Centrum (BMC) der LMU München",
            primary_source_url="https://campusmartinsried.de/bmc-tag-der-offenen-tuer-2027",
            source_urls=["https://campusmartinsried.de/bmc-tag-der-offenen-tuer-2027"],
            tags=["kid_friendly"],
        )
        official_evt = _make_event(
            id="evt_official",
            title_de="Tag der offenen Tür 2027 - Biomedizinisches Centrum",
            venue_name="Biomedizinisches Centrum (BMC)",
            primary_source_url="https://www.med.lmu.de/bmc/de/news/tag-der-offenen-tuer-2027.html",
            source_urls=["https://www.med.lmu.de/bmc/de/news/tag-der-offenen-tuer-2027.html"],
            tags=["free_entry"],
        )
        deduped = deduplicate_events([agg_evt, official_evt])
        self.assertEqual(len(deduped), 1)
        merged = deduped[0]
        self.assertEqual(
            merged.primary_source_url,
            "https://www.med.lmu.de/bmc/de/news/tag-der-offenen-tuer-2027.html",
        )
        self.assertEqual(len(merged.source_urls), 2)
        self.assertIn("free_entry", merged.tags)
        self.assertIn("kid_friendly", merged.tags)


class TestRecurringToursBucket(unittest.TestCase):
    def test_extracts_active_factory_and_water_plant_tours(self) -> None:
        bmw_cand = RawCandidate(
            url="https://www.bmw-welt.com/de/experience/guided-tours.html",
            title="BMW Group Werk München – Werksführung",
            snippet="Werksführung durch das BMW Group Werk München ab Am Olympiapark 1, 80809 München. Online-Ticketshop.",
            schedule_hint="recurring",
            sector_hint="factory_industry",
        )
        tour, rej = extract_recurring_tour_from_candidate(bmw_cand, MUNICH_CONFIG)
        self.assertIsNone(rej)
        assert tour is not None
        self.assertEqual(tour.sector, "factory_industry")
        self.assertEqual(tour.booking_mode, "online_booking")
        self.assertEqual(tour.schedule_type, "recurring")

        mse_cand = RawCandidate(
            url="https://stadt.muenchen.de/infos/veranstaltungstermine-mse.html",
            title="Münchner Stadtentwässerung – Führungen Klärwerk Gut Großlappen",
            snippet="Gruppenführungen durch das Klärwerk Gut Großlappen, Freisinger Landstraße 187, 80939 München via MVHS mit vorheriger Anmeldung.",
            schedule_hint="both",
            sector_hint="water_energy_infra",
        )
        mse_tour, mse_rej = extract_recurring_tour_from_candidate(mse_cand, MUNICH_CONFIG)
        self.assertIsNone(mse_rej)
        assert mse_tour is not None
        self.assertEqual(mse_tour.sector, "water_energy_infra")
        self.assertEqual(mse_tour.booking_mode, "group_request")

    def test_rejects_no_public_tours_and_tbd_oneoff_events(self) -> None:
        mhkw = RawCandidate(
            url="https://www.awm-muenchen.de/mhkw-nord",
            title="Müllheizkraftwerk München Nord",
            snippet="Aus Sicherheitsgründen werden keine öffentlichen Führungen angeboten.",
            schedule_hint="recurring",
        )
        tour, rej = extract_recurring_tour_from_candidate(mhkw, MUNICH_CONFIG)
        self.assertIsNone(tour)
        assert rej is not None
        self.assertEqual(rej.reason, "no_public_tours")

        dwd_tbd = RawCandidate(
            url="https://www.dwd.de/tdot",
            title="Deutscher Wetterdienst – Tag der offenen Tür",
            snippet="Der Tag der offenen Tür an der DWD-Niederlassung München, verschoben auf 2027!",
        )
        t2, rej2 = extract_recurring_tour_from_candidate(dwd_tbd, MUNICH_CONFIG)
        self.assertIsNone(t2)
        assert rej2 is not None
        self.assertEqual(rej2.reason, "no_explicit_date")

        tum_annual = RawCandidate(
            url="https://www.tum.de/aktuelles/veranstaltungen/details/tum-open-campus-garching-2027",
            title="TUM Open Campus Garching 2027",
            snippet="Im März 2027 öffnen die Campus ihre Türen. Nehmen Sie an einer Campusführung teil.",
        )
        t3, rej3 = extract_recurring_tour_from_candidate(tum_annual, MUNICH_CONFIG)
        self.assertIsNone(t3)
        assert rej3 is not None
        self.assertEqual(rej3.reason, "not_recurring_tour")

    def test_recurring_tour_radius_filter_and_deduplication(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            geocoder = CachedGeocoder(Path(tmpdir) / "cache.json", allow_network=False)
            in_a = RecurringTour(
                id="tour_1",
                title_de="Giesinger Bräu – Brauereiführung Werk 2",
                title_en="Giesinger Bräu – Brewery Tour Werk 2",
                summary_de="Brauereiführung im Werk 2.",
                summary_en="Brewery tour at Werk 2.",
                schedule_summary_de="Regelmäßig online buchbar",
                schedule_summary_en="Regular online booking",
                booking_mode="online_booking",
                price_info="~35 €",
                sector="brewery_food",
                venue_name="Giesinger Bräu – Werk 2",
                address="Detmoldstraße 40, 80935 München",
                city="München",
                lat=None,
                lon=None,
                distance_km=None,
                categories=["behind_the_scenes_tour"],
                tags=["registration_required"],
                primary_source_url="https://www.giesinger-braeu.de/brauereifuehrungen/",
                source_urls=["https://www.giesinger-braeu.de/brauereifuehrungen/"],
                confidence_score=0.9,
                last_checked_at="2026-12-18T19:00:00+00:00",
            )
            in_b = RecurringTour(
                id="tour_2",
                title_de="Giesinger Bräu Brauereiführung",
                title_en="Giesinger Bräu Brewery Tour",
                summary_de="Führung durch Sudhaus und Abfüllung.",
                summary_en="Tour of brewhouse and bottling.",
                schedule_summary_de="Online buchbar",
                schedule_summary_en="Online booking",
                booking_mode="online_booking",
                price_info="~35 €",
                sector="brewery_food",
                venue_name="Giesinger Bräu",
                address="Detmoldstraße 40, 80935 München",
                city="München",
                lat=None,
                lon=None,
                distance_km=None,
                categories=["behind_the_scenes_tour"],
                tags=["registration_required"],
                primary_source_url="https://www.in-muenchen.de/locations/giesinger-braeu.html",
                source_urls=["https://www.in-muenchen.de/locations/giesinger-braeu.html"],
                confidence_score=0.8,
                last_checked_at="2026-12-18T19:00:00+00:00",
            )
            too_far = RecurringTour(
                id="tour_3",
                title_de="Bayerische Staatsbrauerei Weihenstephan – Brauereiführung",
                title_en="Bavarian State Brewery Weihenstephan – Brewery Tour",
                summary_de="Brauereiführung in Freising.",
                summary_en="Brewery tour in Freising.",
                schedule_summary_de="Online buchbar",
                schedule_summary_en="Online booking",
                booking_mode="online_booking",
                price_info="Paid",
                sector="brewery_food",
                venue_name="Bayerische Staatsbrauerei Weihenstephan",
                address="85354 Freising",
                city="Freising",
                lat=None,
                lon=None,
                distance_km=None,
                categories=["behind_the_scenes_tour"],
                tags=["registration_required"],
                primary_source_url="https://www.weihenstephaner.de/brauereifuehrung",
                source_urls=["https://www.weihenstephaner.de/brauereifuehrung"],
                confidence_score=0.9,
                last_checked_at="2026-12-18T19:00:00+00:00",
            )
            verified, rejected = verify_recurring_tours([in_b, in_a, too_far], MUNICH_CONFIG, geocoder)
            self.assertEqual(len(verified), 1)
            self.assertEqual(verified[0].primary_source_url, "https://www.giesinger-braeu.de/brauereifuehrungen/")
            self.assertEqual(len(verified[0].source_urls), 2)
            self.assertLessEqual(verified[0].distance_km or 999.0, 30.0)
            self.assertEqual(len(rejected), 1)
            self.assertEqual(rejected[0].reason, "outside_radius")

            # Direct deduplicator smoke check
            self.assertEqual(len(deduplicate_recurring_tours([in_a, in_b])), 1)


if __name__ == "__main__":
    unittest.main()
