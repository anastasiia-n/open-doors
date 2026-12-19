"""Verification pipeline: date-window checks, cached geocoding, radius filter, and deduplication."""

from __future__ import annotations

from datetime import date, timedelta
from difflib import SequenceMatcher
import json
import math
from pathlib import Path
import re
import time
from typing import Callable, Iterable, Optional, TypeVar
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

from .models import CityConfig, Event, RecurringTour, RejectedCandidate

# Metric Earth mean radius (km) so all distance filtering and display stay in metric units.
EARTH_RADIUS_KM = 6371.0088
NOMINATIM_ENDPOINT = "https://nominatim.openstreetmap.org/search"
NOMINATIM_USER_AGENT = "OpenDoorsCollector/0.3 (+https://github.com/open-doors)"

_T = TypeVar("_T")

# Generic country-level / major German & international city coordinates used as offline
# fallback so national search hits outside a city's radius are geocoded and rejected cleanly.
GENERIC_CITY_COORDINATES: dict[str, tuple[float, float]] = {
    "augsburg": (48.3705, 10.8978),
    "rosenheim": (47.8561, 12.1289),
    "landshut": (48.5372, 12.1522),
    "ingolstadt": (48.7665, 11.4257),
    "burghausen": (48.1667, 12.8333),
    "altötting": (48.2266, 12.6774),
    "regensburg": (49.0134, 12.1016),
    "nürnberg": (49.4521, 11.0767),
    "nuernberg": (49.4521, 11.0767),
    "triesdorf": (49.2054, 10.6426),
    "stuttgart": (48.7758, 9.1829),
    "sindelfingen": (48.7133, 9.0029),
    "heilbronn": (49.1427, 9.2109),
    "prag": (50.0755, 14.4378),
    "prague": (50.0755, 14.4378),
    "wien": (48.2082, 16.3738),
    "vienna": (48.2082, 16.3738),
    "zürich": (47.3769, 8.5417),
    "zurich": (47.3769, 8.5417),
    "rüsselsheim": (49.9950, 8.4219),
    "ruesselsheim": (49.9950, 8.4219),
    "erfurt": (50.9848, 11.0299),
    "meissen": (51.1636, 13.4775),
    "meißen": (51.1636, 13.4775),
    "leipzig": (51.3397, 12.3731),
    "dresden": (51.0504, 13.7373),
    "kreuztal": (50.9617, 7.9912),
    "bielefeld": (52.0302, 8.5325),
    "minden": (52.2881, 8.9168),
    "düsseldorf": (51.2277, 6.7735),
    "duesseldorf": (51.2277, 6.7735),
    "berlin": (52.5200, 13.4050),
    "bremen": (53.0793, 8.8017),
    "hamburg": (53.5511, 9.9937),
    "köln": (50.9375, 6.9603),
    "koeln": (50.9375, 6.9603),
    "frankfurt": (50.1109, 8.6821),
    "hannover": (52.3759, 9.7320),
    "münchen": (48.1372, 11.5756),
    "muenchen": (48.1372, 11.5756),
    "munich": (48.1372, 11.5756),
    "los angeles": (34.0522, -118.2437),
}

# Generic aggregator domains that rank below official organizer domains.
# City plugins can append regional aggregators via `CityPlugin.aggregator_domains`.
AGGREGATOR_DOMAINS: tuple[str, ...] = (
    "rausgegangen.de",
    "prinz.de",
    "festscanner.com",
    "studis-online.de",
    "mvp.de",
    "eventbrite.",
    "facebook.com",
    "instagram.com",
)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in metric kilometers between two WGS84 coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return round(EARTH_RADIUS_KM * c, 1)


