"""CLI entry point for the Open Doors event discovery and verification collector."""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from typing import Any, Optional

from .adapters import (
    detect_concrete_adapter,
    extract_concrete_events_via_adapter,
    link_events_to_recurring_tours,
)
from .extract import (
    GeminiExtractor,
    extract_event_from_candidate,
    extract_recurring_tour_from_candidate,
)
from .health import (
    PublishGuardResult,
    SourceHealthLedger,
    apply_recurring_tour_grace_period,
    build_health_status_and_alert,
    evaluate_publish_guard,
)
from .models import CityConfig, Event, RawCandidate, RecurringTour, RejectedCandidate, get_city_config
from .queries import build_discovery_queries
from .search import (
    CompositeZeroQuotaProvider,
    DirectSourceProvider,
    DuckDuckGoProvider,
    FileSeedProvider,
    GoogleNewsRSSProvider,
    SearchProvider,
)
from .verify import CachedGeocoder, verify_events, verify_recurring_tours

_LIVE_PROVIDERS = ("free_composite", "direct", "google_news_rss", "duckduckgo")


def default_city_paths(city_slug: str, data_root: str | Path = "data") -> dict[str, Path]:
    """Return city-scoped default output, cache, and health paths under `data/<slug>/`."""
    city_dir = Path(data_root) / city_slug.strip().lower()
    return {
        "output": city_dir / "events.json",
        "report": city_dir / "report.md",
        "geocode_cache": city_dir / "geocode_cache.json",
        "llm_cache": city_dir / "llm_cache.json",
        "health_ledger": city_dir / "source_health.json",
        "health_status": city_dir / "health_status.json",
        "health_alert": city_dir / "health_alert.md",
    }


def _parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m collector",
        description=(
            "Automated 'Tag der offenen Tür' (open doors) event discovery & verification collector."
        ),
    )
    parser.add_argument("--city", default="munich", help="Target city slug (default: munich)")
    parser.add_argument(
        "--from-date",
        default=None,
        help="Start of discovery window in YYYY-MM-DD (default: today via system clock)",
    )
    parser.add_argument(
        "--horizon-days",
        type=int,
        default=90,
        help="Number of days ahead to include (default: 90)",
    )
    parser.add_argument(
        "--radius-km",
        type=float,
        default=None,
        help="Override metro search radius in km (default: city plugin config)",
    )
    parser.add_argument(
        "--provider",
        choices=["auto", "seed", "free", "direct", "google_news_rss", "duckduckgo"],
        default="auto",
        help="Zero-quota discovery backend (default: seed if --input-snapshot is given, else free)",
    )
    parser.add_argument(
        "--input-snapshot",
        default=None,
        help="Path to JSON snapshot of pre-fetched search/page candidates for offline/seed runs",
    )
    parser.add_argument(
        "--rotation-slot",
        type=int,
        default=None,
        help="Optional query rotation slot (0..2) to stay within daily free-tier API budgets",
    )
    parser.add_argument(
        "--max-results-per-query",
        type=int,
        default=10,
        help="Max search results per query for live providers (default: 10)",
    )
    parser.add_argument(
        "--use-llm",
        choices=["auto", "always", "never"],
        default="auto",
        help=(
            "Use Gemini LLM extraction when GEMINI_API_KEY + google-genai are available "
            "(default: auto)"
        ),
    )
    parser.add_argument(
        "--gemini-model",
        default="gemini-3.5-flash-lite",
        help="Gemini model name when LLM extraction is enabled (default: gemini-3.5-flash-lite)",
    )
    parser.add_argument(
        "--gemini-interval",
        type=float,
        default=4.2,
        help=(
            "Minimum seconds between Gemini API calls to stay inside free-tier RPM limits "
            "(default: 4.2)"
        ),
    )
    parser.add_argument(
        "--llm-cache",
        default=None,
        help="Path to persistent Gemini URL/content-hash cache JSON (default: data/<city>/llm_cache.json)",
    )
    parser.add_argument(
        "--allow-nominatim",
        action="store_true",
        help="Allow live OpenStreetMap Nominatim HTTP lookups (1 req/s) on cache miss",
    )
    parser.add_argument(
        "--geocode-cache",
        default=None,
        help="Path to persistent geocode cache JSON (default: data/<city>/geocode_cache.json)",
    )
    parser.add_argument(
        "--health-ledger",
        default=None,
        help="Path to persistent per-source health ledger JSON (default: data/<city>/source_health.json)",
    )
    parser.add_argument(
        "--health-status",
        default=None,
        help=(
            "Path to write machine-readable run health status JSON "
            "(default: data/<city>/health_status.json)"
        ),
    )
    parser.add_argument(
        "--health-alert",
        default=None,
        help=(
            "Path to write Markdown health alert body for CI notifications "
            "(default: data/<city>/health_alert.md)"
        ),
    )
    parser.add_argument(
        "--failure-threshold",
        type=int,
        default=2,
        help="Consecutive source failures required before alerting (default: 2)",
    )
    parser.add_argument(
        "--force-publish",
        action="store_true",
        help="Override last-known-good publish guard even if event count drops sharply",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Output path for verified events JSON (default: data/<city>/events.json)",
    )
    parser.add_argument(
        "--report",
        default=None,
        help="Output path for human-readable Markdown summary report (default: data/<city>/report.md)",
    )
    return parser.parse_args(argv)


