"""Munich-specific concrete-date institutional adapters and regional location rules.

Parses multi-date Munich institutional pages (MVG Museum opening Sundays, MVHS public
behind-the-scenes courses, Bavarian Parliament, Residenztheater, Gasteig HP8, and
DomagkAteliers) into concrete dated `Event` records, and provides Munich tour-linking
hints and regional venue/address override rules.
"""

from __future__ import annotations

from typing import Optional
from urllib.parse import urlparse

from collector.models import RawCandidate

from .civic_culture import (
    parse_domagk_ateliers_events,
    parse_gasteig_hp8_tours,
    parse_landtag_abendfuehrungen,
    parse_residenztheater_tours,
)
from .locations import (
    MUNICH_TOUR_LINK_HINTS,
    apply_munich_event_location_overrides,
    apply_munich_tour_location_overrides,
)
from .mvg import parse_mvg_museum_opening_dates
from .mvhs import parse_mvhs_tour_listings

MUNICH_ADAPTERS = {
    "mvg_museum": parse_mvg_museum_opening_dates,
    "mvhs_tours": parse_mvhs_tour_listings,
    "landtag_abendfuehrungen": parse_landtag_abendfuehrungen,
    "residenztheater_tours": parse_residenztheater_tours,
    "gasteig_hp8_tours": parse_gasteig_hp8_tours,
    "domagk_ateliers": parse_domagk_ateliers_events,
}


def match_munich_adapter(candidate: RawCandidate) -> Optional[str]:
    """Return the Munich concrete-date adapter key for a `RawCandidate`, or `None`."""
    if candidate.adapter in MUNICH_ADAPTERS:
        return candidate.adapter
    parsed = urlparse(candidate.url)
    host = parsed.netloc.lower().replace("www.", "")
    path = parsed.path.lower()
    if "mvg.de" in host and "museum" in path:
        return "mvg_museum"
    if "mvhs.de" in host:
        return "mvhs_tours"
    if "bayern.landtag.de" in host and "abendfuehrungen" in path:
        return "landtag_abendfuehrungen"
    if "residenztheater.de" in host and "theaterfuehrung" in path:
        return "residenztheater_tours"
    if "gasteig.de" in host and "fuehrungen" in path:
        return "gasteig_hp8_tours"
    if "domagkateliers.com" in host and "veranstaltung" in path:
        return "domagk_ateliers"
    return None


__all__ = [
    "MUNICH_ADAPTERS",
    "MUNICH_TOUR_LINK_HINTS",
    "apply_munich_event_location_overrides",
    "apply_munich_tour_location_overrides",
    "match_munich_adapter",
    "parse_domagk_ateliers_events",
    "parse_gasteig_hp8_tours",
    "parse_landtag_abendfuehrungen",
    "parse_mvg_museum_opening_dates",
    "parse_mvhs_tour_listings",
    "parse_residenztheater_tours",
]
