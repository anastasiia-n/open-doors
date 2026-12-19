"""Year-round & recurring behind-the-scenes tour extraction and weekday recurrence inference."""

from __future__ import annotations

import re
from typing import Optional

from .classification import (
    NON_EVENT_REJECT_PATTERNS,
    NO_PUBLIC_TOURS_PATTERNS,
    _SUMMARY_BOILERPLATE_PHRASES,
    _classify_categories,
    _classify_sector,
    _classify_tags,
    _clean_title_de,
    _split_german_sentences,
    _translate_city_name_to_en,
    _translate_title_to_en,
)
from .date_parsing import (
    TBD_DATE_PATTERNS,
    _SOFT_404_TEXT_RE,
    _utc_now_iso,
    clean_html_and_extract_jsonld,
)
from .location import (
    _apply_known_tour_location_overrides,
    _extract_address_and_city,
)
from .models import (
    CANONICAL_BOOKING_MODES,
    CANONICAL_TAGS,
    CityConfig,
    RawCandidate,
    RecurringTour,
    RejectedCandidate,
    make_recurring_tour_id,
)


RECURRING_TOUR_POSITIVE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:werks?f[üu]hrung(?:en)?|werks?besichtigung(?:en)?|plant\s+(?:guided\s+)?tour)\b", re.IGNORECASE),
    re.compile(r"\b(?:brauereif[üu]hrung(?:en)?|brauereibesichtigung(?:en)?)\b", re.IGNORECASE),
    re.compile(r"\b(?:airport[-\s]?tour(?:en)?|vorfeld[-\s]?tour)\b", re.IGNORECASE),
    re.compile(
        r"\b(?:offene[rn]?\s+f[üu]hrung(?:en)?|f[üu]hrung\s+durch\s+das\s+nationaltheater|"
        r"backstage[-\s]?f[üu]hrung|discover\s+the\s+backstage\s+area|"
        r"tours\s+are\s+given\s+through\s+the\s+national\s+theater|"
        r"theaterf[üu]hrung(?:en)?|feierabend-?f[üu]hrung(?:en)?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:studiof[üu]hrung(?:en)?|campus[-\s]?f[üu]hrung(?:en)?|"
        r"besucherservice.*?campus\s+m[üu]nchen-freimann|besucherservice.*?touren)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:kl[äa]rwerk[\s\S]{0,160}(?:f[üu]hrung|besichtigung|hinter\s+den\s+kulissen)|"
        r"(?:(?:gruppen)?f[üu]hrung(?:en)?|besichtigung(?:en)?|hinter\s+den\s+kulissen)[\s\S]{0,160}kl[äa]rwerk)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:betriebsbesichtigung(?:en)?|kraftwerks?besichtigung|"
        r"geothermie.*?f[üu]hrung|isarwerk.*?besichtigung|"
        r"besichtigungen\s+und\s+veranstaltungen.*?energieerzeugung)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:mvg\s+museum.*?(?:sonntag|ge[öo]ffnet|[öo]ffnungstage))\b", re.IGNORECASE),
    re.compile(
        r"\b(?:baustellenf[üu]hrung(?:en)?|besucherf[üu]hrung(?:en)?|fachf[üu]hrung(?:en)?|"
        r"abendf[üu]hrung(?:en)?|f[üu]hrungen\s+durch\s+das\s+ipp|"
        r"[öo]ffentliche[rn]?\s+f[üu]hrung(?:en)?\s+durch\s+unsere\s+werkstatt|"
        r"get-in-touch|teleskope\s+f[üu]r\s+besucher)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:regelm[äa]ßige\s+f[üu]hrungen|f[üu]hrung(?:en)?\s+buchen|"
        r"online[-\s]?ticketshop.*?f[üu]hrung|erlebnisf[üu]hrung)\b",
        re.IGNORECASE,
    ),
)