def validate_date_window(
    event: Event,
    from_date: date,
    horizon_days: int = 90,
) -> tuple[bool, str, str]:
    """Check whether an event falls inside `[from_date, from_date + horizon_days]`.

    Args:
        event: Candidate Event with ISO `start_date` and optional `end_date`.
        from_date: Inclusive start of the discovery window.
        horizon_days: Inclusive window length in days.

    Returns:
        Tuple `(is_valid, reason_code, detail)`.
    """
    if not event.start_date:
        return False, "no_explicit_date", "Missing start_date"
    try:
        start_d = date.fromisoformat(event.start_date)
    except ValueError:
        return False, "invalid_date", f"Invalid ISO start_date '{event.start_date}'"

    end_d = start_d
    if event.end_date:
        try:
            parsed_end = date.fromisoformat(event.end_date)
            if parsed_end >= start_d:
                end_d = parsed_end
        except ValueError:
            pass

    horizon_end = from_date + timedelta(days=horizon_days)
    if (end_d - start_d).days > 30:
        return (
            False,
            "long_running_exhibition",
            f"Multi-month span ({start_d.isoformat()} to {end_d.isoformat()}) is not a time-limited open-doors event",
        )
    if end_d < from_date:
        return (
            False,
            "past_event",
            f"Event ended on {end_d.isoformat()} (before {from_date.isoformat()})",
        )
    if start_d > horizon_end:
        return (
            False,
            "beyond_horizon",
            f"Event starts on {start_d.isoformat()} (after {horizon_end.isoformat()})",
        )
    return True, "ok", ""