def _build_provider(args: argparse.Namespace, city: CityConfig) -> SearchProvider:
    provider_name = args.provider
    if provider_name == "auto":
        provider_name = "seed" if args.input_snapshot else "free"

    if provider_name == "seed":
        if not args.input_snapshot:
            raise ValueError("--input-snapshot is required when using provider='seed'")
        return FileSeedProvider(args.input_snapshot)
    if provider_name == "free":
        return CompositeZeroQuotaProvider(city)
    if provider_name == "direct":
        return DirectSourceProvider(city.direct_sources)
    if provider_name == "google_news_rss":
        return GoogleNewsRSSProvider()
    if provider_name == "duckduckgo":
        return DuckDuckGoProvider()
    raise ValueError(f"Unsupported provider: {provider_name}")


def _render_dated_events_table(verified_events: list[Event]) -> list[str]:
    if not verified_events:
        return ["_No verified upcoming dated events found in this window._"]

    lines = [
        "| Date | Time | Kind | Sector | Event (DE / EN) | Venue & City | Distance | Tags | Sources |",
        "|---|---|---|---|---|---|---:|---|---:|",
    ]
    for ev in verified_events:
        time_str = (
            f"{ev.start_time}–{ev.end_time}"
            if ev.start_time and ev.end_time
            else (ev.start_time or "—")
        )
        dist_str = f"{ev.distance_km:.1f} km" if ev.distance_km is not None else "—"
        tags = ", ".join(ev.tags) if ev.tags else "—"
        title_cell = f"**{ev.title_de}**<br>_{ev.title_en}_"
        venue_cell = f"{ev.venue_name} ({ev.city})"
        src_cell = f"[{len(ev.source_urls)}]({ev.primary_source_url})"
        lines.append(
            f"| {ev.start_date} | {time_str} | `{ev.source_kind}` | `{ev.sector or '—'}` "
            f"| {title_cell} | {venue_cell} | {dist_str} | `{tags}` | {src_cell} |"
        )
    return lines


def _render_recurring_tours_table(verified_recurring_tours: list[RecurringTour]) -> list[str]:
    if not verified_recurring_tours:
        return ["_No verified recurring behind-the-scenes tours found._"]

    lines = [
        "| Sector | Venue & Tour (DE / EN) | City | Distance | Booking Mode "
        "| Upcoming Linked Dates | Schedule & Pricing | Source |",
        "|---|---|---|---:|---|---|---|---|",
    ]
    for tour in verified_recurring_tours:
        dist_str = f"{tour.distance_km:.1f} km" if tour.distance_km is not None else "—"
        title_cell = f"**{tour.title_de}**<br>_{tour.title_en}_"
        price_str = f" · _{tour.price_info}_" if tour.price_info else ""
        sched_cell = f"{tour.schedule_summary_en}{price_str}"
        dates_cell = ", ".join(tour.upcoming_dates) if tour.upcoming_dates else "—"
        src_cell = f"[Official ({len(tour.source_urls)})]({tour.primary_source_url})"
        lines.append(
            f"| `{tour.sector}` | {title_cell} | {tour.city} | {dist_str} "
            f"| `{tour.booking_mode}` | {dates_cell} | {sched_cell} | {src_cell} |"
        )
    return lines


