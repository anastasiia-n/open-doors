"""Unit tests for source health monitoring, publish guards, Gemini caching, and workflow hygiene."""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import tempfile
import types
import unittest

from cities.munich import MUNICH_CONFIG
from collector.cli import run_collector
from collector.extract import GeminiExtractor, extract_event_from_candidate
from collector.health import (
    SourceFetchRecord,
    SourceHealthLedger,
    apply_recurring_tour_grace_period,
    build_health_status_and_alert,
    detect_fetch_anomaly,
    evaluate_publish_guard,
)
from collector.models import Event, RawCandidate, RecurringTour
from collector.queries import DiscoveryQuery
from collector.search import SearchProvider

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class _FakeGeminiClient:
    """Stub google-genai client returning controlled JSON responses without network calls."""

    def __init__(self, responses: list[object]) -> None:
        self._responses = list(responses)
        self.calls: int = 0
        self.models = types.SimpleNamespace(generate_content=self._generate_content)

    def _generate_content(self, *, model: str, contents: str, config: dict) -> object:
        self.calls += 1
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return types.SimpleNamespace(text=json.dumps(item))


class _EmptyProvider(SearchProvider):
    """Stub provider returning zero candidates to exercise publish-guard blocks."""

    name = "empty_test"

    def search(
        self,
        queries: list[DiscoveryQuery],
        max_results_per_query: int = 10,
    ) -> list[RawCandidate]:
        return []


def _make_event(ev_id: str, start_date: str = "2027-02-10") -> Event:
    return Event(
        id=ev_id,
        title_de="Tag der offenen Tür Test",
        title_en="Open Doors Day Test",
        summary_de="Test",
        summary_en="Test",
        start_date=start_date,
        end_date=start_date,
        start_time="10:00",
        end_time="16:00",
        venue_name="Test Venue",
        address="Marienplatz 1, 80331 München",
        city="München",
        lat=48.1372,
        lon=11.5756,
        distance_km=0.1,
        categories=["open_doors_classic"],
        tags=["free_entry"],
        primary_source_url="https://example.org/event",
        source_urls=["https://example.org/event"],
        confidence_score=0.9,
        last_checked_at="2026-12-18T19:00:00+00:00",
    )


def _make_tour(tour_id: str, url: str = "https://www.bmw-welt.com/de/experience/guided-tours.html") -> RecurringTour:
    return RecurringTour(
        id=tour_id,
        title_de="BMW Werk Führung",
        title_en="BMW Plant Tour",
        summary_de="Werksführung",
        summary_en="Plant tour",
        schedule_summary_de="Mo–Fr",
        schedule_summary_en="Mon–Fri",
        booking_mode="online_booking",
        price_info="Paid ticket",
        sector="factory_industry",
        venue_name="BMW Werk München",
        address="Am Olympiapark 1, 80809 München",
        city="München",
        lat=48.177,
        lon=11.556,
        distance_km=4.7,
        categories=["behind_the_scenes_tour"],
        tags=["registration_required"],
        primary_source_url=url,
        source_urls=[url],
        confidence_score=0.95,
        last_checked_at="2026-12-18T19:00:00+00:00",
    )


