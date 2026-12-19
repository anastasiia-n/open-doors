"""Munich city plugin package."""

from __future__ import annotations

from cities import CityPlugin
from cities.munich.adapters import (
    MUNICH_ADAPTERS,
    MUNICH_TOUR_LINK_HINTS,
    apply_munich_event_location_overrides,
    apply_munich_tour_location_overrides,
    match_munich_adapter,
    parse_domagk_ateliers_events,
    parse_gasteig_hp8_tours,
    parse_landtag_abendfuehrungen,
    parse_mvg_museum_opening_dates,
    parse_mvhs_tour_listings,
    parse_residenztheater_tours,
)
from cities.munich.config import (
    MUNICH_AGGREGATOR_DOMAINS,
    MUNICH_CONFIG,
    MUNICH_KNOWN_COORDINATES,
    MUNICH_LANDMARK_QUERIES,
    MUNICH_LOCAL_LOCATION_TOKENS,
    MUNICH_POSTAL_CITY_MAP,
    MUNICH_PRIORITY_SURROUNDING_TOWNS,
    MUNICH_SPECIFIC_VENUE_PATTERNS,
    MUNICH_TOWN_ALIASES,
    MUNICH_VENUE_URL_OVERRIDES,
)

CITY_PLUGIN = CityPlugin(
    config=MUNICH_CONFIG,
    aliases=("munich", "muenchen", "münchen"),
    known_coordinates=MUNICH_KNOWN_COORDINATES,
    adapters=MUNICH_ADAPTERS,
    adapter_matcher=match_munich_adapter,
    tour_link_hints=MUNICH_TOUR_LINK_HINTS,
    landmark_queries=MUNICH_LANDMARK_QUERIES,
    tour_location_overrides=apply_munich_tour_location_overrides,
    event_location_overrides=apply_munich_event_location_overrides,
    postal_city_map=MUNICH_POSTAL_CITY_MAP,
    priority_surrounding_towns=MUNICH_PRIORITY_SURROUNDING_TOWNS,
    town_aliases=MUNICH_TOWN_ALIASES,
    specific_venue_patterns=MUNICH_SPECIFIC_VENUE_PATTERNS,
    venue_url_overrides=MUNICH_VENUE_URL_OVERRIDES,
    local_location_tokens=MUNICH_LOCAL_LOCATION_TOKENS,
    aggregator_domains=MUNICH_AGGREGATOR_DOMAINS,
)

__all__ = [
    "CITY_PLUGIN",
    "MUNICH_CONFIG",
    "MUNICH_KNOWN_COORDINATES",
    "parse_domagk_ateliers_events",
    "parse_gasteig_hp8_tours",
    "parse_landtag_abendfuehrungen",
    "parse_mvg_museum_opening_dates",
    "parse_mvhs_tour_listings",
    "parse_residenztheater_tours",
]
