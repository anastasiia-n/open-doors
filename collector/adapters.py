"""City-agnostic concrete-date adapter dispatcher and parent-tour linker.

Delegates concrete multi-date page parsing and organizer link hints to the active
`CityPlugin` under `cities/<slug>/`, falling back to generic venue/domain matching
so new cities work out of the box without editing `collector/`.
"""

from __future__ import annotations

from typing import Optional
from urllib.parse import urlparse

from .models import CityConfig, Event, RawCandidate, RecurringTour


def _resolve_plugins(city_config: Optional[CityConfig]) -> list:
    from cities import list_cities, try_get_city_plugin

    if city_config is not None:
        plugin = try_get_city_plugin(city_config.slug)
        return [plugin] if plugin is not None else []
    return list_cities()


def detect_concrete_adapter(
    candidate: RawCandidate,
    city_config: Optional[CityConfig] = None,
) -> Optional[str]:
    """Identify whether a `RawCandidate` matches a registered concrete-date adapter."""
    for plugin in _resolve_plugins(city_config):
        if candidate.adapter and candidate.adapter in plugin.adapters:
            return candidate.adapter
        if plugin.adapter_matcher is not None:
            matched = plugin.adapter_matcher(candidate)
            if matched and matched in plugin.adapters:
                return matched
    return None


def extract_concrete_events_via_adapter(
    candidate: RawCandidate,
    city_config: CityConfig,
) -> list[Event]:
    """Run the active city's matching concrete-date adapter for a candidate if applicable."""
    from cities import try_get_city_plugin

    plugin = try_get_city_plugin(city_config.slug)
    if plugin is None:
        return []

    adapter_name = detect_concrete_adapter(candidate, city_config=city_config)
    if adapter_name is None:
        return []

    adapter_fn = plugin.adapters.get(adapter_name)
    if adapter_fn is None:
        return []

    source_text = candidate.raw_content or "\n".join(
        part for part in (candidate.title, candidate.snippet) if part
    )
    return adapter_fn(source_text, candidate.url, city_config)


def _find_matching_tour(
    event: Event,
    event_blob: str,
    tour_index: list[tuple[RecurringTour, str]],
    link_hints: tuple[tuple[str, tuple[str, ...]], ...],
) -> Optional[RecurringTour]:
    # 1. City-provided organizer keyword rules take priority for partner listings (e.g. VHS).
    for _, keywords in link_hints:
        if not any(kw in event_blob for kw in keywords):
            continue
        for tour, tour_blob in tour_index:
            if any(kw in tour_blob for kw in keywords):
                return tour

    # 2. Generic fallback: exact venue match or shared non-aggregator host + venue overlap.
    ev_venue = event.venue_name.strip().lower()
    ev_host = urlparse(event.primary_source_url).netloc.lower().replace("www.", "")
    for tour, _ in tour_index:
        tour_venue = tour.venue_name.strip().lower()
        if len(ev_venue) >= 6 and len(tour_venue) >= 6:
            if ev_venue == tour_venue or ev_venue in tour_venue or tour_venue in ev_venue:
                return tour
        tour_host = urlparse(tour.primary_source_url).netloc.lower().replace("www.", "")
        if ev_host and ev_host == tour_host and ev_venue and tour_venue:
            ev_tokens = {tok for tok in ev_venue.split() if len(tok) >= 4}
            tour_tokens = {tok for tok in tour_venue.split() if len(tok) >= 4}
            if ev_tokens & tour_tokens:
                return tour

    return None


def link_events_to_recurring_tours(
    events: list[Event],
    tours: list[RecurringTour],
    city_config: Optional[CityConfig] = None,
) -> None:
    """Link concrete dated events to their parent `RecurringTour` and sync `tour.upcoming_dates`."""
    link_hints: list[tuple[str, tuple[str, ...]]] = []
    for plugin in _resolve_plugins(city_config):
        link_hints.extend(plugin.tour_link_hints)
    hints_tuple = tuple(link_hints)

    tour_index: list[tuple[RecurringTour, str]] = [
        (tour, f"{tour.venue_name} {tour.title_de} {tour.primary_source_url}".lower())
        for tour in tours
    ]

    for ev in events:
        if ev.parent_tour_id:
            continue
        ev_blob = f"{ev.venue_name} {ev.title_de} {ev.summary_de} {ev.primary_source_url}".lower()
        matched_tour = _find_matching_tour(ev, ev_blob, tour_index, hints_tuple)
        if matched_tour is not None:
            ev.parent_tour_id = matched_tour.id
            if ev.source_kind == "one_off" and any(tok in ev_blob for tok in ("vhs", "mvhs")):
                ev.source_kind = "recurring_instance"

    dates_by_tour: dict[str, set[str]] = {}
    for ev in events:
        if ev.parent_tour_id and ev.start_date:
            dates_by_tour.setdefault(ev.parent_tour_id, set()).add(ev.start_date)

    for tour in tours:
        tour.upcoming_dates = sorted(dates_by_tour.get(tour.id, set()))