class TestFetchAnomalyAndHealthLedger(unittest.TestCase):
    def test_detect_fetch_anomalies(self) -> None:
        self.assertEqual(detect_fetch_anomaly(404, "", "html")[0], "http_error")
        self.assertEqual(detect_fetch_anomaly(403, "", "html")[0], "bot_blocked")
        self.assertEqual(detect_fetch_anomaly(429, "", "html")[0], "bot_blocked")
        self.assertEqual(detect_fetch_anomaly(None, "", "html", "Read timed out")[0], "timeout")

        cf_html = "<html><head><title>Just a moment...</title></head><body>Checking your browser before accessing</body></html>"
        self.assertEqual(detect_fetch_anomaly(200, cf_html, "html")[0], "bot_blocked")

        thin_shell = "<html><body><div id='root'></div><script>window.boot()</script></body></html>"
        self.assertEqual(detect_fetch_anomaly(200, thin_shell, "html")[0], "empty_shell")

        soft_404 = "<html><head><title>Seite nicht gefunden</title></head><body><h1>Seite nicht gefunden</h1><h2>404 - Error</h2><p>" + ("Leider existiert diese Seite nicht mehr. " * 6) + "</p></body></html>"
        self.assertEqual(detect_fetch_anomaly(200, soft_404, "html")[0], "http_error")

        real_html = "<html><body><h1>Tag der offenen Tür</h1><p>" + ("Besuchen Sie unsere Feuerwache in München. " * 6) + "</p></body></html>"
        self.assertEqual(detect_fetch_anomaly(200, real_html, "html")[0], "ok")

    def test_consecutive_failures_threshold_and_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / "source_health.json"
            ledger = SourceHealthLedger(ledger_path)

            # Run 1: single transient 503 should NOT trigger failure_threshold=2 alert yet
            ledger.record_run(
                [
                    SourceFetchRecord(
                        source_key="direct:https://example.org/fire",
                        name="Feuerwehr Test",
                        url="https://example.org/fire",
                        http_status=503,
                        status="http_error",
                        detail="HTTP 503",
                    )
                ]
            )
            ledger.save()
            self.assertEqual(len(ledger.failing_entries(min_consecutive_failures=2)), 0)
            self.assertEqual(ledger.entries["direct:https://example.org/fire"].consecutive_failures, 1)

            # Run 2 (reload from disk): second failure hits threshold=2 -> alerts!
            ledger2 = SourceHealthLedger(ledger_path)
            ledger2.record_run(
                [
                    SourceFetchRecord(
                        source_key="direct:https://example.org/fire",
                        name="Feuerwehr Test",
                        url="https://example.org/fire",
                        http_status=503,
                        status="http_error",
                        detail="HTTP 503",
                    )
                ]
            )
            self.assertEqual(len(ledger2.failing_entries(min_consecutive_failures=2)), 1)

            # Run 3: recovery resets consecutive_failures to 0
            ledger2.record_run(
                [
                    SourceFetchRecord(
                        source_key="direct:https://example.org/fire",
                        name="Feuerwehr Test",
                        url="https://example.org/fire",
                        http_status=200,
                        bytes_fetched=4000,
                        candidates_found=1,
                        status="ok",
                    )
                ]
            )
            self.assertEqual(ledger2.entries["direct:https://example.org/fire"].consecutive_failures, 0)
            self.assertEqual(len(ledger2.failing_entries(min_consecutive_failures=2)), 0)

    def test_silent_parse_rot_detection_on_adapter(self) -> None:
        ledger = SourceHealthLedger()
        # Run 1: adapter succeeds with 5 dates
        ledger.record_run(
            fetch_records=[],
            adapter_counts={"mvg_museum": ("https://www.mvg.de/ueber/mvg-museum.html", 5)},
        )
        self.assertEqual(ledger.entries["adapter:mvg_museum"].last_status, "ok")
        self.assertIsNotNone(ledger.entries["adapter:mvg_museum"].last_nonzero_at)

        # Run 2 & 3: HTML redesigned -> adapter extracts 0 dates twice -> parse_rot alert!
        for _ in range(2):
            ledger.record_run(
                fetch_records=[],
                adapter_counts={"mvg_museum": ("https://www.mvg.de/ueber/mvg-museum.html", 0)},
            )
        entry = ledger.entries["adapter:mvg_museum"]
        self.assertEqual(entry.last_status, "parse_rot")
        self.assertEqual(entry.consecutive_failures, 2)
        self.assertEqual(len(ledger.failing_entries(2)), 1)


