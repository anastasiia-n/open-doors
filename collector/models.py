"""Core city-agnostic data models and JSON schemas for Open Doors."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
import hashlib
from typing import Any, Optional

CANONICAL_CATEGORIES = (
    "open_doors_classic",
    "city_wide_open_event",
    "behind_the_scenes_tour",
    "school_uni_info_day",
)

CANONICAL_TAGS = (
    "registration_required",
    "free_entry",
    "kid_friendly",
    "city_wide_event",
)

CANONICAL_BOOKING_MODES = (
    "online_booking",
    "group_request",
    "scheduled_open_days",
)

CANONICAL_SECTORS = (
    "water_energy_infra",
    "factory_industry",
    "brewery_food",
    "aviation_transit",
    "media_culture",
    "emergency_civic",
    "science_research",
    "education_community",
)

CANONICAL_SOURCE_KINDS = (
    "one_off",
    "recurring_instance",
)

EVENT_JSON_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "OpenDoorsEvent",
    "type": "object",
    "required": [
        "id",
        "schedule_type",
        "title_de",
        "title_en",
        "summary_de",
        "summary_en",
        "start_date",
        "venue_name",
        "city",
        "categories",
        "tags",
        "primary_source_url",
        "source_urls",
        "confidence_score",
        "last_checked_at",
    ],
    "properties": {
        "id": {"type": "string"},
        "schedule_type": {"type": "string", "enum": ["dated"]},
        "title_de": {"type": "string"},
        "title_en": {"type": "string"},
        "summary_de": {"type": "string"},
        "summary_en": {"type": "string"},
        "start_date": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"},
        "end_date": {"type": ["string", "null"], "pattern": r"^\d{4}-\d{2}-\d{2}$"},
        "start_time": {"type": ["string", "null"], "pattern": r"^\d{2}:\d{2}$"},
        "end_time": {"type": ["string", "null"], "pattern": r"^\d{2}:\d{2}$"},
        "venue_name": {"type": "string"},
        "address": {"type": ["string", "null"]},
        "city": {"type": "string"},
        "lat": {"type": ["number", "null"]},
        "lon": {"type": ["number", "null"]},
        "distance_km": {"type": ["number", "null"], "minimum": 0},
        "categories": {
            "type": "array",
            "items": {"type": "string", "enum": list(CANONICAL_CATEGORIES)},
        },
        "tags": {
            "type": "array",
            "items": {"type": "string", "enum": list(CANONICAL_TAGS)},
        },
        "primary_source_url": {"type": "string", "format": "uri"},
        "source_urls": {"type": "array", "items": {"type": "string", "format": "uri"}},
        "confidence_score": {"type": "number", "minimum": 0.0, "maximum": 1.0},
        "last_checked_at": {"type": "string"},
        "source_kind": {"type": "string", "enum": list(CANONICAL_SOURCE_KINDS)},
        "parent_tour_id": {"type": ["string", "null"]},
        "sector": {"type": ["string", "null"], "enum": list(CANONICAL_SECTORS) + [None]},
    },
}

RECURRING_TOUR_JSON_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "RecurringBehindTheScenesTour",
    "type": "object",
    "required": [
        "id",
        "schedule_type",
        "title_de",
        "title_en",
        "summary_de",
        "summary_en",
        "schedule_summary_de",
        "schedule_summary_en",
        "booking_mode",
        "sector",
        "venue_name",
        "city",
        "categories",
        "tags",
        "primary_source_url",
        "source_urls",
        "confidence_score",
        "last_checked_at",
    ],
    "properties": {
        "id": {"type": "string"},
        "schedule_type": {"type": "string", "enum": ["recurring"]},
        "title_de": {"type": "string"},
        "title_en": {"type": "string"},
        "summary_de": {"type": "string"},
        "summary_en": {"type": "string"},
        "schedule_summary_de": {"type": "string"},
        "schedule_summary_en": {"type": "string"},
        "booking_mode": {"type": "string", "enum": list(CANONICAL_BOOKING_MODES)},
        "price_info": {"type": ["string", "null"]},
        "sector": {"type": "string", "enum": list(CANONICAL_SECTORS)},
        "venue_name": {"type": "string"},
        "address": {"type": ["string", "null"]},
        "city": {"type": "string"},
        "lat": {"type": ["number", "null"]},
        "lon": {"type": ["number", "null"]},
        "distance_km": {"type": ["number", "null"], "minimum": 0},
        "categories": {
            "type": "array",
            "items": {"type": "string", "enum": list(CANONICAL_CATEGORIES)},
        },
        "tags": {
            "type": "array",
            "items": {"type": "string", "enum": list(CANONICAL_TAGS)},
        },
        "primary_source_url": {"type": "string", "format": "uri"},
        "source_urls": {"type": "array", "items": {"type": "string", "format": "uri"}},
        "confidence_score": {"type": "number", "minimum": 0.0, "maximum": 1.0},
        "last_checked_at": {"type": "string"},
        "recurrence_weekdays": {
            "type": "array",
            "items": {"type": "integer", "minimum": 0, "maximum": 6},
        },
        "upcoming_dates": {
            "type": "array",
            "items": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"},
        },
    },
}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class DirectSource:
    """Official institutional page, local portal, RSS feed, or iCal feed.

    Attributes:
        name: Human-readable source name shown in health reports.
        url: Canonical HTTP(S) URL to fetch.
        source_type: Wire format hint ("html", "rss", or "ical").
        category_hint: Default event category when text classification is ambiguous.
        kind: Expected output kind ("dated_event", "recurring_tour", or "both").
        sector: Optional canonical sector override.
    """

    name: str
    url: str
    source_type: str = "html"
    category_hint: str = "open_doors_classic"
    kind: str = "dated_event"
    sector: Optional[str] = None


@dataclass(frozen=True)
class CityConfig:
    """Geographic and discovery configuration for a target metropolitan area.

    All distances and radii are in metric kilometers (km).
    """

    slug: str
    name_de: str
    name_en: str
    center_name: str
    center_lat: float
    center_lon: float
    radius_km: float = 30.0
    surrounding_towns: tuple[str, ...] = ()
    postal_code_prefixes: tuple[str, ...] = ()
    direct_sources: tuple[DirectSource, ...] = ()
    landmark_terms: tuple[str, ...] = ()
    country: str = "Germany"
    language: str = "de"

    def with_radius(self, radius_km: float) -> CityConfig:
        """Return a copy of this configuration with an overridden radius in km."""
        return replace(self, radius_km=radius_km)


def get_city_config(slug: str) -> CityConfig:
    """Delegate city config lookup to the modular `cities` plugin registry."""
    # Lazy import avoids a circular dependency between `collector.models` and `cities`.
    from cities import get_city_config as _get_city_config

    return _get_city_config(slug)


@dataclass
class RawCandidate:
    """A raw search hit or fetched webpage snapshot prior to extraction."""

    url: str
    title: str = ""
    snippet: str = ""
    raw_content: str = ""
    content_type: str = "markdown"  # "html" | "markdown" | "text"
    query: str = ""
    category_hint: Optional[str] = None
    schedule_hint: Optional[str] = None  # "dated" | "recurring" | "both"
    sector_hint: Optional[str] = None
    booking_mode_hint: Optional[str] = None
    schedule_summary_de: Optional[str] = None
    schedule_summary_en: Optional[str] = None
    price_info: Optional[str] = None
    recurrence_weekdays: Optional[list[int]] = None
    adapter: Optional[str] = None
    provider: str = "seed"
    fetched_at: str = field(default_factory=_utc_now_iso)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RawCandidate:
        """Build a RawCandidate from a serialized JSON dictionary."""
        raw_weekdays = data.get("recurrence_weekdays")
        return cls(
            url=str(data.get("url", "")).strip(),
            title=str(data.get("title", "")).strip(),
            snippet=str(data.get("snippet") or data.get("content") or "").strip(),
            raw_content=str(data.get("raw_content") or "").strip(),
            content_type=str(data.get("content_type") or "markdown").strip(),
            query=str(data.get("query") or "").strip(),
            category_hint=data.get("category_hint"),
            schedule_hint=data.get("schedule_hint"),
            sector_hint=data.get("sector_hint"),
            booking_mode_hint=data.get("booking_mode_hint"),
            schedule_summary_de=data.get("schedule_summary_de"),
            schedule_summary_en=data.get("schedule_summary_en"),
            price_info=data.get("price_info"),
            recurrence_weekdays=list(raw_weekdays) if raw_weekdays is not None else None,
            adapter=data.get("adapter"),
            provider=str(data.get("provider") or "seed").strip(),
            fetched_at=str(data.get("fetched_at") or _utc_now_iso()),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Event:
    """Verified, deduplicated strictly-dated open-doors event record."""

    id: str
    title_de: str
    title_en: str
    summary_de: str
    summary_en: str
    start_date: str
    end_date: Optional[str]
    start_time: Optional[str]
    end_time: Optional[str]
    venue_name: str
    address: Optional[str]
    city: str
    lat: Optional[float]
    lon: Optional[float]
    distance_km: Optional[float]
    categories: list[str]
    tags: list[str]
    primary_source_url: str
    source_urls: list[str]
    confidence_score: float
    last_checked_at: str
    schedule_type: str = "dated"
    source_kind: str = "one_off"  # "one_off" | "recurring_instance"
    parent_tour_id: Optional[str] = None
    sector: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Event:
        """Build an Event from a serialized JSON dictionary."""
        return cls(
            id=str(data["id"]),
            title_de=str(data["title_de"]),
            title_en=str(data["title_en"]),
            summary_de=str(data["summary_de"]),
            summary_en=str(data["summary_en"]),
            start_date=str(data["start_date"]),
            end_date=data.get("end_date"),
            start_time=data.get("start_time"),
            end_time=data.get("end_time"),
            venue_name=str(data["venue_name"]),
            address=data.get("address"),
            city=str(data["city"]),
            lat=data.get("lat"),
            lon=data.get("lon"),
            distance_km=data.get("distance_km"),
            categories=list(data.get("categories", [])),
            tags=list(data.get("tags", [])),
            primary_source_url=str(data["primary_source_url"]),
            source_urls=list(data.get("source_urls", [data["primary_source_url"]])),
            confidence_score=float(data.get("confidence_score", 0.5)),
            last_checked_at=str(data["last_checked_at"]),
            schedule_type=str(data.get("schedule_type", "dated")),
            source_kind=str(data.get("source_kind", "one_off")),
            parent_tour_id=data.get("parent_tour_id"),
            sector=data.get("sector"),
        )


@dataclass
class RecurringTour:
    """Verified year-round or recurring behind-the-scenes visit record."""

    id: str
    title_de: str
    title_en: str
    summary_de: str
    summary_en: str
    schedule_summary_de: str
    schedule_summary_en: str
    booking_mode: str  # "online_booking" | "group_request" | "scheduled_open_days"
    price_info: Optional[str]
    sector: str
    venue_name: str
    address: Optional[str]
    city: str
    lat: Optional[float]
    lon: Optional[float]
    distance_km: Optional[float]
    categories: list[str]
    tags: list[str]
    primary_source_url: str
    source_urls: list[str]
    confidence_score: float
    last_checked_at: str
    schedule_type: str = "recurring"
    recurrence_weekdays: list[int] = field(default_factory=list)
    upcoming_dates: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RecurringTour:
        """Build a RecurringTour from a serialized JSON dictionary."""
        return cls(
            id=str(data["id"]),
            title_de=str(data["title_de"]),
            title_en=str(data["title_en"]),
            summary_de=str(data["summary_de"]),
            summary_en=str(data["summary_en"]),
            schedule_summary_de=str(data["schedule_summary_de"]),
            schedule_summary_en=str(data["schedule_summary_en"]),
            booking_mode=str(data["booking_mode"]),
            price_info=data.get("price_info"),
            sector=str(data["sector"]),
            venue_name=str(data["venue_name"]),
            address=data.get("address"),
            city=str(data["city"]),
            lat=data.get("lat"),
            lon=data.get("lon"),
            distance_km=data.get("distance_km"),
            categories=list(data.get("categories", [])),
            tags=list(data.get("tags", [])),
            primary_source_url=str(data["primary_source_url"]),
            source_urls=list(data.get("source_urls", [data["primary_source_url"]])),
            confidence_score=float(data.get("confidence_score", 0.5)),
            last_checked_at=str(data["last_checked_at"]),
            schedule_type=str(data.get("schedule_type", "recurring")),
            recurrence_weekdays=list(data.get("recurrence_weekdays", [])),
            upcoming_dates=list(data.get("upcoming_dates", [])),
        )


@dataclass
class RejectedCandidate:
    """Audit record explaining why a raw candidate or extracted event was filtered out."""

    url: str
    title: str
    reason: str
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def make_event_id(start_date: str, venue_name: str, title_de: str) -> str:
    """Create a stable deterministic short ID for a dated event."""
    seed = f"{start_date}|{venue_name.strip().lower()}|{title_de.strip().lower()}"
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]
    return f"evt_{start_date.replace('-', '')}_{digest}"


def make_recurring_tour_id(venue_name: str, sector: str, title_de: str) -> str:
    """Create a stable deterministic short ID for a recurring behind-the-scenes tour."""
    seed = f"recurring|{sector}|{venue_name.strip().lower()}|{title_de.strip().lower()}"
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]
    return f"tour_{digest}"
