"""Civic & cultural Munich institutional adapters (Landtag, Residenztheater, Gasteig HP8, DomagkAteliers)."""

from __future__ import annotations

import re
from typing import Optional

from collector.extract import (
    _translate_title_to_en,
    clean_html_and_extract_jsonld,
    extract_german_dates,
    extract_german_time_range,
)
from collector.models import CityConfig, Event, make_event_id

from .locations import _utc_now_iso


def parse_landtag_abendfuehrungen(
    html_or_text: str,
    source_url: str,
    city_config: CityConfig,
    parent_tour_id: Optional[str] = None,
) -> list[Event]:
    """Parse concrete quarterly evening tour dates from the Bavarian Parliament page."""
    cleaned_text, _, _ = clean_html_and_extract_jsonld(html_or_text)
    if not cleaned_text:
        return []

    now_iso = _utc_now_iso()
    venue = "Bayerischer Landtag (Maximilianeum)"
    title_de = "Bayerischer Landtag (Maximilianeum) – Abendführung für Einzelbesucher"
    title_en = "Bavarian Parliament (Maximilianeum) – Public Evening Guided Tour"
    lines = [ln.strip() for ln in cleaned_text.splitlines() if ln.strip()]

    events_by_date: dict[str, Event] = {}
    for idx, line in enumerate(lines):
        if not re.fullmatch(r"\d{2}\.\d{2}\.20\d{2}", line):
            continue
        dates = extract_german_dates(line)
        if not dates:
            continue
        iso_date = dates[0].start_date.isoformat()
        if iso_date in events_by_date:
            continue

        next_chunk = " ".join(lines[idx + 1 : idx + 3])
        st, et = extract_german_time_range(next_chunk)
        start_time = st or "17:30"
        end_time = et or "19:00"
        events_by_date[iso_date] = Event(
            id=make_event_id(iso_date, venue, title_de),
            title_de=title_de,
            title_en=title_en,
            summary_de=(
                f"Öffentliche Abendführung für Einzelpersonen durch das historische Maximilianeum "
                f"und den Bayerischen Landtag am {iso_date} ({start_time}–{end_time} Uhr). "
                "Eintritt frei; Online-Anmeldung öffnet 14 Tage vor dem Termin (Ausweispflicht)."
            ),
            summary_en=(
                f"Free public evening guided tour inside Munich's historic Maximilianeum and "
                f"Bavarian Parliament on {iso_date} ({start_time}–{end_time}). "
                "Online registration opens 14 days in advance; valid photo ID required."
            ),
            start_date=iso_date,
            end_date=iso_date,
            start_time=start_time,
            end_time=end_time,
            venue_name=venue,
            address="Max-Planck-Straße 1, 81675 München",
            city=city_config.name_de,
            lat=None,
            lon=None,
            distance_km=None,
            categories=["behind_the_scenes_tour"],
            tags=["registration_required", "free_entry"],
            primary_source_url=source_url,
            source_urls=[source_url],
            confidence_score=0.95,
            last_checked_at=now_iso,
            schedule_type="dated",
            source_kind="recurring_instance",
            parent_tour_id=parent_tour_id,
            sector="emergency_civic",
        )

    return sorted(events_by_date.values(), key=lambda e: e.start_date)


_RESI_ITEMID_DATE_RE = re.compile(r"theaterfuehrung#(20\d{2}-\d{2}-\d{2})(?:-(\d+))?", re.IGNORECASE)
_RESI_META_DATE_RE = re.compile(
    r'<meta\b[^>]+itemprop=["\']startDate["\'][^>]+content=["\'](20\d{2}-\d{2}-\d{2})["\']',
    re.IGNORECASE,
)