def _render_rejection_table(rejected: list[RejectedCandidate]) -> list[str]:
    reason_counts = Counter(r.reason for r in rejected)
    if not reason_counts:
        return ["_No candidates rejected._"]

    lines = ["| Reason | Count |", "|---|---:|"]
    for reason, count in reason_counts.most_common():
        lines.append(f"| `{reason}` | {count} |")
    return lines


def render_markdown_report(
    city: CityConfig,
    from_date: date,
    horizon_days: int,
    provider_name: str,
    extractor_mode: str,
    raw_count: int,
    extracted_count: int,
    verified_events: list[Event],
    verified_recurring_tours: list[RecurringTour],
    rejected: list[RejectedCandidate],
) -> str:
    """Render a human-readable Markdown summary report for a collector run."""
    horizon_end = from_date + timedelta(days=horizon_days)
    one_off_count = sum(1 for e in verified_events if e.source_kind == "one_off")
    rec_inst_count = sum(1 for e in verified_events if e.source_kind == "recurring_instance")

    lines: list[str] = [
        f"# Open Doors Discovery Report — {city.name_en} ({city.name_de})",
        "",
        f"- **Generated at (UTC):** {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
        (
            f"- **Discovery window (dated events):** `{from_date.isoformat()}` to "
            f"`{horizon_end.isoformat()}` ({horizon_days} days)"
        ),
        (
            f"- **Geographic scope:** {city.center_name} "
            f"(`{city.center_lat}, {city.center_lon}`), radius ≤ **{city.radius_km:.1f} km**"
        ),
        f"- **Provider / Extractor:** `{provider_name}` / `{extractor_mode}`",
        (
            f"- **Pipeline funnel:** `{raw_count}` raw candidates → `{extracted_count}` dated extracted → "
            f"**`{len(verified_events)}` verified upcoming dated events** "
            f"(`{one_off_count}` one-off + `{rec_inst_count}` concrete recurring/adapter instances) + "
            f"**`{len(verified_recurring_tours)}` verified year-round behind-the-scenes visits** "
            f"(`{len(rejected)}` rejected)"
        ),
        "",
        "## 1. Verified Upcoming Dated Open-Doors Events",
        "",
        *_render_dated_events_table(verified_events),
        "",
        "## 2. Year-Round / Recurring Behind-the-Scenes Visits",
        "",
        *_render_recurring_tours_table(verified_recurring_tours),
        "",
        "## 3. Rejection Breakdown",
        "",
        *_render_rejection_table(rejected),
        "",
    ]
    return "\n".join(lines)