_HOLIDAY_NO_TOUR_CAVEAT_RE = re.compile(
    r"(?:wochenend|feiertag|ferien|schließungstag|samstag|sonntag|betriebsruhe|winterpause|"
    r"im\s+(?:november|dezember|januar|februar)\s+20\d{2}|ab\s+(?:dem\s+)?fr[üu]hjahr|"
    r"kinder\s+unter|sicherheitsgr[üu]nden\s+nicht\s+m[öo]glich)",
    re.IGNORECASE,
)


def _infer_recurrence_weekdays(
    text: str,
    booking_mode: str,
    hint: Optional[list[int]] = None,
) -> list[int]:
    """Infer fixed weekly recurrence weekdays (0=Mon..6=Sun) when explicitly stated."""
    if hint is not None:
        return sorted({d for d in hint if isinstance(d, int) and 0 <= d <= 6})
    if booking_mode == "scheduled_open_days":
        if re.search(r"\bjeden\s+samstag\b", text.lower()):
            return [5]
        return []
    low = text.lower()
    if re.search(r"(?:montag\s+bis\s+freitag|mo\s*[–—-]\s*fr\b|mon\s*[–—-]\s*fri\b)", low):
        return [0, 1, 2, 3, 4]
    if re.search(r"jeden\s+montag\s+bis\s+donnerstag[\s\S]{0,80}jeden\s+freitag", low):
        return [0, 1, 2, 3, 4]
    if re.search(r"(?:samstagnachmittags|\bjeden\s+samstag\b)", low):
        return [5]
    if re.search(r"\bjeden\s+mittwoch\b", low):
        return [2]
    if re.search(r"(?:täglich|ganzjährig\s+täglich|jeden\s+tag|daily\s+tours)", low):
        return [0, 1, 2, 3, 4, 5, 6]
    return []


def _infer_booking_mode(text: str, booking_mode_hint: Optional[str] = None) -> str:
    if booking_mode_hint in CANONICAL_BOOKING_MODES:
        return booking_mode_hint
    low = text.lower()
    if any(
        kw in low
        for kw in (
            "ausgewählten sonntagen",
            "zweimal monatlich",
            "mvg museum",
            "scheduled_open_days",
            "jeden samstag um 14:00",
            "anmeldefenster",
            "zwei wochen vor dem termin",
            "einmal monatlich an festen tagen",
        )
    ):
        return "scheduled_open_days"
    if any(
        kw in low
        for kw in (
            "schulkontakt",
            "gruppenanfrage",
            "gruppenführung",
            "auf anfrage",
            "vorherige anmeldung",
            "vorheriger terminabsprache",
            "telefonisch oder per email",
            "telefonisch oder schriftlich",
            "volkshochschule",
            "mvhs",
            "kooperation",
        )
    ) and not any(
        kw in low
        for kw in (
            "online-ticketshop",
            "offene führung",
            "airport-touren",
            "jetzt ticket buchen",
            "münchen ticket",
            "theaterführung",
        )
    ):
        return "group_request"
    if any(
        kw in low
        for kw in (
            "online-ticketshop",
            "online buchen",
            "online-buchung",
            "tickets buchen",
            "jetzt ticket buchen",
            "offene führungen",
            "offene führung",
            "jetzt buchen",
            "airport-touren",
            "münchen ticket",
        )
    ):
        return "online_booking"
    if "öffnungstage" in low:
        return "scheduled_open_days"
    return "online_booking"


def _extract_price_info(text: str, price_hint: Optional[str] = None) -> Optional[str]:
    if price_hint:
        return price_hint
    low = text.lower()
    match = re.search(r"(?:ca\.\s*)?(\d{1,3}(?:[.,]\d{2})?)\s*(?:€|euro|eur)\b", text, re.IGNORECASE)
    if match:
        val = float(match.group(1).replace(",", "."))
        ctx = text[max(0, match.start() - 60) : min(len(text), match.end() + 60)].lower()
        if val >= 100.0 and any(k in ctx for k in ("exklusiv", "gruppe", "pauschal", "privat")):
            return "Paid ticket (open & private group tours)"
        return f"~{match.group(1)} €"
    if any(kw in low for kw in ("kostenlos", "kostenfrei", "eintritt frei", "kostenfreies angebot")):
        return "Free (or small partner fee)" if ("vhs" in low or "volkshochschule" in low) else "Free"
    if any(
        kw in low for kw in ("ticketshop", "tickets", "eintritt", "buchbar", "offene führung", "airport-touren")
    ):
        return "Paid ticket (see official booking page)"
    return None