class TestPublishGuardAndGracePeriod(unittest.TestCase):
    def test_publish_guard_blocks_sharp_drop_and_preserves_existing_file(self) -> None:
        prev = {
            "events": [_make_event(f"evt_{i}").to_dict() for i in range(10)],
            "recurring_tours": [_make_tour(f"tour_{i}").to_dict() for i in range(5)],
        }
        # 0 events when previous had 10 -> blocked
        res_zero = evaluate_publish_guard([], [_make_tour("tour_0")], prev)
        self.assertFalse(res_zero.publish_allowed)
        self.assertTrue(res_zero.critical_alert)

        # 3 events when previous had 10 (70% drop > 50%) -> blocked
        res_drop = evaluate_publish_guard([_make_event(f"evt_{i}") for i in range(3)], [_make_tour("tour_0")], prev)
        self.assertFalse(res_drop.publish_allowed)

        # 6 events when previous had 10 (40% drop <= 50%) -> allowed
        res_ok = evaluate_publish_guard([_make_event(f"evt_{i}") for i in range(6)], [_make_tour("tour_0")], prev)
        self.assertTrue(res_ok.publish_allowed)

        # --force-publish overrides block
        res_forced = evaluate_publish_guard([], [], prev, force_publish=True)
        self.assertTrue(res_forced.publish_allowed)
        self.assertTrue(res_forced.forced)

    def test_cli_preserves_last_known_good_events_json_on_blocked_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            out_path = tmp_p / "events.json"
            original_payload = {
                "schema_version": "1.2",
                "events": [_make_event(f"evt_{i}").to_dict() for i in range(6)],
                "recurring_tours": [_make_tour("tour_1").to_dict()],
            }
            out_path.write_text(json.dumps(original_payload), encoding="utf-8")

            run_collector(
                city=MUNICH_CONFIG,
                from_date=date(2026, 12, 18),
                horizon_days=90,
                provider=_EmptyProvider(),
                geocode_cache_path=tmp_p / "geocode_cache.json",
                output_path=out_path,
                report_path=tmp_p / "report.md",
                health_ledger_path=tmp_p / "source_health.json",
                health_status_path=tmp_p / "health_status.json",
                health_alert_path=tmp_p / "health_alert.md",
            )

            # Original events.json must remain untouched (6 events preserved)
            kept = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(len(kept["events"]), 6)

            # Candidate dump + critical health_status.json + alert markdown written
            self.assertTrue((tmp_p / "events.candidate.json").exists())
            status = json.loads((tmp_p / "health_status.json").read_text(encoding="utf-8"))
            self.assertFalse(status["publish_allowed"])
            self.assertTrue(status["critical"])
            self.assertTrue(status["has_alerts"])
            self.assertIn("Publish Guard Triggered", (tmp_p / "health_alert.md").read_text(encoding="utf-8"))

    def test_recurring_tour_grace_period(self) -> None:
        url = "https://www.bmw-welt.com/de/experience/guided-tours.html"
        prev = {"recurring_tours": [_make_tour("tour_bmw", url=url).to_dict()]}
        ledger = SourceHealthLedger()

        # 2 consecutive failures -> within grace period (max 3), preserved!
        for _ in range(2):
            ledger.record_run(
                [SourceFetchRecord(source_key=f"direct:{url}", name="BMW", url=url, http_status=503, status="http_error")]
            )
        tours, kept_count = apply_recurring_tour_grace_period([], prev, ledger, max_stale_runs=3)
        self.assertEqual(kept_count, 1)
        self.assertEqual(len(tours), 1)

        # 4 consecutive failures -> exceeds grace period, no longer preserved
        for _ in range(2):
            ledger.record_run(
                [SourceFetchRecord(source_key=f"direct:{url}", name="BMW", url=url, http_status=503, status="http_error")]
            )
        tours_expired, kept_expired = apply_recurring_tour_grace_period([], prev, ledger, max_stale_runs=3)
        self.assertEqual(kept_expired, 0)
        self.assertEqual(len(tours_expired), 0)

    def test_alert_markdown_renders_failing_table(self) -> None:
        ledger = SourceHealthLedger()
        for _ in range(2):
            ledger.record_run(
                [
                    SourceFetchRecord(
                        source_key="direct:https://example.org/broken",
                        name="Broken Portal",
                        url="https://example.org/broken",
                        http_status=404,
                        status="http_error",
                        detail="HTTP 404 Not Found",
                    )
                ]
            )
        guard = evaluate_publish_guard([_make_event("e1")], [_make_tour("t1")], None)
        status, md = build_health_status_and_alert("Munich", ledger, guard, failure_threshold=2)
        self.assertTrue(status["has_alerts"])
        self.assertFalse(status["critical"])
        self.assertIn("Broken Portal", md)
        self.assertIn("http_error", md)


