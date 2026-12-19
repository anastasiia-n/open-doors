"""Unit tests for city adapters, tour linking, Locked-Door policy filters, and scraper regressions."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import tempfile
import unittest

from cities.munich import (
    CITY_PLUGIN as MUNICH_PLUGIN,
    MUNICH_CONFIG,
    parse_domagk_ateliers_events,
    parse_gasteig_hp8_tours,
    parse_landtag_abendfuehrungen,
    parse_mvg_museum_opening_dates,
    parse_mvhs_tour_listings,
    parse_residenztheater_tours,
)
from collector.adapters import link_events_to_recurring_tours
from collector.extract import (
    extract_event_from_candidate,
    extract_german_dates,
    extract_recurring_tour_from_candidate,
)
from collector.models import RawCandidate, RecurringTour
from collector.queries import build_discovery_queries
from collector.search import extract_hub_child_urls
from collector.verify import (
    CachedGeocoder,
    _source_authority_rank,
    validate_date_window,
)
from tests.helpers import _make_event


class TestConcreteAdaptersAndLinking(unittest.TestCase):
    def test_mvg_museum_multi_date_html_parser(self) -> None:
        html_doc = """
        <html><body>
        <h1>MVG Museum Öffnungstage</h1>
        <p>Jeweils von 11:00 bis 17:00 Uhr geöffnet:</p>
        <ul>
          <li>Sonntag, 10. Januar 2027</li>
          <li>Sonntag, 24. Januar 2027 – mit Modellbahnbörse</li>
          <li>Sonntag, 14. Februar 2027</li>
        </ul>
        </body></html>
        """
        events = parse_mvg_museum_opening_dates(
            html_doc,
            source_url="https://www.mvg.de/ueber/mvg-museum.html",
            city_config=MUNICH_CONFIG,
        )
        self.assertEqual([e.start_date for e in events], ["2027-01-10", "2027-01-24", "2027-02-14"])
        self.assertEqual(events[0].start_time, "11:00")
        self.assertEqual(events[0].end_time, "17:00")
        self.assertEqual(events[0].source_kind, "recurring_instance")
        self.assertEqual(events[0].sector, "aviation_transit")
        self.assertIn("Modellbahnbörse", events[1].title_de)
        self.assertIn("Model Railway Market", events[1].title_en)

    def test_mvhs_multi_course_parser_and_tour_linking(self) -> None:
        mvhs_md = """## HaidBräu – Führung durch die inklusive AWO-Brauerei (Fröttmaning)
Termin: Donnerstag, 21.01.2027, 18:00 bis 20:00 Uhr. Kursnummer: X122445. 80939 München.

---