def _build_recurring_schedule_summaries(
    text: str,
    booking_mode: str,
    hint_de: Optional[str],
    hint_en: Optional[str],
) -> tuple[str, str]:
    if hint_de and hint_en:
        return hint_de, hint_en
    low = text.lower()
    if booking_mode == "scheduled_open_days":
        return (
            hint_de or "Regelmäßige ausgewählte Öffnungstage (siehe offiziellen Kalender)",
            hint_en or "Open on scheduled recurring public days (check official calendar)",
        )
    if booking_mode == "group_request":
        return (
            hint_de
            or "Führungen nach vorheriger Anmeldung / Gruppenanfrage bzw. über Partner (z. B. VHS)",
            hint_en
            or "Guided tours by advance registration, group request, or partner schedule (e.g. VHS)",
        )
    if "montag bis freitag" in low or "mo–fr" in low:
        return (
            hint_de or "Regelmäßige öffentliche Führungen (i. d. R. Mo–Fr) mit Online-Buchung",
            hint_en or "Regular public guided tours (typically Mon–Fri) with online ticket booking",
        )
    return (
        hint_de or "Ganzjährig regelmäßig buchbare öffentliche Führungen (Online-Buchung)",
        hint_en or "Year-round bookable public behind-the-scenes tours (online booking)",
    )


def _has_blanket_no_public_tours(text: str) -> bool:
    """Return True if the page states public tours are NOT offered at all (ignoring holiday caveats)."""
    low_scope = text[:15000]
    has_active_booking = bool(
        re.search(r"\b(?:offene\s+f[üu]hrung(?:en)?|online-ticketshop|ticketpreise|tickets\s+buchen)\b", low_scope, re.I)
    )
    for match in NO_PUBLIC_TOURS_PATTERNS.finditer(low_scope):
        ctx = low_scope[max(0, match.start() - 120) : min(len(low_scope), match.end() + 80)]
        if _HOLIDAY_NO_TOUR_CAVEAT_RE.search(ctx):
            continue
        if has_active_booking and "keine öffentlichen" not in match.group(0).lower():
            continue
        return True
    return False