class TestGeminiCacheThrottleAndPrefilter(unittest.TestCase):
    def test_cache_hit_and_rpm_throttle_and_429_retry(self) -> None:
        now = [100.0]
        sleeps: list[float] = []

        def fake_clock() -> float:
            return now[0]

        def fake_sleep(sec: float) -> None:
            sleeps.append(sec)
            now[0] += sec

        valid_json = {
            "is_valid_open_doors_event": True,
            "rejection_reason": None,
            "title_de": "Tag der offenen Tür Feuerwache 1",
            "title_en": "Fire Station 1 Open Doors Day",
            "summary_de": "Einblick in die Feuerwache.",
            "summary_en": "Tour the fire station.",
            "start_date": "2027-02-14",
            "end_date": "2027-02-14",
            "start_time": "10:00",
            "end_time": "16:00",
            "venue_name": "Feuerwache 1",
            "address": "An der Hauptfeuerwache 8, 80331 München",
            "city": "München",
            "categories": ["open_doors_classic"],
            "tags": ["free_entry", "kid_friendly"],
            "confidence_score": 0.94,
        }

        with tempfile.TemporaryDirectory() as tmp:
            cache_file = Path(tmp) / "llm_cache.json"
            fake_client = _FakeGeminiClient([RuntimeError("429 RESOURCE_EXHAUSTED"), valid_json, valid_json])
            ext = GeminiExtractor(
                api_key="test-key",
                cache_path=cache_file,
                min_interval_seconds=4.5,
                max_retries=2,
                sleep_fn=fake_sleep,
                clock_fn=fake_clock,
            )
            ext._client = fake_client

            cand_a = RawCandidate(
                url="https://example.org/fw1",
                title="Tag der offenen Tür Feuerwache 1",
                snippet="Am 14. Februar 2027 öffnet die Feuerwache 1 in München ihre Türen.",
            )
            res1 = ext.extract(cand_a, cand_a.snippet, MUNICH_CONFIG, date(2026, 12, 18), 90)
            self.assertIsNotNone(res1)
            self.assertEqual(fake_client.calls, 2)  # 1st failed with 429, 2nd succeeded
            self.assertTrue(any(s >= 10.0 for s in sleeps))

            # Repeat exact same URL + content -> cache hit, ZERO additional API calls!
            res2 = ext.extract(cand_a, cand_a.snippet, MUNICH_CONFIG, date(2026, 12, 18), 90)
            self.assertEqual(res2, res1)
            self.assertEqual(fake_client.calls, 2)
            self.assertEqual(ext.cache_hits, 1)

            # Different URL right after -> RPM throttle sleeps 4.5s before calling API
            sleeps.clear()
            cand_b = RawCandidate(
                url="https://example.org/fw2",
                title="Tag der offenen Tür Feuerwache 2",
                snippet="Am 21. Februar 2027 öffnet die Feuerwache 2 in München ihre Türen.",
            )
            ext.extract(cand_b, cand_b.snippet, MUNICH_CONFIG, date(2026, 12, 18), 90)
            self.assertEqual(fake_client.calls, 3)
            self.assertTrue(any(abs(s - 4.5) < 0.01 for s in sleeps))

    def test_prefilter_skips_gemini_on_obvious_non_events(self) -> None:
        fake_client = _FakeGeminiClient([])
        ext = GeminiExtractor(api_key="test-key", min_interval_seconds=0.0)
        ext._client = fake_client

        junk = RawCandidate(
            url="https://example.org/jobs",
            title="Stellenangebot Vollzeit befristet",
            snippet="Wir suchen Verstärkung für unser Team in München.",
        )
        evt, rej = extract_event_from_candidate(junk, MUNICH_CONFIG, date(2026, 12, 18), 90, llm_extractor=ext)
        self.assertIsNone(evt)
        self.assertIsNotNone(rej)
        self.assertEqual(fake_client.calls, 0)
        self.assertEqual(ext.prefilter_skips, 1)


class TestGitHubWorkflowHygiene(unittest.TestCase):
    def test_workflow_exists_and_keeps_personal_email_private(self) -> None:
        wf = PROJECT_ROOT / ".github" / "workflows" / "refresh-and-deploy.yml"
        self.assertTrue(wf.exists(), "GitHub Actions workflow missing")
        text = wf.read_text(encoding="utf-8")
        self.assertIn("github-actions[bot]", text)
        self.assertIn("41898282+github-actions[bot]@users.noreply.github.com", text)
        self.assertIn("secrets.RESEND_API_KEY", text)
        self.assertIn("secrets.ALERT_EMAIL", text)
        self.assertIn("Open Doors Health Alert (${city})", text)
        self.assertIn("open-doors-pages", text)
        self.assertIn("list_city_slugs", text)
        self.assertIn("deploy-pages", text)
        self.assertNotIn("@gmail.com", text)
        for line in text.splitlines():
            if line.lstrip().startswith("if:"):
                self.assertNotIn("secrets.", line, "GitHub Actions step/job `if:` cannot reference `secrets` directly")


if __name__ == "__main__":
    unittest.main()