## Strom und Wärme aus der Tiefe – Führung durch das SWM Geothermie-Heizkraftwerk Sauerlach
Führung im Auftrag der Stadtwerke München (SWM). Gebühr: 10,00 €.
Termin: Mittwoch, 03.03.2027, ab 16:30 Uhr. Kursnummer: X324508. 82054 Sauerlach."""

        events = parse_mvhs_tour_listings(
            mvhs_md,
            source_url="https://www.mvhs.de/kurse/muenchen-entdecken/hinter-den-kulissen",
            city_config=MUNICH_CONFIG,
        )
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0].start_date, "2027-01-21")
        self.assertEqual(events[0].start_time, "18:00")
        self.assertEqual(events[0].end_time, "20:00")
        self.assertEqual(events[0].sector, "brewery_food")
        self.assertEqual(events[0].source_kind, "recurring_instance")
        self.assertIn("registration_required", events[0].tags)
        self.assertIn("kurs=X122445", events[0].primary_source_url)

        self.assertEqual(events[1].start_date, "2027-03-03")
        self.assertEqual(events[1].start_time, "16:30")
        self.assertEqual(events[1].city, "Sauerlach")
        self.assertEqual(events[1].sector, "water_energy_infra")

        swm_tour = RecurringTour(
            id="tour_swm_001",
            title_de="Stadtwerke München (SWM) – Besichtigungen Isarwerk 2 & Geothermie Freiham",
            title_en="SWM Guided Visits",
            summary_de="SWM Energieanlagen",
            summary_en="SWM energy plants",
            schedule_summary_de="Auf Anfrage",
            schedule_summary_en="On request",
            booking_mode="group_request",
            price_info="Free",
            sector="water_energy_infra",
            venue_name="SWM Energieanlagen",
            address="81379 München",
            city="München",
            lat=48.0977,
            lon=11.5438,
            distance_km=4.6,
            categories=["behind_the_scenes_tour"],
            tags=["registration_required", "free_entry"],
            primary_source_url="https://www.swm.de/unternehmen/engagements/schulen-jugend",
            source_urls=["https://www.swm.de/unternehmen/engagements/schulen-jugend"],
            confidence_score=0.9,
            last_checked_at="2026-12-18T19:00:00+00:00",
            recurrence_weekdays=[],
            upcoming_dates=[],
        )
        link_events_to_recurring_tours(events, [swm_tour])
        self.assertIsNone(events[0].parent_tour_id)
        self.assertEqual(events[1].parent_tour_id, "tour_swm_001")
        self.assertEqual(swm_tour.upcoming_dates, ["2027-03-03"])

    def test_recurrence_weekdays_inference(self) -> None:
        bmw_cand = RawCandidate(
            url="https://www.bmw-welt.com/de/experience/guided-tours.html",
            title="BMW Group Werk München – Werksführung",
            snippet="Werksführung Mo–Fr, ca. 120 Minuten, Am Olympiapark 1, 80809 München. Online-Ticketshop.",
            schedule_hint="recurring",
            sector_hint="factory_industry",
        )
        tour, rej = extract_recurring_tour_from_candidate(bmw_cand, MUNICH_CONFIG)
        self.assertIsNone(rej)
        assert tour is not None
        self.assertEqual(tour.recurrence_weekdays, [0, 1, 2, 3, 4])


class TestScraperQualityRegressions(unittest.TestCase):
    def test_summary_cleaning_no_duplication_no_truncation_no_svg(self) -> None:
        cand = RawCandidate(
            url="https://www.med.lmu.de/bmc/de/news/tdot-2027.html",
            title="BMC Tag der offenen Tür 2027",
            snippet=(
                "Zum Inhalt springen '/%3E%3C/svg%3E) ### BMC Tag der offenen Tür 2027 "
                "**Das Biomedizinische Centrum (BMC) der LMU München öffnet am 20. Februar 2027 "
                "seine Türen für Einblicke inkl. Führungen (z. B. Labore u. a. Mikroskopie) in Martinsried.**"
            ),
            raw_content="",
        )
        evt, rej = extract_event_from_candidate(cand, MUNICH_CONFIG, date(2026, 12, 18), 90)
        self.assertIsNone(rej)
        assert evt is not None
        self.assertEqual(evt.start_date, "2027-02-20")
        self.assertNotIn("%3C/svg", evt.summary_de)
        self.assertNotIn("###", evt.summary_de)
        self.assertNotIn("Zum Inhalt springen", evt.summary_de)
        self.assertIn("20. Februar 2027", evt.summary_de)
        self.assertIn("z. B. Labore u. a. Mikroskopie", evt.summary_de)
        # Ensure summary sentence is not duplicated when raw_content is empty.
        self.assertEqual(evt.summary_de.count("Biomedizinische Centrum"), 1)

    def test_volkshochschule_not_tagged_as_school_and_soft_404_rejected(self) -> None:
        vhs_tour = RawCandidate(
            url="https://stadt.muenchen.de/infos/abwasserentsorgung-muenchen.html",
            title="Klärwerk Gut Großlappen – Führungen",
            snippet=(
                "Gruppenführungen im Klärwerk Gut Großlappen, Freisinger Landstraße 187, 80939 München "
                "über die Münchner Volkshochschule (MVHS). Auch am Tag des offenen Denkmals."
            ),
            schedule_hint="both",
            sector_hint="water_energy_infra",
        )
        tour, rej = extract_recurring_tour_from_candidate(vhs_tour, MUNICH_CONFIG)
        self.assertIsNone(rej)
        assert tour is not None
        self.assertNotIn("school_uni_info_day", tour.categories)
        self.assertNotIn("city_wide_open_event", tour.categories)

        soft_404 = RawCandidate(
            url="https://stadt.muenchen.de/infos/veranstaltungstermine-mse.html",
            title="Münchner Stadtentwässerung",
            raw_content="<html><head><title>Seite nicht gefunden</title></head><body><h1>Seite nicht gefunden</h1><h2>404 - Error</h2></body></html>",
            schedule_hint="both",
        )
        tour2, rej2 = extract_recurring_tour_from_candidate(soft_404, MUNICH_CONFIG)
        self.assertIsNone(tour2)
        assert rej2 is not None
        self.assertEqual(rej2.reason, "soft_404")

    def test_mvhs_html_course_card_parser_and_external_city_filter(self) -> None:
        sample_html = """
        <html><body>
          <div class="card-list-item-wrap rounded-0 course-item">
            <a class="card-list-item" href="/kurse/standort-muenchen/korncraft-460-C-X122448">
              <div class="course-title">Korncraft<span class="course-subtitle">Die kleinste Brauerei Münchens</span></div>
              <div class="course-list-item-date">Do. 04.02.2027</div>
              <div class="course-list-item-dates">18:00 Uhr, 1 Termin</div>
              <div class="course-list-item-location">Feldmoching</div>
            </a>
            <span class="course-content">Der Brauer gewährt Einblick in seine Brauwerkstatt bei einer Führung.</span>
            <div class="course-id">Kursnummer X122448</div>
            <div class="list-group-item"><strong>Veranstaltungstyp:</strong> Führung</div>
            <div class="list-group-item"><strong>Gebühr:</strong> 11,00 €</div>
          </div>
          <div class="card-list-item-wrap rounded-0 course-item">
            <a class="card-list-item" href="/kurse/orte/zukunftsmuseum-460-C-X316167">
              <div class="course-title">Besuch im Zukunftsmuseum Nürnberg mit Führung</div>
              <div class="course-list-item-date">Fr. 29.01.2027</div>
              <div class="course-list-item-dates">09:00 Uhr, 1 Termin</div>
              <div class="course-list-item-location">München</div>
            </a>
            <span class="course-content">Tagesausflug mit Führung nach Nürnberg.</span>
            <div class="list-group-item"><strong>Veranstaltungstyp:</strong> Führung</div>
          </div>
          <div class="card-list-item-wrap rounded-0 course-item">
            <a class="card-list-item" href="/kurse/standort/ausstellung-460-C-W123113">
              <div class="course-title">Ausstellung: Foto-Projekt</div>
              <div class="course-list-item-date">Sa. 16.01.2027</div>
            </a>
            <span class="course-content">Ausstellung im Foyer.</span>
            <div class="list-group-item"><strong>Veranstaltungstyp:</strong> Ausstellung</div>
          </div>
        </body></html>
        """
        events = parse_mvhs_tour_listings(
            sample_html,
            source_url="https://www.mvhs.de/kurse/muenchen-umgebung-entdecken/standort-muenchen-hinter-den-kulissen-460-CAT-KAT21591",
            city_config=MUNICH_CONFIG,
        )
        self.assertEqual(len(events), 2)
        korncraft = next(e for e in events if "Korncraft" in e.title_de)
        self.assertEqual(
            korncraft.primary_source_url,
            "https://www.mvhs.de/kurse/standort-muenchen/korncraft-460-C-X122448",
        )
        self.assertNotIn("?kurs=", korncraft.primary_source_url)
        self.assertNotIn("##", korncraft.summary_de)
        self.assertEqual(korncraft.start_time, "18:00")
        nuernberg = next(e for e in events if "Nürnberg" in e.title_de)
        self.assertEqual(nuernberg.city, "Nürnberg")

    def test_mvg_parser_ignores_historical_dates_and_hub_discovers_child_links(self) -> None:
        mvg_html = """
        <html><body>
          <p>Am 9. April 2003 beauftragte der Stadtrat die SWM, das Museum zu bauen.</p>
          <p>Am 23. Oktober 2007 wurde das MVG Museum offiziell eingeweiht.</p>
          <ul>
            <li>Sonntag, 10. Januar 2027</li>
            <li>Ostersonntag, 28. März 2027</li>
          </ul>
        </body></html>
        """
        evts = parse_mvg_museum_opening_dates(
            mvg_html,
            source_url="https://www.mvg.de/ueber-die-mvg/mvg-museum.html",
            city_config=MUNICH_CONFIG,
        )
        self.assertEqual([e.start_date for e in evts], ["2027-01-10", "2027-03-28"])

        hub_html = """
        <html><body>
          <a href="veranstaltung/tag-der-offenen-tuer-2027-08514924.html">Tag der offenen Tür 2027</a>
          <a href="/impressum">Impressum</a>
          <a href="https://external.example.org/tag-der-offenen-tuer">External</a>
        </body></html>
        """
        child_urls = extract_hub_child_urls(
            "https://www.med.lmu.de/bmc/de/news/aktuelles/veranstaltungsuebersicht/",
            hub_html,
        )
        self.assertEqual(
            child_urls,
            ["https://www.med.lmu.de/bmc/de/news/aktuelles/veranstaltungsuebersicht/veranstaltung/tag-der-offenen-tuer-2027-08514924.html"],
        )

    def test_geocoder_skips_bare_domains_and_prefers_venue_over_plz_and_ranks_urls(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            geocoder = CachedGeocoder(
                Path(tmpdir) / "cache.json",
                allow_network=False,
                known_coordinates=MUNICH_PLUGIN.known_coordinates,
            )
            # Bare domain "th-rosenheim.de" must NOT hijack "Burghausen" -> Rosenheim!
            coords_bh = geocoder.geocode("th-rosenheim.de", None, "Burghausen")
            self.assertEqual(coords_bh, (48.1667, 12.8333))
            # Specific venue "Isarwerk 2" must beat coarse PLZ "81379"
            coords_isar = geocoder.geocode("Laufwasserkraftwerk Isarwerk 2", "81379 München", "München")
            self.assertEqual(coords_isar, (48.0977, 11.5438))

        self.assertGreater(
            _source_authority_rank("https://www.hff-muenchen.de/de_DE/bewerbung"),
            _source_authority_rank("https://www.hff-muenchen.de/de_DE/suche"),
        )


class TestLockedDoorFilteringAndNewAdapters(unittest.TestCase):
    def test_munich_sources_and_queries_enforce_locked_door_test(self) -> None:
        urls = [s.url for s in MUNICH_CONFIG.direct_sources]
        for removed in (
            "rausgegangen.de",
            "hff-muenchen.de/de_DE/bewerbung",
            "lmu.de/campustag",
            "tum-open-campus",
        ):
            self.assertFalse(any(removed in u for u in urls), f"Removed source still present: {removed}")

        queries = build_discovery_queries(MUNICH_CONFIG, date(2026, 12, 19), 90)
        labels = {q.label for q in queries}
        self.assertNotIn("school_kita_open_days", labels)
        self.assertNotIn("university_open_campus", labels)
        self.assertTrue(
            {"construction_ephemeral_infra", "architecture_archives_craft", "utilities_science_backstage"}
            <= labels
        )
        joined = "\n".join(q.query for q in queries)
        self.assertNotIn("Gymnasium", joined)
        self.assertNotIn("Studieninfotag", joined)
        self.assertIn("Baustellenführung", joined)
        self.assertIn("Architektouren", joined)
        self.assertIn("Betriebsbesichtigung", joined)

    def test_mvhs_locked_door_filter_rejects_self_promo_and_keeps_real_backstage(self) -> None:
        sample_html = """
        <html><body>
          <div class="course-item">
            <a class="card-list-item" href="/kurse/standort/mvhs-freiham-460-C-X125524">
              <div class="course-title">Hinter den Kulissen: die Münchner Volkshochschule in Freiham</div>
              <div class="course-list-item-date">Do. 28.01.2027</div>
              <div class="course-list-item-dates">12:00 Uhr</div>
            </a>
            <span class="course-content">Führung durch die MVHS-Unterrichtsräume.</span>
          </div>
          <div class="course-item">
            <a class="card-list-item" href="/kurse/standort/mvhs-norden-460-C-X122750">
              <div class="course-title">kurz&amp;gut: Die MVHS im Norden stellt sich vor</div>
              <div class="course-list-item-date">Do. 25.02.2027</div>
            </a>
            <span class="course-content">Info-Tour durch das Stadtteilzentrum.</span>
          </div>
          <div class="course-item">
            <a class="card-list-item" href="/kurse/standort/fokus-ruhestand-460-C-X124550">
              <div class="course-title">Engagement in einer Tour – Fokus Ruhestand</div>
              <div class="course-list-item-date">Fr. 29.01.2027</div>
            </a>
            <span class="course-content">Info-Tour für Ehrenamt im Ruhestand.</span>
          </div>
          <div class="course-item">
            <a class="card-list-item" href="/kurse/standort/hospizidee-460-C-X123750">
              <div class="course-title">Das Christophorus-Haus in München - die Umsetzung der Hospizidee</div>
              <div class="course-list-item-date">Mi. 03.02.2027</div>
            </a>
            <span class="course-content">Einblick in die Hospizarbeit.</span>
          </div>
          <div class="course-item">
            <a class="card-list-item" href="/kurse/standort/st-martin-460-C-X123116">
              <div class="course-title">Zurück im Herzen von Obergiesing: Das St.-Martin-Spital öffnet wieder seine Türen</div>
              <div class="course-list-item-date">Di. 12.01.2027</div>
            </a>
            <span class="course-content">Die MVHS kehrt zurück ins St.-Martin-Spital.</span>
          </div>
          <div class="course-item">
            <a class="card-list-item" href="/kurse/standort/sozialbuergerhaus-460-C-X124759">
              <div class="course-title">Anlaufstelle in schwierigen Lebenslagen<span class="course-subtitle">Besuch im Sozialbürgerhaus Süd</span></div>
              <div class="course-list-item-date">Do. 18.02.2027</div>
            </a>
            <span class="course-content">Besuch im Sozialbürgerhaus Süd.</span>
          </div>
          <div class="course-item">
            <a class="card-list-item" href="/kurse/orte/maxlab-460-C-X316182">
              <div class="course-title">Selber experimentieren im MaxLab</div>
              <div class="course-list-item-date">Do. 18.02.2027</div>
              <div class="course-list-item-dates">16:00 Uhr</div>
            </a>
            <span class="course-content">Experimentieren im Schüler- und Besucherlabor am MPI Martinsried.</span>
          </div>
          <div class="course-item">
            <a class="card-list-item" href="/kurse/standort/tum-archiv-460-C-X121852">
              <div class="course-title">Das TUM Archiv – Eine Führung durch die Bestände</div>
              <div class="course-list-item-date">Mi. 24.02.2027</div>
              <div class="course-list-item-dates">16:30 Uhr</div>
            </a>
            <span class="course-content">Führung durch das historische TUM Archiv.</span>
          </div>
          <div class="course-item">
            <a class="card-list-item" href="/kurse/standort/rex-kino-460-C-X125725">
              <div class="course-title">Kino hinter den Kulissen - Führung durch das Rex-Kino in Laim</div>
              <div class="course-list-item-date">Sa. 20.02.2027</div>
              <div class="course-list-item-dates">10:00 Uhr</div>
            </a>
            <span class="course-content">Führung in den Vorführraum des Rex-Kinos.</span>
          </div>
          <div class="course-item">
            <a class="card-list-item" href="/kurse/standort/korncraft-460-C-X122448">
              <div class="course-title">Korncraft<span class="course-subtitle">Die wahrscheinlich kleinste Brauerei Münchens</span></div>
              <div class="course-list-item-date">Do. 04.02.2027</div>
              <div class="course-list-item-dates">18:00 Uhr</div>
            </a>
            <span class="course-content">Führung durch die Mikrobrauerei.</span>
          </div>
        </body></html>
        """
        events = parse_mvhs_tour_listings(
            sample_html,
            source_url="https://www.mvhs.de/kurse/muenchen-umgebung-entdecken/standort-muenchen-hinter-den-kulissen-460-CAT-KAT21591",
            city_config=MUNICH_CONFIG,
        )
        titles = [e.title_de for e in events]
        self.assertEqual(len(events), 4)
        self.assertTrue(any("MaxLab" in t for t in titles))
        self.assertTrue(any("TUM Archiv" in t for t in titles))
        self.assertTrue(any("Rex-Kino" in t for t in titles))
        self.assertTrue(any("Korncraft" in t for t in titles))
        for banned in ("Freiham", "Norden", "Ruhestand", "Hospizidee", "St.-Martin-Spital", "Sozialbürgerhaus"):
            self.assertFalse(any(banned in t for t in titles), f"Banned MVHS item leaked: {banned}")

    def test_landtag_residenztheater_gasteig_and_domagk_adapters(self) -> None:
        landtag_html = """
        <html><body>
          <h1>Abendführungen</h1>
          <p>Die nächsten Termine für 2027 finden statt am:</p>
          <p>13.01.2027</p><p>17:30 - 19:00 Uhr</p>
          <p>02.03.2027</p><p>17:30 - 19:00 Uhr</p>
        </body></html>
        """
        lt_events = parse_landtag_abendfuehrungen(
            landtag_html,
            "https://www.bayern.landtag.de/besuch-im-landtag/abendfuehrungen/",
            MUNICH_CONFIG,
        )
        self.assertEqual([e.start_date for e in lt_events], ["2027-01-13", "2027-03-02"])
        self.assertEqual(lt_events[0].sector, "emergency_civic")
        self.assertEqual(lt_events[0].start_time, "17:30")
        self.assertIn("free_entry", lt_events[0].tags)

        resi_html = """
        <html><body>
          <div itemid="https://www.residenztheater.de/stuecke/detail/theaterfuehrung#2027-01-30-54000">
            <meta itemprop="startDate" content="2027-01-30" />
          </div>
          <div itemid="https://www.residenztheater.de/stuecke/detail/theaterfuehrung#2027-02-06-54000">
            <meta itemprop="startDate" content="2027-02-06" />
          </div>
        </body></html>
        """
        resi_events = parse_residenztheater_tours(
            resi_html,
            "https://www.residenztheater.de/stuecke/detail/theaterfuehrung",
            MUNICH_CONFIG,
        )
        self.assertEqual([e.start_date for e in resi_events], ["2027-01-30", "2027-02-06"])
        self.assertEqual((resi_events[0].start_time, resi_events[0].end_time), ("15:00", "16:20"))
        self.assertEqual(resi_events[0].sector, "media_culture")

        gasteig_html = """
        <html><body>
          <h2>Aktuelle Führungstermine</h2>
          <div>Feierabend-Führung durch den Gasteig HP8</div>
          <div>Mo, 18. Januar 2027 um 18:00 Uhr</div>
          <div>Wissen</div><div>Führung</div>
          <div>Wir schauen hinter die Bühne – Führung</div>
          <div>Der Gasteig brummt!</div>
          <div>Fr, 12. März 2027 um 09:30 Uhr</div>
          <div>Gratis</div><div>Kinder &amp; Jugend</div>
        </body></html>
        """
        gasteig_events = parse_gasteig_hp8_tours(
            gasteig_html,
            "https://www.gasteig.de/fuehrungen-durch-den-gasteig-hp8/",
            MUNICH_CONFIG,
        )
        self.assertEqual([e.start_date for e in gasteig_events], ["2027-01-18", "2027-03-12"])
        self.assertIn("After-Work Behind-the-Scenes Tour", gasteig_events[0].title_en)
        self.assertIn("free_entry", gasteig_events[1].tags)
        self.assertIn("kid_friendly", gasteig_events[1].tags)

        domagk_html = """
        <html><body>
          <p>Kunstsonntag mit Führungen und Gespräch // 20.12.2026</p>
          <p>Unrelated Concert // 22.12.2026</p>
        </body></html>
        """
        domagk_events = parse_domagk_ateliers_events(
            domagk_html,
            "https://www.domagkateliers.com/veranstaltung-uebersicht",
            MUNICH_CONFIG,
        )
        self.assertEqual([e.start_date for e in domagk_events], ["2026-12-20"])
        self.assertEqual(domagk_events[0].venue_name, "DomagkAteliers (Halle 50)")

    def test_rejects_long_running_exhibitions_and_news_rss_recurring_tours(self) -> None:
        long_exhibit = _make_event(start_date="2026-05-21", end_date="2027-05-21")
        ok, reason, _ = validate_date_window(long_exhibit, date(2026, 12, 19), 90)
        self.assertFalse(ok)
        self.assertEqual(reason, "long_running_exhibition")

        news_cand = RawCandidate(
            url="https://news.google.com/rss/articles/CBMiTest123",
            title="MAN Werksführung in München",
            snippet="Regelmäßige Werksführung im Werk München.",
            provider="google_news_rss",
        )
        tour, rej = extract_recurring_tour_from_candidate(news_cand, MUNICH_CONFIG)
        self.assertIsNone(tour)
        assert rej is not None
        self.assertEqual(rej.reason, "not_recurring_tour")

        # Seasonal winter pause on 2. Stammstrecke must NOT be treated as blanket no_public_tours
        stammstrecke = RawCandidate(
            url="https://www.2.stammstrecke-muenchen.de/termine.html",
            title="2. Stammstrecke München – Baustellenführungen",
            snippet=(
                "Blick hinter den Bauzaun bei unseren Baustellenführungen. "
                "Im Dezember 2026 und im Januar 2027 finden keine öffentlichen Führungen statt. "
                "Ab dem Frühjahr 2027 bieten wir weitere öffentliche Führungen an."
            ),
            schedule_hint="both",
            sector_hint="aviation_transit",
        )
        s_tour, s_rej = extract_recurring_tour_from_candidate(stammstrecke, MUNICH_CONFIG)
        self.assertIsNone(s_rej)
        assert s_tour is not None
        self.assertEqual(s_tour.sector, "aviation_transit")

        # Slash date range (e.g. 13./14. März 2027) parses cleanly
        slash_dates = extract_german_dates("22. Tag der offenen Töpferei: 13./14. März 2027, 10-18 Uhr")
        self.assertTrue(slash_dates)
        self.assertEqual(slash_dates[0].start_date, date(2027, 3, 13))
        self.assertEqual(slash_dates[0].end_date, date(2027, 3, 14))


if __name__ == "__main__":
    unittest.main()