def _validate_recurring_tour_eligibility(
    candidate: RawCandidate,
    title: str,
    combined_text: str,
) -> tuple[Optional[RejectedCandidate], bool, int]:
    """Validate that a candidate is a real active year-round tour (not TBD, 404, or closed to public)."""
    # News headlines / RSS redirects (e.g. Google News) are announcements, not official recurring tour pages.
    if candidate.provider == "google_news_rss" or "news.google.com" in candidate.url.lower():
        return (
            RejectedCandidate(
                candidate.url,
                title,
                "not_recurring_tour",
                "News RSS headline is not an official year-round recurring tour page",
            ),
            False,
            0,
        )

    if _SOFT_404_TEXT_RE.search(combined_text[:2000]):
        return (
            RejectedCandidate(
                candidate.url,
                title,
                "soft_404",
                "Page renders a 404 / page-not-found error",
            ),
            False,
            0,
        )

    if _has_blanket_no_public_tours(combined_text):
        return (
            RejectedCandidate(
                candidate.url,
                title,
                "no_public_tours",
                "Facility explicitly states that no public tours are offered",
            ),
            False,
            0,
        )

    recurring_hits = sum(
        1 for pat in RECURRING_TOUR_POSITIVE_PATTERNS if pat.search(combined_text[:30000])
    )
    is_explicit = candidate.schedule_hint in ("recurring", "both")

    if TBD_DATE_PATTERNS.search(combined_text[:3000]) and recurring_hits == 0:
        return (
            RejectedCandidate(
                candidate.url,
                title,
                "no_explicit_date",
                "Postponed/TBD one-off event with no active recurring tour program",
            ),
            is_explicit,
            recurring_hits,
        )

    if recurring_hits == 0:
        return (
            RejectedCandidate(
                candidate.url,
                title,
                "not_recurring_tour",
                "No verified recurring behind-the-scenes tour signals",
            ),
            is_explicit,
            recurring_hits,
        )

    # Prevent undated annual one-off pages (e.g., "TUM Open Campus 2027") from leaking into tours.
    if not is_explicit and re.search(
        r"\b(?:open\s+campus|campustag|studieninfotag|tag\s+der\s+offenen\s+t[üu]r|202\d)\b",
        f"{title} {candidate.url}",
        re.IGNORECASE,
    ):
        return (
            RejectedCandidate(
                candidate.url,
                title,
                "not_recurring_tour",
                "Annual/one-off event page without explicit date (not a year-round recurring tour)",
            ),
            is_explicit,
            recurring_hits,
        )

    lead_block = f"{title}\n{combined_text[:1500]}"
    for reject_reason, reject_pat in NON_EVENT_REJECT_PATTERNS:
        if reject_pat.search(lead_block):
            return (
                RejectedCandidate(
                    candidate.url, title, reject_reason, "Matched non-tour exclusion pattern"
                ),
                is_explicit,
                recurring_hits,
            )

    return None, is_explicit, recurring_hits


def _build_recurring_tour_summaries(
    title_de: str,
    venue_name: str,
    detected_city: str,
    sector: str,
    sched_de: str,
    sched_en: str,
    price_info: Optional[str],
    combined_text: str,
    city_config: Optional[CityConfig] = None,
) -> tuple[str, str]:
    tour_keywords = (
        "führung",
        "kulissen",
        "besichtigung",
        "werk",
        "brauerei",
        "klärwerk",
        "museum",
        "airport",
        "nationaltheater",
        "geothermie",
        "kraftwerk",
        "studio",
        "backstage",
        "tours",
    )
    tour_skip = _SUMMARY_BOILERPLATE_PHRASES + (
        "warenkorb",
        "konfigurator",
        " | ",
        "mein br",
        "zur startseite",
        "pdf •",
    )
    sentences = _split_german_sentences(combined_text)
    good_de = [
        s
        for s in sentences
        if 35 <= len(s) <= 280
        and not any(skip in s.lower() for skip in tour_skip)
        and any(kw in s.lower() for kw in tour_keywords)
    ][:2]
    summary_de = (
        " ".join(good_de)[:380]
        if good_de
        else f"{title_de} ({venue_name}, {detected_city}): {sched_de}"
    )

    sector_en = {
        "water_energy_infra": "water & energy infrastructure",
        "factory_industry": "industrial factory",
        "brewery_food": "brewery",
        "aviation_transit": "aviation & public transit",
        "media_culture": "media & culture",
        "emergency_civic": "emergency & civic services",
        "science_research": "science & research",
    }.get(sector, "behind-the-scenes")
    city_en = _translate_city_name_to_en(detected_city, city_config)
    price_part = f" Pricing: {price_info}." if price_info else ""
    summary_en = (
        f"Year-round {sector_en} behind-the-scenes visit at {venue_name} ({city_en}). "
        f"{sched_en}.{price_part}"
    )
    return summary_de, summary_en