def _load_previous_payload(output_path: Path) -> Optional[dict[str, Any]]:
    if not output_path.exists():
        return None
    try:
        loaded = json.loads(output_path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _init_llm_extractor(
    use_llm: str,
    gemini_model: str,
    llm_cache_path: Optional[str | Path],
    gemini_interval: float,
) -> tuple[Optional[GeminiExtractor], str]:
    if use_llm not in ("auto", "always"):
        return None, "rule_based_fallback"

    candidate_llm = GeminiExtractor(
        model=gemini_model,
        cache_path=llm_cache_path,
        min_interval_seconds=gemini_interval,
    )
    if candidate_llm.is_available():
        return candidate_llm, f"gemini ({gemini_model})"
    if use_llm == "always":
        raise RuntimeError(
            "--use-llm always requested, but GEMINI_API_KEY is missing or "
            "google-genai is not installed."
        )
    return None, "rule_based_fallback"


def _log_progress(verbose: bool, message: str) -> None:
    if verbose:
        print(message, flush=True)


def _extract_candidates(
    raw_candidates: list[RawCandidate],
    city: CityConfig,
    from_date: date,
    horizon_days: int,
    llm: Optional[GeminiExtractor],
    verbose: bool = False,
) -> tuple[list[Event], list[RecurringTour], list[RejectedCandidate], dict[str, tuple[str, int]]]:
    """Route raw candidates through concrete adapters, recurring-tour verification, and event extraction."""
    extracted_events: list[Event] = []
    extracted_tours: list[RecurringTour] = []
    rejected: list[RejectedCandidate] = []
    adapter_counts: dict[str, tuple[str, int]] = {}
    total = len(raw_candidates)

    for idx, cand in enumerate(raw_candidates, start=1):
        adapter_name = detect_concrete_adapter(cand, city_config=city)
        if adapter_name is not None:
            adapted_events = extract_concrete_events_via_adapter(cand, city_config=city)
            prev_url, prev_cnt = adapter_counts.get(adapter_name, (cand.url, 0))
            adapter_counts[adapter_name] = (prev_url or cand.url, prev_cnt + len(adapted_events))
            extracted_events.extend(adapted_events)

            if cand.schedule_hint in ("recurring", "both"):
                tour, tour_rej = extract_recurring_tour_from_candidate(cand, city_config=city)
                if tour is not None:
                    extracted_tours.append(tour)
                elif tour_rej is not None and not adapted_events:
                    rejected.append(tour_rej)
            if adapted_events or cand.schedule_hint in ("recurring", "both"):
                if verbose and (idx % 25 == 0 or idx == total):
                    llm_note = (
                        f" | Gemini: {llm.calls_made} calls, {llm.cache_hits} cache hits, "
                        f"{llm.prefilter_skips} prefilter skips"
                        if llm
                        else ""
                    )
                    _log_progress(
                        verbose,
                        f"  ... {idx}/{total} candidates -> {len(extracted_events)} events, "
                        f"{len(extracted_tours)} tours, {len(rejected)} rejected{llm_note}",
                    )
                continue

        if cand.schedule_hint == "recurring":
            tour, tour_rej = extract_recurring_tour_from_candidate(cand, city_config=city)
            if tour is not None:
                extracted_tours.append(tour)
            elif tour_rej is not None:
                rejected.append(tour_rej)
            if verbose and (idx % 25 == 0 or idx == total):
                llm_note = (
                    f" | Gemini: {llm.calls_made} calls, {llm.cache_hits} cache hits, "
                    f"{llm.prefilter_skips} prefilter skips"
                    if llm
                    else ""
                )
                _log_progress(
                    verbose,
                    f"  ... {idx}/{total} candidates -> {len(extracted_events)} events, "
                    f"{len(extracted_tours)} tours, {len(rejected)} rejected{llm_note}",
                )
            continue

        evt, rej = extract_event_from_candidate(
            cand,
            city_config=city,
            from_date=from_date,
            horizon_days=horizon_days,
            llm_extractor=llm,
        )
        if evt is not None:
            extracted_events.append(evt)
            if cand.schedule_hint == "both":
                tour, _ = extract_recurring_tour_from_candidate(cand, city_config=city)
                if tour is not None:
                    extracted_tours.append(tour)
        elif cand.schedule_hint == "both" or (rej is not None and rej.reason == "no_explicit_date"):
            # Undated pages may still describe an active year-round behind-the-scenes tour
            # (e.g., Staatsoper or Munich Airport); postponed/TBD one-off events remain rejected.
            tour, tour_rej = extract_recurring_tour_from_candidate(cand, city_config=city)
            if tour is not None:
                extracted_tours.append(tour)
            elif tour_rej is not None and tour_rej.reason == "no_public_tours":
                rejected.append(tour_rej)
            elif rej is not None:
                rejected.append(rej)
        elif rej is not None:
            rejected.append(rej)

        if verbose and (idx % 25 == 0 or idx == total):
            llm_note = (
                f" | Gemini: {llm.calls_made} calls, {llm.cache_hits} cache hits, "
                f"{llm.prefilter_skips} prefilter skips"
                if llm
                else ""
            )
            _log_progress(
                verbose,
                f"  ... {idx}/{total} candidates -> {len(extracted_events)} events, "
                f"{len(extracted_tours)} tours, {len(rejected)} rejected{llm_note}",
            )

    return extracted_events, extracted_tours, rejected, adapter_counts


def _count_verified_by_url(
    verified_events: list[Event],
    verified_tours: list[RecurringTour],
) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in (*verified_events, *verified_tours):
        for url in item.source_urls:
            key = url.rstrip("/")
            counts[key] = counts.get(key, 0) + 1
    return counts


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _build_output_payload(
    city: CityConfig,
    from_date: date,
    horizon_days: int,
    queries_count: int,
    raw_count: int,
    extracted_events_count: int,
    extracted_tours_count: int,
    verified_events: list[Event],
    verified_tours: list[RecurringTour],
    preserved_tours_count: int,
    rejected: list[RejectedCandidate],
    provider_name: str,
    extractor_mode: str,
    llm: Optional[GeminiExtractor],
    guard: PublishGuardResult,
    health_summary: str,
) -> dict[str, Any]:
    one_off_count = sum(1 for e in verified_events if e.source_kind == "one_off")
    rec_inst_count = sum(1 for e in verified_events if e.source_kind == "recurring_instance")
    horizon_end = from_date + timedelta(days=horizon_days)
    return {
        "schema_version": "1.2",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "city": {
            "slug": city.slug,
            "name_de": city.name_de,
            "name_en": city.name_en,
            "center_name": city.center_name,
            "center_lat": city.center_lat,
            "center_lon": city.center_lon,
            "radius_km": city.radius_km,
        },
        "window": {
            "from_date": from_date.isoformat(),
            "to_date": horizon_end.isoformat(),
            "horizon_days": horizon_days,
        },
        "stats": {
            "queries_planned": queries_count,
            "raw_candidates": raw_count,
            "extracted_candidates": extracted_events_count,
            "verified_events": len(verified_events),
            "verified_one_off_events": one_off_count,
            "verified_recurring_instance_events": rec_inst_count,
            "extracted_recurring_tours": extracted_tours_count,
            "verified_recurring_tours": len(verified_tours),
            "preserved_recurring_tours": preserved_tours_count,
            "rejected_candidates": len(rejected),
            "rejection_breakdown": dict(Counter(r.reason for r in rejected)),
            "provider": provider_name,
            "extractor_mode": extractor_mode,
            "llm_calls_made": llm.calls_made if llm else 0,
            "llm_cache_hits": llm.cache_hits if llm else 0,
            "llm_prefilter_skips": llm.prefilter_skips if llm else 0,
            "llm_errors": llm.errors_count if llm else 0,
            "llm_cached_entries": len(llm._cache) if llm else 0,
            "publish_allowed": guard.publish_allowed,
            "health_summary": health_summary,
        },
        "events": [e.to_dict() for e in verified_events],
        "recurring_tours": [t.to_dict() for t in verified_tours],
        "rejected": [r.to_dict() for r in rejected],
    }


def run_collector(
    city: CityConfig,
    from_date: date,
    horizon_days: int,
    provider: SearchProvider,
    geocode_cache_path: str | Path,
    output_path: str | Path,
    report_path: str | Path,
    rotation_slot: Optional[int] = None,
    max_results_per_query: int = 10,
    use_llm: str = "auto",
    gemini_model: str = "gemini-3.5-flash-lite",
    gemini_interval: float = 4.2,
    llm_cache_path: Optional[str | Path] = None,
    allow_nominatim: bool = False,
    health_ledger_path: Optional[str | Path] = None,
    health_status_path: Optional[str | Path] = None,
    health_alert_path: Optional[str | Path] = None,
    failure_threshold: int = 2,
    force_publish: bool = False,
    verbose: bool = False,
) -> dict[str, Any]:
    """Execute the full discovery, extraction, verification, health-guard, and reporting pipeline."""
    queries = build_discovery_queries(city, from_date, horizon_days, rotation_slot=rotation_slot)
    _log_progress(
        verbose,
        f"[{city.name_en}] Step 1/4: Fetching {len(city.direct_sources)} direct sources "
        f"+ {len(queries)} discovery queries ({provider.name})...",
    )
    raw_candidates = provider.search(queries, max_results_per_query=max_results_per_query)

    out_path = Path(output_path)
    prev_payload = _load_previous_payload(out_path)
    llm, extractor_mode = _init_llm_extractor(
        use_llm, gemini_model, llm_cache_path, gemini_interval
    )
    _log_progress(
        verbose,
        f"[{city.name_en}] Step 2/4: Extracting {len(raw_candidates)} candidates "
        f"(extractor={extractor_mode})...",
    )

    extracted_events, extracted_tours, rejected, adapter_counts = _extract_candidates(
        raw_candidates, city, from_date, horizon_days, llm, verbose=verbose
    )

    from cities import try_get_city_plugin

    plugin = try_get_city_plugin(city.slug)
    _log_progress(
        verbose,
        f"[{city.name_en}] Step 3/4: Geocoding & verifying {len(extracted_events)} events "
        f"+ {len(extracted_tours)} tours...",
    )
    geocoder = CachedGeocoder(
        cache_path=geocode_cache_path,
        allow_network=allow_nominatim,
        known_coordinates=plugin.known_coordinates if plugin is not None else None,
        generic_city_tokens=plugin.city_name_tokens() if plugin is not None else None,
    )
    verified_events, verify_rejected = verify_events(
        extracted_events,
        city_config=city,
        from_date=from_date,
        horizon_days=horizon_days,
        geocoder=geocoder,
    )
    rejected.extend(verify_rejected)

    verified_tours, tour_verify_rejected = verify_recurring_tours(
        extracted_tours,
        city_config=city,
        geocoder=geocoder,
    )
    rejected.extend(tour_verify_rejected)

    ledger = SourceHealthLedger(path=health_ledger_path)
    fetch_records = provider.get_fetch_records()
    if fetch_records or adapter_counts:
        ledger.record_run(
            fetch_records=fetch_records,
            verified_by_url=_count_verified_by_url(verified_events, verified_tours),
            adapter_counts=adapter_counts,
        )
        ledger.save()

    verified_tours, preserved_tours_count = apply_recurring_tour_grace_period(
        verified_tours,
        prev_payload=prev_payload,
        ledger=ledger,
        max_stale_runs=3,
    )
    link_events_to_recurring_tours(verified_events, verified_tours, city_config=city)

    guard = evaluate_publish_guard(
        new_events=verified_events,
        new_tours=verified_tours,
        prev_payload=prev_payload,
        force_publish=force_publish,
    )
    health_status, health_alert_md = build_health_status_and_alert(
        city_name=city.name_en,
        ledger=ledger,
        guard=guard,
        failure_threshold=failure_threshold,
        preserved_tours_count=preserved_tours_count,
        city_slug=city.slug,
    )

    if health_status_path:
        _write_json(Path(health_status_path), health_status)
    if health_alert_path:
        alert_p = Path(health_alert_path)
        alert_p.parent.mkdir(parents=True, exist_ok=True)
        alert_p.write_text(health_alert_md, encoding="utf-8")

    payload = _build_output_payload(
        city=city,
        from_date=from_date,
        horizon_days=horizon_days,
        queries_count=len(queries),
        raw_count=len(raw_candidates),
        extracted_events_count=len(extracted_events),
        extracted_tours_count=len(extracted_tours),
        verified_events=verified_events,
        verified_tours=verified_tours,
        preserved_tours_count=preserved_tours_count,
        rejected=rejected,
        provider_name=provider.name,
        extractor_mode=extractor_mode,
        llm=llm,
        guard=guard,
        health_summary=health_status["summary"],
    )

    # When the publish guard blocks, dump the candidate output alongside the intact
    # last-known-good events.json so operators can inspect the drop without breaking the site.
    target_json = (
        out_path
        if guard.publish_allowed
        else out_path.with_name(f"{out_path.stem}.candidate{out_path.suffix}")
    )
    _write_json(target_json, payload)

    rep_path = Path(report_path)
    rep_path.parent.mkdir(parents=True, exist_ok=True)
    rep_path.write_text(
        render_markdown_report(
            city=city,
            from_date=from_date,
            horizon_days=horizon_days,
            provider_name=provider.name,
            extractor_mode=extractor_mode,
            raw_count=len(raw_candidates),
            extracted_count=len(extracted_events),
            verified_events=verified_events,
            verified_recurring_tours=verified_tours,
            rejected=rejected,
        ),
        encoding="utf-8",
    )
    return payload


def resolve_cli_paths(args: argparse.Namespace, city_slug: str) -> dict[str, Path]:
    """Resolve CLI output/cache/health paths, defaulting unset flags to `data/<city>/...`."""
    defaults = default_city_paths(city_slug)
    return {
        "output": Path(args.output) if args.output else defaults["output"],
        "report": Path(args.report) if args.report else defaults["report"],
        "geocode_cache": Path(args.geocode_cache) if args.geocode_cache else defaults["geocode_cache"],
        "llm_cache": Path(args.llm_cache) if args.llm_cache else defaults["llm_cache"],
        "health_ledger": Path(args.health_ledger) if args.health_ledger else defaults["health_ledger"],
        "health_status": Path(args.health_status) if args.health_status else defaults["health_status"],
        "health_alert": Path(args.health_alert) if args.health_alert else defaults["health_alert"],
    }


def main(argv: Optional[list[str]] = None) -> int:
    """CLI entrypoint returning process exit status 0 on completion."""
    args = _parse_args(argv)
    city = get_city_config(args.city)
    if args.radius_km is not None:
        city = city.with_radius(args.radius_km)

    paths = resolve_cli_paths(args, city.slug)
    from_date = date.fromisoformat(args.from_date) if args.from_date else datetime.now().date()
    provider = _build_provider(args, city)
    allow_nominatim = args.allow_nominatim or provider.name in _LIVE_PROVIDERS

    payload = run_collector(
        city=city,
        from_date=from_date,
        horizon_days=args.horizon_days,
        provider=provider,
        geocode_cache_path=paths["geocode_cache"],
        output_path=paths["output"],
        report_path=paths["report"],
        rotation_slot=args.rotation_slot,
        max_results_per_query=args.max_results_per_query,
        use_llm=args.use_llm,
        gemini_model=args.gemini_model,
        gemini_interval=args.gemini_interval,
        llm_cache_path=paths["llm_cache"],
        allow_nominatim=allow_nominatim,
        health_ledger_path=paths["health_ledger"],
        health_status_path=paths["health_status"],
        health_alert_path=paths["health_alert"],
        failure_threshold=args.failure_threshold,
        force_publish=args.force_publish,
        verbose=True,
    )

    stats = payload["stats"]
    print(
        f"[{city.name_en}] Window {payload['window']['from_date']} -> {payload['window']['to_date']} "
        f"(<= {city.radius_km:.1f} km)"
    )
    print(
        f"Extractor: {stats['extractor_mode']} "
        f"(llm_calls={stats['llm_calls_made']}, cache_hits={stats['llm_cache_hits']}, "
        f"cached_entries={stats.get('llm_cached_entries', 0)}, "
        f"errors={stats.get('llm_errors', 0)}, prefilter_skips={stats['llm_prefilter_skips']})"
    )
    print(
        f"Candidates: {stats['raw_candidates']} raw -> "
        f"{stats['verified_events']} verified dated events + "
        f"{stats['verified_recurring_tours']} verified recurring tours "
        f"({stats['rejected_candidates']} rejected)"
    )
    print(f"Health: {stats['health_summary']}")
    if stats["publish_allowed"]:
        print(f"Wrote verified events to: {paths['output']}")
    else:
        print(f"PUBLISH GUARD BLOCKED overwrite of {paths['output']} (last-known-good preserved)")
    print(f"Wrote summary report to:  {paths['report']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
