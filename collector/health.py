"""Per-source health tracking, silent-breakage / bot-wall detection, and publish guards."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Optional

from .models import Event, RecurringTour

BOT_WALL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "cloudflare_challenge",
        re.compile(
            r"just\s+a\s+moment\.\.\.|cf-browser-verification|"
            r"challenges\.cloudflare\.com|checking\s+your\s+browser",
            re.IGNORECASE,
        ),
    ),
    (
        "bot_captcha",
        re.compile(
            r"verify\s+you\s+are\s+human|please\s+complete\s+the\s+security\s+check|"
            r"are\s+you\s+a\s+robot|g-recaptcha|hcaptcha",
            re.IGNORECASE,
        ),
    ),
    (
        "access_denied",
        re.compile(
            r"<title>\s*(?:403\s+forbidden|access\s+denied|attention\s+required)\s*</title>",
            re.IGNORECASE,
        ),
    ),
    (
        "js_required_wall",
        re.compile(
            r"enable\s+javascript\s+and\s+cookies\s+to\s+continue|"
            r"please\s+enable\s+javascript\s+to\s+view",
            re.IGNORECASE,
        ),
    ),
)

SOFT_404_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"<title[^>]*>[^<]*(?:404\b|seite\s+nicht\s+gefunden|page\s+not\s+found|"
        r"fehler\s*404|nicht\s+gefunden)[^<]*</title>",
        re.IGNORECASE,
    ),
    re.compile(
        r"<h[12][^>]*>[^<]*(?:seite\s+nicht\s+gefunden|404\s*[-–—:]\s*error|"
        r"page\s+not\s+found|fehler\s*404|404\s+not\s+found)[^<]*</h[12]>",
        re.IGNORECASE,
    ),
)

_PARSE_ROT_SOURCE_TYPES = ("adapter", "rss", "ical", "search_engine")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class SourceFetchRecord:
    """Telemetry emitted by a SearchProvider for a single source or search backend."""

    source_key: str
    name: str
    url: str
    source_type: str = "html"  # "html" | "rss" | "ical" | "adapter" | "search_engine"
    http_status: Optional[int] = None
    bytes_fetched: int = 0
    content_hash: str = ""
    candidates_found: int = 0
    status: str = "ok"  # "ok" | "http_error" | "timeout" | "bot_blocked" | "empty_shell" | "parse_rot"
    detail: str = ""


@dataclass
class SourceHealthEntry:
    """Persistent health state for a monitored source across runs."""

    source_key: str
    name: str
    url: str
    source_type: str = "html"
    last_status: str = "ok"
    http_status: Optional[int] = None
    bytes_fetched: int = 0
    content_hash: str = ""
    candidates_found: int = 0
    verified_count: int = 0
    consecutive_failures: int = 0
    last_checked_at: str = ""
    last_success_at: Optional[str] = None
    last_nonzero_at: Optional[str] = None
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SourceHealthEntry:
        """Deserialize a SourceHealthEntry from a stored ledger dictionary."""
        return cls(
            source_key=str(data.get("source_key", "")),
            name=str(data.get("name", "")),
            url=str(data.get("url", "")),
            source_type=str(data.get("source_type", "html")),
            last_status=str(data.get("last_status", "ok")),
            http_status=data.get("http_status"),
            bytes_fetched=int(data.get("bytes_fetched", 0) or 0),
            content_hash=str(data.get("content_hash", "")),
            candidates_found=int(data.get("candidates_found", 0) or 0),
            verified_count=int(data.get("verified_count", 0) or 0),
            consecutive_failures=int(data.get("consecutive_failures", 0) or 0),
            last_checked_at=str(data.get("last_checked_at", "")),
            last_success_at=data.get("last_success_at"),
            last_nonzero_at=data.get("last_nonzero_at"),
            detail=str(data.get("detail", "")),
        )


@dataclass
class PublishGuardResult:
    """Decision on whether newly collected output is safe to overwrite `events.json`."""

    publish_allowed: bool
    critical_alert: bool
    reason: str
    prev_dated_count: int
    new_dated_count: int
    prev_recurring_count: int
    new_recurring_count: int
    forced: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _strip_tags_quick(raw: str) -> str:
    text = re.sub(r"<script[^>]*>.*?</script>", " ", raw, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<style[^>]*>.*?</style>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def compute_content_hash(text: str) -> str:
    """Return a short 16-char SHA-256 hex digest for tracking page content changes."""
    if not text:
        return ""
    return hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest()[:16]


def detect_fetch_anomaly(
    http_status: Optional[int],
    body_text: str,
    source_type: str = "html",
    error_detail: str = "",
) -> tuple[str, str]:
    """Detect HTTP errors, timeouts, bot/CAPTCHA walls, or empty JS-only HTML shells.

    Args:
        http_status: HTTP status code if received, else None.
        body_text: Decoded response body.
        source_type: Source wire format ("html", "rss", "ical", etc.).
        error_detail: Exception string if the request raised before receiving a body.

    Returns:
        Tuple `(status_code, detail_message)` where `status_code == "ok"` means healthy.
    """
    if error_detail:
        low_err = error_detail.lower()
        if "timed out" in low_err or "timeout" in low_err:
            return "timeout", error_detail
        if http_status in (403, 429):
            return "bot_blocked", f"HTTP {http_status}: {error_detail}"
        return "http_error", error_detail

    if http_status is not None and http_status >= 400:
        if http_status in (403, 429):
            return "bot_blocked", f"HTTP {http_status} (rate-limited or forbidden)"
        return "http_error", f"HTTP {http_status}"

    if not body_text or not body_text.strip():
        return "empty_shell", "Empty response body"

    head = body_text[:8000]
    for label, pattern in BOT_WALL_PATTERNS:
        if pattern.search(head):
            return "bot_blocked", f"Matched bot/challenge pattern ({label})"

    if source_type == "html":
        for soft_404_re in SOFT_404_PATTERNS:
            if soft_404_re.search(body_text[:40000]):
                return "http_error", "Soft 404 page detected (page not found)"
        visible = _strip_tags_quick(body_text[:40000])
        if len(visible) < 120:
            return "empty_shell", f"Suspiciously thin HTML shell ({len(visible)} visible chars)"

    return "ok", ""


def _next_failure_streak(prev: Optional[SourceHealthEntry], is_failure: bool) -> int:
    if not is_failure:
        return 0
    return (prev.consecutive_failures + 1) if prev else 1


class SourceHealthLedger:
    """Loads, updates, and persists per-source monitoring telemetry across runs."""

    def __init__(self, path: Optional[str | Path] = None) -> None:
        self.path = Path(path) if path else None
        self.entries: dict[str, SourceHealthEntry] = {}
        self.last_run_at: Optional[str] = None
        if self.path and self.path.exists():
            self._load()

    def _load(self) -> None:
        if not self.path:
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.last_run_at = data.get("last_run_at")
            raw_sources = data.get("sources") or {}
            if isinstance(raw_sources, dict):
                for key, item in raw_sources.items():
                    if isinstance(item, dict):
                        entry = SourceHealthEntry.from_dict(item)
                        self.entries[entry.source_key or key] = entry
        except (OSError, json.JSONDecodeError):
            self.entries = {}

    def save(self) -> None:
        """Persist the health ledger JSON to disk if a ledger path is configured."""
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": "1.0",
            "last_run_at": self.last_run_at or _utc_now_iso(),
            "sources": {k: v.to_dict() for k, v in sorted(self.entries.items())},
        }
        self.path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    def _record_fetch_entry(
        self,
        rec: SourceFetchRecord,
        verified_by_url: dict[str, int],
        ts: str,
    ) -> SourceHealthEntry:
        prev = self.entries.get(rec.source_key)
        verified_count = verified_by_url.get(rec.url.rstrip("/"), 0)
        status = rec.status
        detail = rec.detail

        # Flag silent parse rot only when a feed/adapter that previously produced items
        # returns HTTP 200 yet suddenly yields 0 candidates and 0 verified entries.
        if (
            status == "ok"
            and rec.source_type in _PARSE_ROT_SOURCE_TYPES
            and rec.candidates_found == 0
            and verified_count == 0
            and prev is not None
            and prev.last_nonzero_at is not None
        ):
            status = "parse_rot"
            detail = (
                f"Fetched {rec.bytes_fetched} bytes (HTTP {rec.http_status or 200}) "
                f"but parsed 0 items (previously succeeded at {prev.last_nonzero_at})"
            )

        is_failure = status != "ok"
        has_output = verified_count > 0 or (
            rec.candidates_found > 0 and rec.source_type in ("rss", "ical", "search_engine")
        )
        entry = SourceHealthEntry(
            source_key=rec.source_key,
            name=rec.name,
            url=rec.url,
            source_type=rec.source_type,
            last_status=status,
            http_status=rec.http_status,
            bytes_fetched=rec.bytes_fetched,
            content_hash=rec.content_hash,
            candidates_found=rec.candidates_found,
            verified_count=verified_count,
            consecutive_failures=_next_failure_streak(prev, is_failure),
            last_checked_at=ts,
            last_success_at=ts if not is_failure else (prev.last_success_at if prev else None),
            last_nonzero_at=(
                ts if (not is_failure and has_output) else (prev.last_nonzero_at if prev else None)
            ),
            detail=detail,
        )
        self.entries[rec.source_key] = entry
        return entry

    def _record_adapter_entry(
        self,
        adapter_name: str,
        sample_url: str,
        count: int,
        ts: str,
    ) -> SourceHealthEntry:
        key = f"adapter:{adapter_name}"
        prev = self.entries.get(key)
        status = "ok"
        detail = f"Extracted {count} concrete date(s)"
        if count == 0 and prev is not None and prev.last_nonzero_at is not None:
            status = "parse_rot"
            detail = (
                f"Adapter '{adapter_name}' matched page(s) but parsed 0 dates "
                f"(last nonzero: {prev.last_nonzero_at})"
            )
        is_failure = status != "ok"
        entry = SourceHealthEntry(
            source_key=key,
            name=f"Adapter: {adapter_name}",
            url=sample_url,
            source_type="adapter",
            last_status=status,
            http_status=200,
            candidates_found=count,
            verified_count=count,
            consecutive_failures=_next_failure_streak(prev, is_failure),
            last_checked_at=ts,
            last_success_at=ts if not is_failure else (prev.last_success_at if prev else None),
            last_nonzero_at=ts if count > 0 else (prev.last_nonzero_at if prev else None),
            detail=detail,
        )
        self.entries[key] = entry
        return entry

    def record_run(
        self,
        fetch_records: list[SourceFetchRecord],
        verified_by_url: Optional[dict[str, int]] = None,
        adapter_counts: Optional[dict[str, tuple[str, int]]] = None,
        now_iso: Optional[str] = None,
    ) -> list[SourceHealthEntry]:
        """Update the ledger with latest fetch records and detect silent parse rot."""
        ts = now_iso or _utc_now_iso()
        self.last_run_at = ts
        verified_map = verified_by_url or {}
        adapter_map = adapter_counts or {}

        updated = [self._record_fetch_entry(rec, verified_map, ts) for rec in fetch_records]
        for adapter_name, (sample_url, count) in adapter_map.items():
            updated.append(self._record_adapter_entry(adapter_name, sample_url, count, ts))
        return updated

    def failing_entries(self, min_consecutive_failures: int = 2) -> list[SourceHealthEntry]:
        """Return entries whose failure streak meets or exceeds `min_consecutive_failures`."""
        return sorted(
            [e for e in self.entries.values() if e.consecutive_failures >= min_consecutive_failures],
            key=lambda e: (-e.consecutive_failures, e.name.lower()),
        )

    def healthy_count(self) -> tuple[int, int]:
        """Return `(healthy_sources, total_sources)` across all tracked entries."""
        total = len(self.entries)
        healthy = sum(1 for e in self.entries.values() if e.consecutive_failures == 0)
        return healthy, total


def apply_recurring_tour_grace_period(
    new_tours: list[RecurringTour],
    prev_payload: Optional[dict[str, Any]],
    ledger: SourceHealthLedger,
    max_stale_runs: int = 3,
) -> tuple[list[RecurringTour], int]:
    """Preserve last-known-good recurring tours during brief upstream outages.

    Prevents transient 503s or timeouts on year-round venues (e.g., BMW Werk, Staatsoper)
    from making them flicker out of the published calendar for up to `max_stale_runs`.

    Returns:
        Tuple `(merged_tours, preserved_count)`.
    """
    if not prev_payload or not isinstance(prev_payload.get("recurring_tours"), list):
        return new_tours, 0

    existing_ids = {t.id for t in new_tours}
    existing_urls = {t.primary_source_url.rstrip("/") for t in new_tours}
    health_by_url = {e.url.rstrip("/"): e for e in ledger.entries.values()}

    preserved: list[RecurringTour] = list(new_tours)
    preserved_count = 0

    for raw_prev in prev_payload["recurring_tours"]:
        if not isinstance(raw_prev, dict):
            continue
        try:
            prev_tour = RecurringTour.from_dict(raw_prev)
        except (KeyError, TypeError, ValueError):
            continue
        prev_url = prev_tour.primary_source_url.rstrip("/")
        if prev_tour.id in existing_ids or prev_url in existing_urls:
            continue

        health_entry = health_by_url.get(prev_url)
        if health_entry is not None and 1 <= health_entry.consecutive_failures <= max_stale_runs:
            preserved.append(prev_tour)
            preserved_count += 1

    preserved.sort(
        key=lambda t: (t.sector, t.distance_km if t.distance_km is not None else 999.0, t.title_de)
    )
    return preserved, preserved_count


def evaluate_publish_guard(
    new_events: list[Event],
    new_tours: list[RecurringTour],
    prev_payload: Optional[dict[str, Any]],
    force_publish: bool = False,
) -> PublishGuardResult:
    """Prevent a broken or empty scrape from overwriting a valid published `events.json`."""
    prev_dated = len(prev_payload.get("events", [])) if isinstance(prev_payload, dict) else 0
    prev_rec = len(prev_payload.get("recurring_tours", [])) if isinstance(prev_payload, dict) else 0
    new_dated = len(new_events)
    new_rec = len(new_tours)

    def _result(
        publish_allowed: bool,
        critical_alert: bool,
        reason: str,
        forced: bool = False,
    ) -> PublishGuardResult:
        return PublishGuardResult(
            publish_allowed=publish_allowed,
            critical_alert=critical_alert,
            reason=reason,
            prev_dated_count=prev_dated,
            new_dated_count=new_dated,
            prev_recurring_count=prev_rec,
            new_recurring_count=new_rec,
            forced=forced,
        )

    if force_publish:
        return _result(True, False, "Publish forced via --force-publish", forced=True)

    if prev_dated >= 3 and new_dated == 0:
        return _result(
            False,
            True,
            (
                f"Blocked publish: dated events dropped to 0 (previous run had {prev_dated}). "
                "Keeping last-known-good events.json."
            ),
        )

    if prev_dated >= 5 and new_dated < (prev_dated * 0.5):
        drop_pct = round((1.0 - (new_dated / prev_dated)) * 100.0)
        return _result(
            False,
            True,
            (
                f"Blocked publish: dated events dropped by {drop_pct}% "
                f"({prev_dated} -> {new_dated}, >50% threshold). "
                "Keeping last-known-good events.json."
            ),
        )

    if prev_rec >= 4 and new_rec == 0:
        return _result(
            False,
            True,
            (
                f"Blocked publish: year-round recurring tours dropped to 0 "
                f"(previous run had {prev_rec}). Keeping last-known-good events.json."
            ),
        )

    return _result(True, False, "Publish guard passed")


def _render_alert_markdown(
    city_name: str,
    now_iso: str,
    summary: str,
    guard: PublishGuardResult,
    failing: list[SourceHealthEntry],
    failure_threshold: int,
    city_slug: Optional[str] = None,
) -> str:
    candidate_hint = (
        f"`data/{city_slug}/events.candidate.json`" if city_slug else "`events.candidate.json`"
    )
    lines: list[str] = [
        f"## ⚠️ {city_name} Open Doors Collector Health Alert",
        "",
        f"- **Checked at (UTC):** `{now_iso}`",
        f"- **Health Summary:** {summary}",
        f"- **Dated Events:** `{guard.prev_dated_count}` → `{guard.new_dated_count}`",
        f"- **Year-Round Tours:** `{guard.prev_recurring_count}` → `{guard.new_recurring_count}`",
        "",
    ]

    if guard.critical_alert:
        lines.extend(
            [
                "### 🚨 Publish Guard Triggered (Critical)",
                f"> {guard.reason}",
                "",
                "The live website was **not** overwritten; visitors continue seeing the previous valid `events.json`.",
                f"Inspect {candidate_hint} or re-run with `--force-publish` if the drop is expected (e.g. seasonal lull).",
                "",
            ]
        )

    if failing:
        lines.extend(
            [
                f"### Broken / Unparseable Sources (`≥ {failure_threshold}` consecutive failures)",
                "",
                "| Source | Failure Type | Streak | HTTP | Last Worked | Detail |",
                "|---|---|---:|---:|---|---|",
            ]
        )
        for entry in failing:
            http_str = str(entry.http_status) if entry.http_status is not None else "—"
            last_ok = entry.last_success_at or "never"
            safe_detail = (entry.detail or "—").replace("|", "\\|")[:140]
            lines.append(
                f"| [{entry.name}]({entry.url}) | `{entry.last_status}` | "
                f"{entry.consecutive_failures} | {http_str} | `{last_ok}` | {safe_detail} |"
            )
        lines.append("")

    lines.extend(
        [
            "---",
            "_Automated health check by Open Doors Collector. "
            "This issue will auto-close once all failing sources recover._",
            "",
        ]
    )
    return "\n".join(lines)


def build_health_status_and_alert(
    city_name: str,
    ledger: SourceHealthLedger,
    guard: PublishGuardResult,
    failure_threshold: int = 2,
    preserved_tours_count: int = 0,
    city_slug: Optional[str] = None,
) -> tuple[dict[str, Any], str]:
    """Generate machine-readable `health_status.json` and Markdown alert body."""
    failing = ledger.failing_entries(min_consecutive_failures=failure_threshold)
    healthy, total = ledger.healthy_count()
    has_alerts = guard.critical_alert or len(failing) > 0
    now_iso = _utc_now_iso()

    summary_parts = [f"{healthy}/{total} sources healthy" if total else "no live sources tracked"]
    if failing:
        summary_parts.append(f"{len(failing)} source(s) failing >= {failure_threshold} runs")
    if not guard.publish_allowed:
        summary_parts.append("PUBLISH BLOCKED (last-known-good preserved)")
    if preserved_tours_count > 0:
        summary_parts.append(f"{preserved_tours_count} recurring tour(s) held in grace period")
    summary = " · ".join(summary_parts)

    status_payload: dict[str, Any] = {
        "generated_at": now_iso,
        "city": city_name,
        "city_slug": city_slug or city_name.lower(),
        "has_alerts": has_alerts,
        "critical": guard.critical_alert,
        "publish_allowed": guard.publish_allowed,
        "healthy_sources": healthy,
        "total_sources": total,
        "alert_count": len(failing) + (1 if guard.critical_alert else 0),
        "failing_source_count": len(failing),
        "preserved_tours_count": preserved_tours_count,
        "publish_guard": guard.to_dict(),
        "summary": summary,
    }

    if not has_alerts:
        ok_md = (
            f"# ✅ Collector Health OK — {city_name}\n\n"
            f"- **Checked at (UTC):** `{now_iso}`\n"
            f"- **Status:** {summary}\n"
            f"- **Events:** `{guard.new_dated_count}` dated · "
            f"`{guard.new_recurring_count}` recurring\n"
        )
        return status_payload, ok_md

    alert_md = _render_alert_markdown(
        city_name=city_name,
        now_iso=now_iso,
        summary=summary,
        guard=guard,
        failing=failing,
        failure_threshold=failure_threshold,
        city_slug=city_slug,
    )
    return status_payload, alert_md