def extract_recurring_tour_from_candidate(
    candidate: RawCandidate,
    city_config: CityConfig,
) -> tuple[Optional[RecurringTour], Optional[RejectedCandidate]]:
    """Strictly verify and extract a year-round / recurring behind-the-scenes visit.

    Does not accept postponed/TBD one-off open-day pages (like DWD or Hofgartenfest)
    or facilities that explicitly state no public tours are offered (like MHKW Nord).

    Args:
        candidate: Raw fetched candidate webpage or snapshot entry.
        city_config: Target metro configuration for location extraction.

    Returns:
        Tuple `(tour, rejection)` where exactly one element is non-None.
    """
    now_iso = _utc_now_iso()
    raw_source = candidate.raw_content or candidate.snippet
    cleaned_body, _, html_title = clean_html_and_extract_jsonld(raw_source)
    title = candidate.title or html_title or ""
    snippet_part = candidate.snippet if candidate.raw_content else ""
    combined_text = "\n".join(part for part in (title, snippet_part, cleaned_body) if part).strip()

    if not combined_text:
        return None, RejectedCandidate(candidate.url, title, "empty_content", "No readable text found")

    rejection, is_explicit, recurring_hits = _validate_recurring_tour_eligibility(
        candidate, title, combined_text
    )
    if rejection is not None:
        return None, rejection

    venue_name, address, detected_city = _extract_address_and_city(
        combined_text, title, candidate.url, city_config, None
    )
    address, detected_city = _apply_known_tour_location_overrides(
        title, candidate.url, combined_text, address, detected_city, city_config
    )

    sector = _classify_sector(f"{title}\n{combined_text[:15000]}", candidate.sector_hint)
    booking_mode = _infer_booking_mode(combined_text[:15000], candidate.booking_mode_hint)
    price_info = _extract_price_info(combined_text[:15000], candidate.price_info)
    sched_de, sched_en = _build_recurring_schedule_summaries(
        combined_text[:15000],
        booking_mode,
        candidate.schedule_summary_de,
        candidate.schedule_summary_en,
    )

    title_de = _clean_title_de(title, venue_name, combined_text)
    title_en = _translate_title_to_en(title_de, venue_name, city_config)

    categories = _classify_categories(
        f"{title_de}\n{combined_text[:6000]}",
        candidate.category_hint or "behind_the_scenes_tour",
        is_recurring_tour=True,
    )
    if "behind_the_scenes_tour" not in categories and sector != "aviation_transit":
        categories = ["behind_the_scenes_tour"] + [
            c for c in categories if c != "behind_the_scenes_tour"
        ]

    tags = _classify_tags(f"{title_de}\n{combined_text[:15000]}", categories)
    if booking_mode in ("online_booking", "group_request") and "registration_required" not in tags:
        tags = ["registration_required"] + tags
    if price_info and price_info.lower().startswith("free") and "free_entry" not in tags:
        tags.append("free_entry")
    tags = [t for t in CANONICAL_TAGS if t in tags]

    summary_de, summary_en = _build_recurring_tour_summaries(
        title_de,
        venue_name,
        detected_city,
        sector,
        sched_de,
        sched_en,
        price_info,
        combined_text,
        city_config=city_config,
    )
    recurrence_weekdays = _infer_recurrence_weekdays(
        f"{combined_text[:15000]}\n{sched_de}\n{sched_en}",
        booking_mode,
        candidate.recurrence_weekdays,
    )

    conf = (
        0.72
        + (0.12 if is_explicit else 0.0)
        + (0.06 if recurring_hits >= 1 else 0.0)
        + (0.05 if address else 0.0)
    )
    tour = RecurringTour(
        id=make_recurring_tour_id(venue_name, sector, title_de),
        title_de=title_de,
        title_en=title_en,
        summary_de=summary_de,
        summary_en=summary_en,
        schedule_summary_de=sched_de,
        schedule_summary_en=sched_en,
        booking_mode=booking_mode,
        price_info=price_info,
        sector=sector,
        venue_name=venue_name,
        address=address,
        city=detected_city,
        lat=None,
        lon=None,
        distance_km=None,
        categories=categories,
        tags=tags,
        primary_source_url=candidate.url,
        source_urls=[candidate.url],
        confidence_score=round(min(0.98, conf), 2),
        last_checked_at=now_iso,
        schedule_type="recurring",
        recurrence_weekdays=recurrence_weekdays,
        upcoming_dates=[],
    )
    return tour, None