class CachedGeocoder:
    """OpenStreetMap Nominatim geocoder with local JSON cache and city-supplied offline fallback.

    Enforces Nominatim's 1 req/s usage policy whenever live lookups are enabled.
    """

    def __init__(
        self,
        cache_path: str | Path,
        allow_network: bool = False,
        min_interval_s: float = 1.05,
        timeout_s: float = 10.0,
        known_coordinates: Optional[dict[str, tuple[float, float]]] = None,
        generic_city_tokens: Optional[Iterable[str]] = None,
    ) -> None:
        self.cache_path = Path(cache_path)
        self.allow_network = allow_network
        self.min_interval_s = min_interval_s
        self.timeout_s = timeout_s
        self._last_request_ts: float = 0.0
        self._cache: dict[str, dict[str, float]] = self._load_cache()
        self._known_coordinates: dict[str, tuple[float, float]] = dict(GENERIC_CITY_COORDINATES)
        if known_coordinates:
            for k, coords in known_coordinates.items():
                self._known_coordinates[k.strip().lower()] = coords
        self._generic_city_tokens: set[str] = {
            tok.strip().lower() for tok in (generic_city_tokens or ()) if tok and tok.strip()
        }

    def _load_cache(self) -> dict[str, dict[str, float]]:
        if not self.cache_path.exists():
            return {}
        try:
            data = json.loads(self.cache_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except json.JSONDecodeError:
            return {}

    def save_cache(self) -> None:
        """Persist the in-memory geocode cache to disk."""
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(
            json.dumps(self._cache, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    def geocode(
        self,
        venue_name: str,
        address: Optional[str],
        city: str,
        country: str = "Germany",
        extra_coordinates: Optional[dict[str, tuple[float, float]]] = None,
        city_tokens: Optional[set[str]] = None,
    ) -> Optional[tuple[float, float]]:
        """Resolve `(lat, lon)` from most specific to least specific: street -> venue -> PLZ -> city."""
        candidates = self._build_lookup_keys(venue_name, address, city)
        lookup_table = self._known_coordinates
        if extra_coordinates:
            lookup_table = {**self._known_coordinates, **extra_coordinates}

        generic_tokens = set(self._generic_city_tokens)
        if city_tokens:
            generic_tokens.update(tok.strip().lower() for tok in city_tokens if tok)

        for key in candidates:
            if key in self._cache:
                entry = self._cache[key]
                return float(entry["lat"]), float(entry["lon"])
            if key in lookup_table:
                return lookup_table[key]
            # Allow substring lookup on specific venue names without letting a generic
            # target-city token swallow a more accurate downstream key or external city.
            exclude = set() if key in generic_tokens else generic_tokens
            coords = self._lookup_known_substring(key, lookup_table, exclude=exclude)
            if coords is not None:
                return coords

        if self.allow_network:
            clean_venue = "" if self._looks_like_domain(venue_name.strip().lower()) else venue_name
            query_str = ", ".join(
                p for p in (address or clean_venue, city, country) if p and p != "Unknown"
            )
            if query_str:
                cache_key = query_str.lower()
                if cache_key in self._cache:
                    entry = self._cache[cache_key]
                    return float(entry["lat"]), float(entry["lon"])
                coords = self._query_nominatim(query_str)
                if coords is not None:
                    self._cache[cache_key] = {"lat": coords[0], "lon": coords[1]}
                    return coords

        return None

    @staticmethod
    def _looks_like_domain(value: str) -> bool:
        return bool(
            value
            and " " not in value
            and re.match(r"^(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/.*)?$", value)
        )

    @classmethod
    def _build_lookup_keys(cls, venue_name: str, address: Optional[str], city: str) -> list[str]:
        keys: list[str] = []
        city_l = city.strip().lower() if city and city.lower() != "unknown" else ""
        plz_key: Optional[str] = None
        addr_l = ""
        if address:
            addr_l = address.strip().lower()
            street_part = addr_l.split(",")[0].strip()
            if street_part and not re.match(r"^\d{5}\b", street_part):
                keys.append(street_part)
            match = re.search(r"\b(\d{5})\b", addr_l)
            if match:
                plz_key = match.group(1)
            if not re.match(r"^\d{5}\s+\S+$", addr_l):
                keys.append(addr_l)
        if venue_name:
            venue_l = venue_name.strip().lower()
            if venue_l and not cls._looks_like_domain(venue_l):
                keys.append(venue_l)
        if plz_key:
            keys.append(plz_key)
        if addr_l and addr_l not in keys:
            keys.append(addr_l)
        if city_l and not cls._looks_like_domain(city_l):
            keys.append(city_l)
        return list(dict.fromkeys(keys))

    @staticmethod
    def _lookup_known_substring(
        key: str,
        lookup_table: dict[str, tuple[float, float]],
        exclude: set[str],
    ) -> Optional[tuple[float, float]]:
        # Check longest keys first so specific names beat shorter tokens.
        for known in sorted(lookup_table.keys(), key=len, reverse=True):
            if known in exclude or len(known) < 5:
                continue
            if known in key:
                return lookup_table[known]
        return None

    def _query_nominatim(self, query: str) -> Optional[tuple[float, float]]:
        elapsed = time.monotonic() - self._last_request_ts
        if elapsed < self.min_interval_s:
            time.sleep(self.min_interval_s - elapsed)
        params = urlencode({"q": query, "format": "json", "limit": 1})
        req = Request(
            f"{NOMINATIM_ENDPOINT}?{params}",
            headers={"User-Agent": NOMINATIM_USER_AGENT, "Accept": "application/json"},
        )
        self._last_request_ts = time.monotonic()
        try:
            with urlopen(req, timeout=self.timeout_s) as resp:
                rows = json.loads(resp.read().decode("utf-8"))
            if isinstance(rows, list) and rows:
                return round(float(rows[0]["lat"]), 5), round(float(rows[0]["lon"]), 5)
        except Exception:
            return None
        return None


def _get_city_geocode_context(
    city_config: CityConfig,
) -> tuple[dict[str, tuple[float, float]], set[str]]:
    from cities import try_get_city_plugin

    plugin = try_get_city_plugin(city_config.slug)
    city_tokens = {
        city_config.slug.strip().lower(),
        city_config.name_de.strip().lower(),
        city_config.name_en.strip().lower(),
    }
    extra_coords: dict[str, tuple[float, float]] = {
        city_config.name_de.strip().lower(): (city_config.center_lat, city_config.center_lon),
        city_config.name_en.strip().lower(): (city_config.center_lat, city_config.center_lon),
    }
    if plugin is not None:
        extra_coords.update(plugin.known_coordinates)
        city_tokens.update(plugin.city_name_tokens())
    return extra_coords, {tok for tok in city_tokens if tok}


def _get_city_aggregator_domains(city_config: Optional[CityConfig] = None) -> tuple[str, ...]:
    from cities import list_cities, try_get_city_plugin

    domains = list(AGGREGATOR_DOMAINS)
    if city_config is not None:
        plugin = try_get_city_plugin(city_config.slug)
        if plugin is not None:
            domains.extend(plugin.aggregator_domains)
    else:
        for plugin in list_cities():
            domains.extend(plugin.aggregator_domains)
    return tuple(dict.fromkeys(domains))


def _resolve_coordinates(
    venue_name: str,
    address: Optional[str],
    city: str,
    lat: Optional[float],
    lon: Optional[float],
    city_config: CityConfig,
    geocoder: Optional[CachedGeocoder],
    extra_coordinates: Optional[dict[str, tuple[float, float]]] = None,
    city_tokens: Optional[set[str]] = None,
) -> tuple[Optional[float], Optional[float]]:
    if lat is not None and lon is not None:
        return lat, lon
    if geocoder is None:
        return lat, lon
    coords = geocoder.geocode(
        venue_name,
        address,
        city,
        city_config.country,
        extra_coordinates=extra_coordinates,
        city_tokens=city_tokens,
    )
    return coords if coords is not None else (lat, lon)


def verify_events(
    events: list[Event],
    city_config: CityConfig,
    from_date: date,
    horizon_days: int = 90,
    geocoder: Optional[CachedGeocoder] = None,
) -> tuple[list[Event], list[RejectedCandidate]]:
    """Verify date window, geocode coordinates, enforce `<= radius_km`, and deduplicate.

    Args:
        events: Candidate dated events to validate.
        city_config: Metro center coordinates and metric radius limit.
        from_date: Inclusive discovery window start date.
        horizon_days: Discovery window length in days.
        geocoder: Optional CachedGeocoder for venues missing JSON-LD coordinates.

    Returns:
        Tuple `(verified_events, rejected_candidates)` sorted chronologically.
    """
    verified: list[Event] = []
    rejected: list[RejectedCandidate] = []
    extra_coords, city_tokens = _get_city_geocode_context(city_config)

    for evt in events:
        ok_date, date_reason, date_detail = validate_date_window(evt, from_date, horizon_days)
        if not ok_date:
            rejected.append(
                RejectedCandidate(evt.primary_source_url, evt.title_de, date_reason, date_detail)
            )
            continue

        evt.lat, evt.lon = _resolve_coordinates(
            evt.venue_name,
            evt.address,
            evt.city,
            evt.lat,
            evt.lon,
            city_config,
            geocoder,
            extra_coordinates=extra_coords,
            city_tokens=city_tokens,
        )
        if evt.lat is None or evt.lon is None:
            rejected.append(
                RejectedCandidate(
                    evt.primary_source_url,
                    evt.title_de,
                    "unverified_location",
                    f"Could not geocode venue '{evt.venue_name}' / city '{evt.city}'",
                )
            )
            continue

        dist = haversine_km(city_config.center_lat, city_config.center_lon, evt.lat, evt.lon)
        evt.distance_km = dist
        if dist > city_config.radius_km:
            rejected.append(
                RejectedCandidate(
                    evt.primary_source_url,
                    evt.title_de,
                    "outside_radius",
                    (
                        f"{evt.city} is {dist:.1f} km from {city_config.center_name} "
                        f"(limit: {city_config.radius_km:.1f} km)"
                    ),
                )
            )
            continue

        verified.append(evt)

    if geocoder is not None:
        geocoder.save_cache()

    deduped = deduplicate_events(verified, city_config=city_config)
    deduped.sort(
        key=lambda e: (
            e.start_date,
            e.start_time or "99:99",
            e.distance_km if e.distance_km is not None else 999.0,
        )
    )
    return deduped, rejected


def _normalize_text_for_match(
    value: str,
    extra_stop_tokens: Optional[set[str]] = None,
) -> str:
    text = value.lower()
    text = text.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    text = re.sub(
        r"\b(tag\s+der\s+offenen\s+tuer|open\s+doors\s+day|20\d{2})\b",
        " ",
        text,
    )
    if extra_stop_tokens:
        for tok in extra_stop_tokens:
            ascii_tok = (
                tok.lower()
                .replace("ä", "ae")
                .replace("ö", "oe")
                .replace("ü", "ue")
                .replace("ß", "ss")
            )
            if ascii_tok:
                text = re.sub(rf"\b{re.escape(ascii_tok)}\b", " ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _source_authority_rank(
    url: str,
    aggregator_domains: tuple[str, ...] = AGGREGATOR_DOMAINS,
) -> tuple[int, int, int]:
    """Rank URLs so official organizer event pages outrank aggregators, search pages, and PDFs."""
    parsed = urlparse(url)
    host = parsed.netloc.lower().replace("www.", "")
    path = parsed.path.lower()
    official_score = 0 if any(agg in host for agg in aggregator_domains) else 2
    if any(tok in path for tok in ("/suche", "/search")) or path.endswith(".pdf"):
        specificity_score = 0
    elif any(
        tok in path
        for tok in (
            "/terminuebersicht",
            "/veranstaltungsuebersicht",
            "/event-overview",
            "/bewerbung",
            "/kalender",
            "/locations/",
        )
    ):
        specificity_score = 1
    else:
        specificity_score = 2
    # Slightly prefer the German official event page over translated mirrors when equally specific.
    lang_score = 0 if ("/en/" in path or "/en-" in path) else 1
    return (official_score, specificity_score, lang_score)


def _deduplicate_items(
    items: list[_T],
    are_duplicates: Callable[[_T, _T], bool],
    merge_pair: Callable[[_T, _T], _T],
) -> list[_T]:
    clusters: list[_T] = []
    for item in items:
        for idx, existing in enumerate(clusters):
            if are_duplicates(existing, item):
                clusters[idx] = merge_pair(existing, item)
                break
        else:
            clusters.append(item)
    return clusters


def _events_are_duplicates(
    a: Event,
    b: Event,
    city_stop_tokens: Optional[set[str]] = None,
) -> bool:
    if a.start_date != b.start_date:
        return False
    if a.primary_source_url.rstrip("/") == b.primary_source_url.rstrip("/"):
        return True

    title_a = _normalize_text_for_match(a.title_de, city_stop_tokens)
    title_b = _normalize_text_for_match(b.title_de, city_stop_tokens)
    venue_a = _normalize_text_for_match(a.venue_name, city_stop_tokens)
    venue_b = _normalize_text_for_match(b.venue_name, city_stop_tokens)

    title_sim = SequenceMatcher(None, title_a, title_b).ratio() if (title_a and title_b) else 0.0
    venue_sim = SequenceMatcher(None, venue_a, venue_b).ratio() if (venue_a and venue_b) else 0.0

    tokens_a = {t for t in f"{title_a} {venue_a}".split() if len(t) >= 3}
    tokens_b = {t for t in f"{title_b} {venue_b}".split() if len(t) >= 3}
    overlap = tokens_a & tokens_b

    close_coords = (
        a.lat is not None
        and a.lon is not None
        and b.lat is not None
        and b.lon is not None
        and haversine_km(a.lat, a.lon, b.lat, b.lon) <= 1.2
    )

    if title_sim >= 0.78:
        return True
    if venue_sim >= 0.72 and (close_coords or len(overlap) >= 1):
        return True
    return close_coords and len(overlap) >= 2


def _merge_event_pair(
    primary: Event,
    secondary: Event,
    aggregator_domains: tuple[str, ...] = AGGREGATOR_DOMAINS,
) -> Event:
    """Merge duplicate Event records, retaining the highest-authority source and richest fields."""
    if _source_authority_rank(secondary.primary_source_url, aggregator_domains) > (
        _source_authority_rank(primary.primary_source_url, aggregator_domains)
    ):
        primary, secondary = secondary, primary

    return Event(
        id=primary.id,
        title_de=(
            primary.title_de if len(primary.title_de) >= len(secondary.title_de) else secondary.title_de
        ),
        title_en=(
            primary.title_en if len(primary.title_en) >= len(secondary.title_en) else secondary.title_en
        ),
        summary_de=(
            primary.summary_de
            if len(primary.summary_de) >= len(secondary.summary_de)
            else secondary.summary_de
        ),
        summary_en=(
            primary.summary_en
            if len(primary.summary_en) >= len(secondary.summary_en)
            else secondary.summary_en
        ),
        start_date=primary.start_date,
        end_date=primary.end_date or secondary.end_date,
        start_time=primary.start_time or secondary.start_time,
        end_time=primary.end_time or secondary.end_time,
        venue_name=(
            primary.venue_name
            if len(primary.venue_name) >= len(secondary.venue_name)
            else secondary.venue_name
        ),
        address=primary.address or secondary.address,
        city=primary.city if primary.city != "Unknown" else secondary.city,
        lat=primary.lat if primary.lat is not None else secondary.lat,
        lon=primary.lon if primary.lon is not None else secondary.lon,
        distance_km=primary.distance_km if primary.distance_km is not None else secondary.distance_km,
        categories=list(dict.fromkeys(primary.categories + secondary.categories)),
        tags=list(dict.fromkeys(primary.tags + secondary.tags)),
        primary_source_url=primary.primary_source_url,
        source_urls=list(dict.fromkeys(primary.source_urls + secondary.source_urls)),
        confidence_score=round(
            min(0.99, max(primary.confidence_score, secondary.confidence_score) + 0.05), 2
        ),
        last_checked_at=max(primary.last_checked_at, secondary.last_checked_at),
        schedule_type=primary.schedule_type,
        source_kind=(
            "recurring_instance"
            if "recurring_instance" in (primary.source_kind, secondary.source_kind)
            else primary.source_kind
        ),
        parent_tour_id=primary.parent_tour_id or secondary.parent_tour_id,
        sector=primary.sector or secondary.sector,
    )


def deduplicate_events(
    events: list[Event],
    city_config: Optional[CityConfig] = None,
) -> list[Event]:
    """Deduplicate multi-source mentions of the same event while preserving all source URLs."""
    aggregator_domains = _get_city_aggregator_domains(city_config)
    city_stop_tokens: Optional[set[str]] = None
    if city_config is not None:
        _, city_stop_tokens = _get_city_geocode_context(city_config)
    return _deduplicate_items(
        events,
        lambda a, b: _events_are_duplicates(a, b, city_stop_tokens),
        lambda a, b: _merge_event_pair(a, b, aggregator_domains),
    )


def _tours_are_duplicates(
    a: RecurringTour,
    b: RecurringTour,
    city_stop_tokens: Optional[set[str]] = None,
) -> bool:
    if a.primary_source_url.rstrip("/") == b.primary_source_url.rstrip("/"):
        return True
    venue_a = _normalize_text_for_match(a.venue_name, city_stop_tokens)
    venue_b = _normalize_text_for_match(b.venue_name, city_stop_tokens)
    title_a = _normalize_text_for_match(a.title_de, city_stop_tokens)
    title_b = _normalize_text_for_match(b.title_de, city_stop_tokens)
    venue_sim = SequenceMatcher(None, venue_a, venue_b).ratio() if (venue_a and venue_b) else 0.0
    title_sim = SequenceMatcher(None, title_a, title_b).ratio() if (title_a and title_b) else 0.0
    close_coords = (
        a.lat is not None
        and a.lon is not None
        and b.lat is not None
        and b.lon is not None
        and haversine_km(a.lat, a.lon, b.lat, b.lon) <= 0.8
    )
    if venue_sim >= 0.78:
        return True
    if title_sim >= 0.80 and a.sector == b.sector:
        return True
    return close_coords and a.sector == b.sector and venue_sim >= 0.50


def _merge_tour_pair(
    primary: RecurringTour,
    secondary: RecurringTour,
    aggregator_domains: tuple[str, ...] = AGGREGATOR_DOMAINS,
) -> RecurringTour:
    if _source_authority_rank(secondary.primary_source_url, aggregator_domains) > (
        _source_authority_rank(primary.primary_source_url, aggregator_domains)
    ):
        primary, secondary = secondary, primary

    return RecurringTour(
        id=primary.id,
        title_de=(
            primary.title_de if len(primary.title_de) >= len(secondary.title_de) else secondary.title_de
        ),
        title_en=(
            primary.title_en if len(primary.title_en) >= len(secondary.title_en) else secondary.title_en
        ),
        summary_de=(
            primary.summary_de
            if len(primary.summary_de) >= len(secondary.summary_de)
            else secondary.summary_de
        ),
        summary_en=(
            primary.summary_en
            if len(primary.summary_en) >= len(secondary.summary_en)
            else secondary.summary_en
        ),
        schedule_summary_de=primary.schedule_summary_de or secondary.schedule_summary_de,
        schedule_summary_en=primary.schedule_summary_en or secondary.schedule_summary_en,
        booking_mode=primary.booking_mode,
        price_info=primary.price_info or secondary.price_info,
        sector=primary.sector,
        venue_name=(
            primary.venue_name
            if len(primary.venue_name) >= len(secondary.venue_name)
            else secondary.venue_name
        ),
        address=primary.address or secondary.address,
        city=primary.city if primary.city != "Unknown" else secondary.city,
        lat=primary.lat if primary.lat is not None else secondary.lat,
        lon=primary.lon if primary.lon is not None else secondary.lon,
        distance_km=primary.distance_km if primary.distance_km is not None else secondary.distance_km,
        categories=list(dict.fromkeys(primary.categories + secondary.categories)),
        tags=list(dict.fromkeys(primary.tags + secondary.tags)),
        primary_source_url=primary.primary_source_url,
        source_urls=list(dict.fromkeys(primary.source_urls + secondary.source_urls)),
        confidence_score=round(
            min(0.99, max(primary.confidence_score, secondary.confidence_score) + 0.04), 2
        ),
        last_checked_at=max(primary.last_checked_at, secondary.last_checked_at),
        schedule_type=primary.schedule_type,
        recurrence_weekdays=primary.recurrence_weekdays or secondary.recurrence_weekdays,
        upcoming_dates=sorted(set(primary.upcoming_dates + secondary.upcoming_dates)),
    )


def deduplicate_recurring_tours(
    tours: list[RecurringTour],
    city_config: Optional[CityConfig] = None,
) -> list[RecurringTour]:
    """Deduplicate multi-source mentions of the same recurring behind-the-scenes tour."""
    aggregator_domains = _get_city_aggregator_domains(city_config)
    city_stop_tokens: Optional[set[str]] = None
    if city_config is not None:
        _, city_stop_tokens = _get_city_geocode_context(city_config)
    return _deduplicate_items(
        tours,
        lambda a, b: _tours_are_duplicates(a, b, city_stop_tokens),
        lambda a, b: _merge_tour_pair(a, b, aggregator_domains),
    )


def verify_recurring_tours(
    tours: list[RecurringTour],
    city_config: CityConfig,
    geocoder: Optional[CachedGeocoder] = None,
) -> tuple[list[RecurringTour], list[RejectedCandidate]]:
    """Geocode recurring behind-the-scenes tours, enforce `<= radius_km`, and deduplicate."""
    verified: list[RecurringTour] = []
    rejected: list[RejectedCandidate] = []
    extra_coords, city_tokens = _get_city_geocode_context(city_config)

    for tour in tours:
        tour.lat, tour.lon = _resolve_coordinates(
            tour.venue_name,
            tour.address,
            tour.city,
            tour.lat,
            tour.lon,
            city_config,
            geocoder,
            extra_coordinates=extra_coords,
            city_tokens=city_tokens,
        )
        if tour.lat is None or tour.lon is None:
            rejected.append(
                RejectedCandidate(
                    tour.primary_source_url,
                    tour.title_de,
                    "unverified_location",
                    f"Could not geocode recurring tour venue '{tour.venue_name}' / city '{tour.city}'",
                )
            )
            continue

        dist = haversine_km(city_config.center_lat, city_config.center_lon, tour.lat, tour.lon)
        tour.distance_km = dist
        if dist > city_config.radius_km:
            rejected.append(
                RejectedCandidate(
                    tour.primary_source_url,
                    tour.title_de,
                    "outside_radius",
                    (
                        f"{tour.city} is {dist:.1f} km from {city_config.center_name} "
                        f"(limit: {city_config.radius_km:.1f} km)"
                    ),
                )
            )
            continue

        verified.append(tour)

    if geocoder is not None:
        geocoder.save_cache()

    deduped = deduplicate_recurring_tours(verified, city_config=city_config)
    deduped.sort(
        key=lambda t: (
            t.sector,
            t.distance_km if t.distance_km is not None else 999.0,
            t.venue_name.lower(),
        )
    )
    return deduped, rejected
