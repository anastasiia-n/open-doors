"""Event extraction orchestrator and backward-compatible public facade.

Delegates HTML/date/time parsing (`date_parsing`), address/venue inference (`location`),
classification/translation (`classification`), optional Gemini verification (`llm_extractor`),
and recurring tour extraction (`recurring`) while re-exporting all previously public symbols.
"""

from __future__ import annotations

from datetime import date
from typing import Optional

from .classification import (
    NON_EVENT_REJECT_PATTERNS,
    NO_PUBLIC_TOURS_PATTERNS,
    OPEN_DOOR_POSITIVE_PATTERNS,
    _ABBREV_DOT_RE,
    _DOT_SENTINEL,
    _LOCKED_DOOR_RESEARCH_EXEMPT_RE,
    _ORDINAL_DOT_RE,
    _SCHOOL_KITA_EXCLUDE_RE,
    _SCHOOL_UNI_RE,
    _SUMMARY_BOILERPLATE_PHRASES,
    _build_summaries,
    _classify_categories,
    _classify_event_sector,
    _classify_sector,
    _classify_tags,
    _clean_summary_text,
    _clean_title_de,
    _compute_confidence,
    _split_german_sentences,
    _translate_city_name_to_en,
    _translate_title_to_en,
)
from .date_parsing import (
    MONTH_NAME_MAP,
    NEGATIVE_DATE_CONTEXT,
    POSITIVE_DATE_CONTEXT,
    TBD_DATE_PATTERNS,
    ParsedDateMatch,
    _JsonLdEventData,
    _SOFT_404_TEXT_RE,
    _SimpleHTMLTextExtractor,
    _extract_jsonld_event_data,
    _normalize_whitespace,
    _parse_iso_datetime,
    _parse_json_ld_events,
    _score_date_context,
    _utc_now_iso,
    clean_html_and_extract_jsonld,
    extract_german_dates,
    extract_german_time_range,
)
from .llm_extractor import (
    GeminiExtractor,
    _extract_event_via_llm,
    _passes_llm_prefilter,
)
from .location import (
    GENERIC_POSTAL_CITY_MAP,
    KNOWN_EXTERNAL_CITIES,
    _HQ_ADDR_CONTEXT_MARKERS,
    _apply_known_tour_location_overrides,
    _extract_address_and_city,
    _extract_german_street_address,
    _extract_jsonld_location,
    _extract_postal_city,
    _extract_street_without_plz,
    _get_city_plugin_optional,
    _infer_venue_name,
    _match_surrounding_town,
    _normalize_surrounding_town,
    _normalize_venue_name,
)
from .models import (
    CityConfig,
    Event,
    RawCandidate,
    RejectedCandidate,
    make_event_id,
)
from .recurring import (
    RECURRING_TOUR_POSITIVE_PATTERNS,
    _HOLIDAY_NO_TOUR_CAVEAT_RE,
    _build_recurring_schedule_summaries,
    _build_recurring_tour_summaries,
    _extract_price_info,
    _has_blanket_no_public_tours,
    _infer_booking_mode,
    _infer_recurrence_weekdays,
    _validate_recurring_tour_eligibility,
    extract_recurring_tour_from_candidate,
)