def parse_residenztheater_tours(
    html_or_text: str,
    source_url: str,
    city_config: CityConfig,
    parent_tour_id: Optional[str] = None,
) -> list[Event]:
    """Parse concrete Saturday backstage tour dates from Residenztheater schema.org microdata."""
    if not html_or_text:
        return []

    now_iso = _utc_now_iso()
    venue = "Residenztheater München"
    title_de = "Residenztheater München – Theaterführung (Blick hinter die Kulissen)"
    title_en = "Residenztheater Munich – Backstage Guided Tour"

    date_times: dict[str, tuple[str, str]] = {}
    for match in _RESI_ITEMID_DATE_RE.finditer(html_or_text):
        iso_date = match.group(1)
        secs = int(match.group(2)) if match.group(2) else 54000
        start_h, start_m = divmod(secs // 60, 60)
        end_total_min = (start_h * 60 + start_m) + 80
        end_h, end_m = divmod(end_total_min, 60)
        if 0 <= start_h <= 23 and 0 <= end_h <= 23:
            date_times[iso_date] = (f"{start_h:02d}:{start_m:02d}", f"{end_h:02d}:{end_m:02d}")

    for match in _RESI_META_DATE_RE.finditer(html_or_text):
        date_times.setdefault(match.group(1), ("15:00", "16:20"))

    events: list[Event] = []
    for iso_date in sorted(date_times):
        start_time, end_time = date_times[iso_date]
        events.append(
            Event(
                id=make_event_id(iso_date, venue, title_de),
                title_de=title_de,
                title_en=title_en,
                summary_de=(
                    f"80-minütiger Blick hinter die Kulissen des Residenztheaters am {iso_date} "
                    f"({start_time}–{end_time} Uhr): Große Bühne, Bühnenmaschinerie, Seitenbühnen, "
                    "Schuhfundus, Schneiderei, Requisite und Maske. Tickets ca. 10 € (erm. 5 €)."
                ),
                summary_en=(
                    f"80-minute backstage guided tour at Residenztheater Munich on {iso_date} "
                    f"({start_time}–{end_time}): main stage, stage machinery, wings, costume tailoring, "
                    "props, and makeup workshop. Advance ticket (~10 €) required."
                ),
                start_date=iso_date,
                end_date=iso_date,
                start_time=start_time,
                end_time=end_time,
                venue_name=venue,
                address="Max-Joseph-Platz 1, 80539 München",
                city=city_config.name_de,
                lat=None,
                lon=None,
                distance_km=None,
                categories=["behind_the_scenes_tour"],
                tags=["registration_required"],
                primary_source_url=source_url,
                source_urls=[source_url],
                confidence_score=0.95,
                last_checked_at=now_iso,
                schedule_type="dated",
                source_kind="recurring_instance",
                parent_tour_id=parent_tour_id,
                sector="media_culture",
            )
        )
    return events


_GASTEIG_DATE_LINE_RE = re.compile(
    r"^(?:Mo|Di|Mi|Do|Fr|Sa|So),?\s+\d{1,2}\.\s+[A-ZÄÖÜa-zäöüß]+\s+20\d{2}\s+um\s+\d{1,2}:\d{2}\s*Uhr",
    re.IGNORECASE,
)


def parse_gasteig_hp8_tours(
    html_or_text: str,
    source_url: str,
    city_config: CityConfig,
    parent_tour_id: Optional[str] = None,
) -> list[Event]:
    """Parse concrete upcoming behind-the-scenes tour slots from Gasteig HP8."""
    cleaned_text, _, _ = clean_html_and_extract_jsonld(html_or_text)
    if not cleaned_text:
        return []

    now_iso = _utc_now_iso()
    venue = "Gasteig HP8 (Halle E & Isarphilharmonie)"
    lines = [ln.strip() for ln in cleaned_text.splitlines() if ln.strip()]

    events: list[Event] = []
    seen_keys: set[tuple[str, Optional[str], str]] = set()
    for idx, line in enumerate(lines):
        if not _GASTEIG_DATE_LINE_RE.match(line):
            continue
        dates = extract_german_dates(line)
        if not dates:
            continue
        iso_date = dates[0].start_date.isoformat()
        start_time, end_time = extract_german_time_range(line)

        # Title sits 1–2 lines above the date line (skip subtitle like "Der Gasteig brummt!").
        title_de = "Führung durch den Gasteig HP8"
        for back in (1, 2):
            if idx - back < 0:
                continue
            cand_line = lines[idx - back]
            if any(kw in cand_line.lower() for kw in ("führung", "hinter die bühne", "kulissen")):
                title_de = cand_line
                break

        meta_window = " ".join(lines[idx + 1 : idx + 8]).lower()
        key = (iso_date, start_time, title_de.lower())
        if key in seen_keys:
            continue
        seen_keys.add(key)

        tags = ["registration_required"]
        if "gratis" in meta_window or "kostenlos" in meta_window:
            tags.append("free_entry")
        if "kinder" in meta_window or "jugend" in meta_window or "gasteig brummt" in " ".join(lines[max(0, idx - 2) : idx]).lower():
            tags.append("kid_friendly")

        full_title_de = title_de if "gasteig" in title_de.lower() else f"Gasteig HP8 – {title_de}"
        full_title_en = _translate_title_to_en(full_title_de, venue, city_config)
        time_str = f" ab {start_time} Uhr" if start_time else ""
        events.append(
            Event(
                id=make_event_id(iso_date, venue, f"{full_title_de} {start_time or ''}".strip()),
                title_de=full_title_de,
                title_en=full_title_en,
                summary_de=(
                    f"{full_title_de} im denkmalgeschützten Industriedenkmal Halle E und der "
                    f"Isarphilharmonie (Hans-Preißinger-Straße 8, 81379 München) am {iso_date}{time_str}."
                ),
                summary_en=(
                    f"Behind-the-scenes guided tour of Gasteig HP8 (historic 1926 Halle E & "
                    f"Isarphilharmonie, Munich) on {iso_date}"
                    f"{f' at {start_time}' if start_time else ''}."
                ),
                start_date=iso_date,
                end_date=iso_date,
                start_time=start_time,
                end_time=end_time,
                venue_name=venue,
                address="Hans-Preißinger-Straße 8, 81379 München",
                city=city_config.name_de,
                lat=None,
                lon=None,
                distance_km=None,
                categories=["behind_the_scenes_tour"],
                tags=tags,
                primary_source_url=source_url,
                source_urls=[source_url],
                confidence_score=0.94,
                last_checked_at=now_iso,
                schedule_type="dated",
                source_kind="recurring_instance",
                parent_tour_id=parent_tour_id,
                sector="media_culture",
            )
        )

    return sorted(events, key=lambda e: (e.start_date, e.start_time or ""))


_DOMAGK_OPEN_LINE_RE = re.compile(
    r"(?:kunstsonntag|domagkateliertage|offene\s+ateliers|lange\s+nacht\s+der\s+museen)",
    re.IGNORECASE,
)


def parse_domagk_ateliers_events(
    html_or_text: str,
    source_url: str,
    city_config: CityConfig,
    parent_tour_id: Optional[str] = None,
) -> list[Event]:
    """Parse monthly KunstSonntag open-studio tours and DomagkAteliertage dates."""
    cleaned_text, _, _ = clean_html_and_extract_jsonld(html_or_text)
    if not cleaned_text:
        return []

    now_iso = _utc_now_iso()
    venue = "DomagkAteliers (Halle 50)"
    events_by_date: dict[str, Event] = {}

    for line in cleaned_text.splitlines():
        line_clean = line.strip(" -•*|\t")
        if not line_clean or not _DOMAGK_OPEN_LINE_RE.search(line_clean):
            continue
        dates = extract_german_dates(line_clean)
        if not dates:
            continue
        d_match = dates[0]
        if d_match.start_date.year < 2026:
            continue
        iso_date = d_match.start_date.isoformat()
        if iso_date in events_by_date:
            continue

        end_iso = (d_match.end_date or d_match.start_date).isoformat()
        is_ateliertage = "ateliertage" in line_clean.lower()
        title_de = (
            "DomagkAteliers – DomagkAteliertage (Offene Ateliers)"
            if is_ateliertage
            else "DomagkAteliers – KunstSonntag (Offene Ateliers & Führungen)"
        )
        title_en = (
            "DomagkAteliers – Open Studios Weekend (DomagkAteliertage)"
            if is_ateliertage
            else "DomagkAteliers – Monthly Open Studios Sunday & Guided Tours"
        )
        events_by_date[iso_date] = Event(
            id=make_event_id(iso_date, venue, title_de),
            title_de=title_de,
            title_en=title_en,
            summary_de=(
                f"{line_clean} in Europas größter Ateliergemeinschaft (Domagkstraße 33, 80807 München): "
                "Offene Künstlerateliers, Führungen und Gespräche in der ehemaligen Funkkaserne."
            ),
            summary_en=(
                f"Open artist studios, guided tours, and artist talks at DomagkAteliers "
                f"(former Funkkaserne barracks, Munich) on {iso_date}."
            ),
            start_date=iso_date,
            end_date=end_iso,
            start_time=None,
            end_time=None,
            venue_name=venue,
            address="Domagkstraße 33, 80807 München",
            city=city_config.name_de,
            lat=None,
            lon=None,
            distance_km=None,
            categories=["city_wide_open_event", "behind_the_scenes_tour"],
            tags=["free_entry"],
            primary_source_url=source_url,
            source_urls=[source_url],
            confidence_score=0.92,
            last_checked_at=now_iso,
            schedule_type="dated",
            source_kind="recurring_instance",
            parent_tour_id=parent_tour_id,
            sector="media_culture",
        )

    return sorted(events_by_date.values(), key=lambda e: e.start_date)
