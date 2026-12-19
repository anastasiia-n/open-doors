"""MVG Museum concrete opening-Sunday parser."""

from __future__ import annotations

import re
from typing import Optional

from collector.extract import (
    clean_html_and_extract_jsonld,
    extract_german_dates,
    extract_german_time_range,
)
from collector.models import CityConfig, Event, make_event_id

from .locations import _utc_now_iso


_MVG_OPENING_LINE_RE = re.compile(
    r"(?:sonntag|ostersonntag|öffnungstag|modellbahn|sonderfahrt|geöffnet)",
    re.IGNORECASE,
)
_MVG_HISTORICAL_LINE_RE = re.compile(
    r"(?:beauftragte|eingeweiht|eröffnet|gegründet|stadtrat|vollversammlung|historie|geschichte)",
    re.IGNORECASE,
)


def _extract_mvg_special_note(line_clean: str) -> tuple[str, str]:
    low_line = line_clean.lower()
    if "modellbahnbörse" in low_line or "modellbahnmarkt" in low_line:
        return " (mit Modellbahnbörse)", " (incl. Model Railway Market)"
    if "ostersonntag" in low_line:
        return " (Ostersonntag)", " (Easter Sunday)"
    if "sonderfahrt" in low_line:
        return " (mit Sonderfahrten)", " (with Historic Shuttle Rides)"
    return "", ""


def _build_mvg_event(
    iso_date: str,
    start_time: str,
    end_time: str,
    note_de: str,
    note_en: str,
    source_url: str,
    city_config: CityConfig,
    parent_tour_id: Optional[str],
    now_iso: str,
) -> Event:
    venue = "MVG Museum München"
    title_de = f"MVG Museum München – Öffnungstag{note_de}"
    title_en = f"MVG Museum Munich – Public Open Sunday{note_en}"
    summary_de = (
        f"Öffnungstag im MVG Museum (Ständlerstraße 20, 81549 München) am {iso_date} "
        f"von {start_time} bis {end_time} Uhr{note_de}: historische Trams, Busse, "
        "U-Bahn-Exponate und Fahrsimulatoren."
    )
    summary_en = (
        f"Scheduled public open Sunday at MVG Museum (Munich) on {iso_date} "
        f"from {start_time} to {end_time}{note_en}: explore historic trams, buses, "
        "U-Bahn exhibits, and driving simulators."
    )
    return Event(
        id=make_event_id(iso_date, venue, title_de),
        title_de=title_de,
        title_en=title_en,
        summary_de=summary_de,
        summary_en=summary_en,
        start_date=iso_date,
        end_date=iso_date,
        start_time=start_time,
        end_time=end_time,
        venue_name=venue,
        address="Ständlerstraße 20, 81549 München",
        city=city_config.name_de,
        lat=None,
        lon=None,
        distance_km=None,
        categories=["open_doors_classic", "behind_the_scenes_tour"],
        tags=["kid_friendly"],
        primary_source_url=source_url,
        source_urls=[source_url],
        confidence_score=0.95,
        last_checked_at=now_iso,
        schedule_type="dated",
        source_kind="recurring_instance",
        parent_tour_id=parent_tour_id,
        sector="aviation_transit",
    )


def parse_mvg_museum_opening_dates(
    html_or_text: str,
    source_url: str,
    city_config: CityConfig,
    parent_tour_id: Optional[str] = None,
) -> list[Event]:
    """Parse all explicit upcoming opening Sunday dates from the MVG Museum page."""
    cleaned_text, _, _ = clean_html_and_extract_jsonld(html_or_text)
    if not cleaned_text:
        return []

    now_iso = _utc_now_iso()
    default_start, default_end = extract_german_time_range(cleaned_text)
    if not default_start:
        default_start, default_end = "11:00", "17:00"
    elif not default_end:
        default_end = "17:00"

    events_by_date: dict[str, Event] = {}
    for line in cleaned_text.splitlines():
        line_clean = line.strip(" -•*|\t")
        if not line_clean or _MVG_HISTORICAL_LINE_RE.search(line_clean):
            continue
        if not _MVG_OPENING_LINE_RE.search(line_clean):
            continue
        for match in extract_german_dates(line_clean):
            if match.start_date.year < 2025:
                continue
            iso_date = match.start_date.isoformat()
            if iso_date in events_by_date:
                continue
            note_de, note_en = _extract_mvg_special_note(line_clean)
            line_start, line_end = extract_german_time_range(line_clean)
            events_by_date[iso_date] = _build_mvg_event(
                iso_date=iso_date,
                start_time=line_start or default_start,
                end_time=line_end or default_end,
                note_de=note_de,
                note_en=note_en,
                source_url=source_url,
                city_config=city_config,
                parent_tour_id=parent_tour_id,
                now_iso=now_iso,
            )

    return sorted(events_by_date.values(), key=lambda e: e.start_date)