def extract_event_from_candidate(
    candidate: RawCandidate,
    city_config: CityConfig,
    from_date: date,
    horizon_days: int = 90,
    llm_extractor: Optional[GeminiExtractor] = None,
) -> tuple[Optional[Event], Optional[RejectedCandidate]]:
    """Extract a structured dated `Event` from a `RawCandidate`, or return a `RejectedCandidate`.

    Args:
        candidate: Raw fetched candidate webpage or search hit.
        city_config: Target metro configuration for location/city attribution.
        from_date: Start date of the discovery window (passed to optional LLM).
        horizon_days: Window length in days.
        llm_extractor: Optional GeminiExtractor; falls back to deterministic rules when unavailable.

    Returns:
        Tuple `(event, rejection)` where exactly one element is non-None.
    """
    now_iso = _utc_now_iso()
    raw_source = candidate.raw_content or candidate.snippet
    cleaned_body, jsonld_events, html_title = clean_html_and_extract_jsonld(raw_source)
    if (
        candidate.provider == "direct_html"
        and html_title
        and len(html_title) >= 6
        and not html_title.lower().startswith(("startseite", "home"))
    ):
        title = html_title
    else:
        title = candidate.title or html_title or ""
    snippet_part = candidate.snippet if candidate.raw_content else ""
    combined_text = "\n".join(part for part in (title, snippet_part, cleaned_body) if part).strip()

    if not combined_text:
        return None, RejectedCandidate(candidate.url, title, "empty_content", "No readable text found")

    if llm_extractor is not None and llm_extractor.is_available():
        handled, llm_event, llm_rejection = _extract_event_via_llm(
            candidate, title, combined_text, city_config, from_date, horizon_days, llm_extractor, now_iso
        )
        if handled:
            return llm_event, llm_rejection

    lead_block = f"{title}\n{combined_text[:1500]}"
    for reject_reason, reject_pat in NON_EVENT_REJECT_PATTERNS:
        if reject_pat.search(lead_block):
            return None, RejectedCandidate(
                candidate.url, title, reject_reason, "Matched non-event exclusion pattern"
            )

    open_door_hits = sum(
        1 for pat in OPEN_DOOR_POSITIVE_PATTERNS if pat.search(f"{title}\n{combined_text[:30000]}")
    )
    if open_door_hits == 0 and not jsonld_events:
        return None, RejectedCandidate(
            candidate.url,
            title,
            "not_open_doors_event",
            "No open-doors / behind-the-scenes / open-campus keywords detected",
        )

    jsonld = _extract_jsonld_event_data(jsonld_events)
    start_date_str = jsonld.start_date
    end_date_str = jsonld.end_date
    start_time = jsonld.start_time
    end_time = jsonld.end_time
    date_score = 4.0 if jsonld.start_date else 0.0
    anchor_span: Optional[tuple[int, int]] = None

    if not start_date_str:
        parsed_dates = extract_german_dates(combined_text)
        viable_dates = [d for d in parsed_dates if d.score > -1.0]
        if not viable_dates:
            reason_detail = (
                "Page indicates date is TBD / postponed"
                if TBD_DATE_PATTERNS.search(combined_text)
                else "No explicit full event date (day + month + year) found"
            )
            return None, RejectedCandidate(candidate.url, title, "no_explicit_date", reason_detail)

        best = viable_dates[0]
        start_date_str = best.start_date.isoformat()
        end_date_str = (best.end_date or best.start_date).isoformat()
        date_score = best.score
        anchor_span = best.span

    if not start_time:
        st, et = extract_german_time_range(combined_text, anchor_span)
        start_time = start_time or st
        end_time = end_time or et

    jsonld_loc = jsonld.raw.get("location") if isinstance(jsonld.raw, dict) else None
    venue_name, address, detected_city = _extract_address_and_city(
        combined_text,
        title,
        candidate.url,
        city_config,
        jsonld_loc if isinstance(jsonld_loc, dict) else None,
    )

    raw_title_de = (
        str(jsonld.raw.get("name")).strip() if (jsonld.raw and jsonld.raw.get("name")) else title
    )
    jsonld_desc = str(jsonld.raw.get("description") or "").strip() if jsonld.raw else ""
    title_de = _clean_title_de(raw_title_de, venue_name, combined_text)
    title_en = _translate_title_to_en(title_de, venue_name, city_config)

    classify_text = "\n".join(p for p in (title_de, venue_name, jsonld_desc, combined_text[:4000]) if p)
    categories = _classify_categories(classify_text, candidate.category_hint)
    tags = _classify_tags(classify_text, categories, jsonld_free=jsonld.is_free)

    summary_de, summary_en = _build_summaries(
        title_de=title_de,
        text=jsonld_desc if jsonld.raw else combined_text,
        venue_name=venue_name,
        city=detected_city,
        start_date_str=start_date_str,
        start_time=start_time,
        end_time=end_time,
        categories=categories,
        tags=tags,
        city_config=city_config,
    )

    confidence = _compute_confidence(
        has_jsonld=jsonld.raw is not None,
        date_score=date_score,
        has_time=start_time is not None,
        has_address=address is not None,
        has_raw_content=bool(candidate.raw_content),
        open_door_hits=open_door_hits,
    )
    event_sector = _classify_event_sector(
        f"{title_de}\n{venue_name}\n{combined_text[:1500]}", categories, candidate.sector_hint
    )

    title_venue_block = f"{title_de}\n{venue_name}"
    school_probe_block = (
        f"{title_venue_block}\n{candidate.url}\n{combined_text[:400]}"
        if event_sector == "education_community"
        else f"{title_venue_block}\n{candidate.url}"
    )
    is_locked_door_exempt = event_sector in (
        "water_energy_infra",
        "factory_industry",
        "brewery_food",
        "aviation_transit",
        "emergency_civic",
    ) or bool(_LOCKED_DOOR_RESEARCH_EXEMPT_RE.search(title_venue_block))
    if not is_locked_door_exempt and (
        _SCHOOL_KITA_EXCLUDE_RE.search(school_probe_block)
        or categories == ["school_uni_info_day"]
    ):
        return None, RejectedCandidate(
            candidate.url,
            title_de,
            "school_or_kita_excluded",
            "Excluded by Locked-Door policy (school, Kita, or applicant info day)",
        )

    event = Event(
        id=make_event_id(start_date_str, venue_name, title_de),
        title_de=title_de,
        title_en=title_en,
        summary_de=summary_de,
        summary_en=summary_en,
        start_date=start_date_str,
        end_date=end_date_str or start_date_str,
        start_time=start_time,
        end_time=end_time,
        venue_name=venue_name,
        address=address,
        city=detected_city,
        lat=jsonld.lat,
        lon=jsonld.lon,
        distance_km=None,
        categories=categories,
        tags=tags,
        primary_source_url=candidate.url,
        source_urls=[candidate.url],
        confidence_score=confidence,
        last_checked_at=now_iso,
        schedule_type="dated",
        source_kind="one_off",
        parent_tour_id=None,
        sector=event_sector,
    )
    return event, None


__all__ = [
    "GENERIC_POSTAL_CITY_MAP",
    "GeminiExtractor",
    "KNOWN_EXTERNAL_CITIES",
    "MONTH_NAME_MAP",
    "NEGATIVE_DATE_CONTEXT",
    "NON_EVENT_REJECT_PATTERNS",
    "NO_PUBLIC_TOURS_PATTERNS",
    "OPEN_DOOR_POSITIVE_PATTERNS",
    "POSITIVE_DATE_CONTEXT",
    "ParsedDateMatch",
    "RECURRING_TOUR_POSITIVE_PATTERNS",
    "TBD_DATE_PATTERNS",
    "clean_html_and_extract_jsonld",
    "extract_event_from_candidate",
    "extract_german_dates",
    "extract_german_time_range",
    "extract_recurring_tour_from_candidate",
]
