"""MVHS (`mvhs.de`) behind-the-scenes public tour listing parser."""

from __future__ import annotations

import re
from typing import Optional
from urllib.parse import urljoin

try:
    from bs4 import BeautifulSoup  # type: ignore
except ImportError:  # pragma: no cover
    BeautifulSoup = None

from collector.extract import (
    KNOWN_EXTERNAL_CITIES,
    _classify_event_sector,
    _clean_summary_text,
    _extract_address_and_city,
    _translate_title_to_en,
    clean_html_and_extract_jsonld,
    extract_german_dates,
    extract_german_time_range,
)
from collector.models import CityConfig, Event, make_event_id

from .locations import _utc_now_iso


_MVHS_COURSE_CODE_RE = re.compile(r"\b([A-Z]\d{6})\b")
_MVHS_HREF_CODE_RE = re.compile(r"-460-C-([A-Z]\d{5,7})\b", re.IGNORECASE)
_MVHS_BEHIND_SCENES_RE = re.compile(
    r"(?:f[üu]hrung|hinter\s+den\s+kulissen|hinter\s+die\s+kulissen|brauerei|b[äa]ckerei|"
    r"kl[äa]rwerk|heizkraftwerk|geothermie|rundfunk|studio|museum|baustellen|werksf[üu]hrung|swm|"
    r"offene\s+werkst[äa]tten|atelierbesuch|[öo]ffnet.*?t[üu]ren|info-tour|maxlab|experimentieren|"
    r"besuch\s+(?:im|des|bei)|einblick\s+in)",
    re.IGNORECASE,
)
_MVHS_NON_TOUR_TYPE_RE = re.compile(
    r"\b(?:ausstellung|dokumentarfilm|film|kochkurs|vortrag|lesung|konzert|theater)\b",
    re.IGNORECASE,
)
_MVHS_NON_TOUR_TITLE_RE = re.compile(
    r"^(?:ausstellung:|dokumentarfilm:|rendezvous\s+am\s+kochtopf|ein\s+blick\s+in\s+die\s+stadt|"
    r"m[üu]nchens\s+kleinstes\s+opernhaus|„so\s+wohnen\s+wir“|so\s+wohnen\s+wir|"
    r"historischer\s+rundgang|klarenbeek\s*&\s*dros)",
    re.IGNORECASE,
)
# Locked-Door Test filter for MVHS: reject MVHS self-promo branch/classroom tours and
# social-service / retirement / volunteering / hospice info sessions that are not
# restricted-access physical behind-the-scenes visits.
_MVHS_LOCKED_DOOR_REJECT_RE = re.compile(
    r"(?:die\s+m[üu]nchner\s+volkshochschule\s+in\b|"
    r"mvhs\s+im\s+(?:norden|s[üu]den|osten|westen)\s+stellt\s+sich\s+vor|"
    r"st\.?-?martin-?spital|"
    r"fokus\s+ruhestand|"
    r"engagement\s+in\s+einer\s+tour|"
    r"wohnen\s+im\s+alter|"
    r"gemeinschaftszentrum[s]?\s+f[üu]r\s+integriertes\s+wohnen|"
    r"sozialb[üu]rgerhaus|"
    r"hospizidee|christophorus-?haus)",
    re.IGNORECASE,
)

_KNOWN_MVHS_VENUES: tuple[tuple[str, str, str, str], ...] = (
    (
        "geothermie-heizkraftwerk sauerlach",
        "SWM Geothermie-Heizkraftwerk Sauerlach",
        "Geothermie-Heizkraftwerk, 82054 Sauerlach",
        "Sauerlach",
    ),
    (
        "heizkraftwerk sauerlach",
        "SWM Geothermie-Heizkraftwerk Sauerlach",
        "Geothermie-Heizkraftwerk, 82054 Sauerlach",
        "Sauerlach",
    ),
    (
        "klärwerk gut großlappen",
        "Klärwerk Gut Großlappen (Münchner Stadtentwässerung)",
        "Freisinger Landstraße 187, 80939 München",
        "München",
    ),
    (
        "klärwerk großlappen",
        "Klärwerk Gut Großlappen (Münchner Stadtentwässerung)",
        "Freisinger Landstraße 187, 80939 München",
        "München",
    ),
    (
        "bayerischen rundfunk",
        "Bayerischer Rundfunk (BR) – Campus Freimann",
        "Floriansmühlstraße 60, 80939 München",
        "München",
    ),
    (
        "bayerischer rundfunk",
        "Bayerischer Rundfunk (BR) – Campus Freimann",
        "Floriansmühlstraße 60, 80939 München",
        "München",
    ),
    (
        "haidbräu",
        "HaidBräu (AWO-Brauerei Fröttmaning)",
        "80939 München-Fröttmaning",
        "München",
    ),
    (
        "korncraft",
        "Korncraft Mikrobrauerei Feldmoching",
        "80995 München-Feldmoching",
        "München",
    ),
    (
        "hofpfisterei",
        "Hofpfisterei München (Maxvorstadt)",
        "Kreittmayrstraße 5, 80335 München",
        "München",
    ),
    (
        "naturkundemuseum bayern",
        "Neues Naturkundemuseum Bayern (Nymphenburg)",
        "Menzinger Straße 67, 80638 München",
        "München",
    ),
    (
        "maxlab",
        "MaxLab – Max-Planck-Institute Martinsried",
        "Am Klopferspitz 18, 82152 Planegg-Martinsried",
        "Planegg-Martinsried",
    ),
    (
        "st.-martin-spital",
        "St.-Martin-Spital (Obergiesing)",
        "St.-Martin-Straße 2, 81541 München",
        "München",
    ),
    (
        "haus der eigenarbeit",
        "Haus der Eigenarbeit (HEi)",
        "Wörthstraße 42, 81667 München",
        "München",
    ),
    (
        "rex-kino",
        "Rex-Filmtheater (Laim)",
        "Agricolaplatz 1, 80687 München",
        "München",
    ),
    (
        "tum archiv",
        "TUM Archiv (Maxvorstadt)",
        "Arcisstraße 21, 80333 München",
        "München",
    ),
    (
        "fwu",
        "FWU – Institut für Film und Bild (Grünwald)",
        "Bavariafilmplatz 3, 82031 Grünwald",
        "Grünwald",
    ),
    (
        "neuhauser trafo",
        "Neuhauser Trafo",
        "Nymphenburger Straße 171a, 80634 München",
        "München",
    ),
    (
        "wat-thai",
        "Wat-Thai-Kloster (Ramersdorf)",
        "Bad-Schachener-Straße 28, 81671 München",
        "München",
    ),
    (
        "archiv des erzbistums",
        "Archiv des Erzbistums München und Freising",
        "Karmeliterstraße 1, 80333 München",
        "München",
    ),
    (
        "man truck",
        "MAN Truck & Bus Werk München",
        "Dachauer Str. 570, 80995 München",
        "München",
    ),
    (
        "flughafen münchen",
        "Flughafen München",
        "Nordallee 25, 85356 München-Flughafen",
        "Flughafen München",
    ),
    (
        "staatsoper",
        "Bayerische Staatsoper / Nationaltheater",
        "Max-Joseph-Platz 2, 80539 München",
        "München",
    ),
)


def _split_mvhs_course_blocks(cleaned_text: str) -> list[str]:
    """Split an MVHS course listing page into individual course blocks."""
    if "\n---\n" in cleaned_text:
        blocks = [b.strip() for b in cleaned_text.split("\n---\n") if b.strip()]
        if len(blocks) > 1:
            return blocks

    heading_blocks = [b.strip() for b in re.split(r"(?m)^(?=#{2,4}\s+)", cleaned_text) if b.strip()]
    if len(heading_blocks) > 1:
        return heading_blocks

    grouped: list[str] = []
    current: list[str] = []
    for line in cleaned_text.splitlines():
        if (
            _MVHS_COURSE_CODE_RE.search(line)
            and current
            and any(_MVHS_COURSE_CODE_RE.search(x) for x in current)
        ):
            grouped.append("\n".join(current))
            current = [line]
        else:
            current.append(line)
    if current:
        grouped.append("\n".join(current))
    return grouped


def _infer_mvhs_venue_and_location(
    block: str,
    title_de: str,
    city_config: CityConfig,
) -> tuple[str, Optional[str], str]:
    """Extract `(venue_name, address, city)` for MVHS behind-the-scenes courses."""
    low = f"{title_de}\n{block}".lower()
    for needle, venue, addr, city in _KNOWN_MVHS_VENUES:
        if needle in low:
            return venue, addr, city
    return _extract_address_and_city(block, title_de, "https://www.mvhs.de", city_config, None)


def _extract_mvhs_title_and_url(
    block: str,
    source_url: str,
) -> tuple[str, Optional[str], str]:
    heading_m = re.search(r"(?m)^#{1,4}\s+(.+)$", block)
    first_line = (
        heading_m.group(1).strip(" #*-•") if heading_m else block.splitlines()[0].strip(" #*-•")
    )
    title_de = re.sub(r"^(?:Kurs\s*:\s*)", "", first_line, flags=re.IGNORECASE).strip()
    if len(title_de) < 5:
        title_de = "MVHS Führung – Hinter den Kulissen"

    code_m = _MVHS_COURSE_CODE_RE.search(block)
    course_code = code_m.group(1) if code_m else None

    event_url = source_url
    if course_code and course_code.lower() not in source_url.lower():
        sep = "&" if "?" in source_url else "?"
        event_url = f"{source_url}{sep}kurs={course_code}"

    url_m = re.search(r"https?://[^\s)\]>]+mvhs\.de[^\s)\]>]*", block)
    if url_m:
        event_url = url_m.group(0).rstrip(".,;)")

    return title_de, course_code, event_url


def _classify_mvhs_sector(block: str, title_de: str, venue_name: str) -> str:
    low = f"{title_de}\n{venue_name}\n{block}".lower()
    if any(kw in low for kw in ("bäckerei", "hofpfisterei", "kaffeerösterei", "brauerei", "bräu", "korncraft")):
        return "brewery_food"
    if any(kw in low for kw in ("polizeinotruf", "nothilfeeinrichtungen", "sozialbürgerhaus", "feuerwehr", "polizei")):
        return "emergency_civic"
    if any(kw in low for kw in ("naturkundemuseum", "maxlab", "forschungs", "wissenschaft", "sternwarte")):
        return "science_research"
    if any(
        kw in low
        for kw in (
            "atelier",
            "kino",
            "filmtheater",
            "archiv",
            "moschee",
            "kloster",
            "trafo",
            "eigenarbeit",
            "fwu",
            "opernhaus",
            "museum",
            "theater",
            "rundfunk",
        )
    ):
        return "media_culture"
    return _classify_event_sector(low, ["behind_the_scenes_tour"])


def _detect_external_city_in_title(title: str, city_config: CityConfig) -> Optional[str]:
    local_tokens = {city_config.slug.lower(), city_config.name_de.lower(), city_config.name_en.lower()}
    for ext_city in KNOWN_EXTERNAL_CITIES:
        if ext_city.lower() in local_tokens:
            continue
        if re.search(rf"\b{re.escape(ext_city)}\b", title, re.IGNORECASE):
            return ext_city
    return None


def _build_mvhs_event(
    *,
    title_de: str,
    description_de: str,
    event_url: str,
    course_code: Optional[str],
    fee_text: Optional[str],
    is_free: bool,
    iso_date: str,
    end_date: str,
    start_time: Optional[str],
    end_time: Optional[str],
    venue_name: str,
    address: Optional[str],
    detected_city: str,
    sector: str,
    kid_friendly: bool,
    city_config: CityConfig,
    now_iso: str,
) -> Event:
    fee_note_de = f" Gebühr: {fee_text}." if fee_text else ""
    fee_note_en = f" MVHS fee: {fee_text}." if fee_text else ""
    code_note = f" (MVHS {course_code})" if course_code else ""

    tags = ["registration_required"]
    if is_free:
        tags.append("free_entry")
    if kid_friendly:
        tags.append("kid_friendly")

    display_title_de = title_de if "mvhs" in title_de.lower() else f"{title_de} (MVHS)"
    display_title_en = _translate_title_to_en(display_title_de, venue_name, city_config)

    clean_desc = _clean_summary_text(description_de)
    if clean_desc.lower().startswith(title_de.lower()):
        trimmed = clean_desc[len(title_de) :].lstrip(" :–—-.")
        if len(trimmed) >= 30:
            clean_desc = trimmed
    summary_de = clean_desc[:360]
    if fee_note_de and fee_note_de.strip() not in summary_de:
        summary_de = (summary_de + fee_note_de)[:380]

    city_en = (
        city_config.name_en
        if detected_city.lower() in ("münchen", "muenchen")
        else detected_city
    )
    time_en = (
        f" ({start_time}–{end_time})"
        if start_time and end_time
        else (f" (starting {start_time})" if start_time else "")
    )
    summary_en = (
        f"Public behind-the-scenes guided tour via Munich Adult Education Center{code_note} "
        f"at {venue_name} ({city_en}) on {iso_date}{time_en}.{fee_note_en} "
        "Advance registration via mvhs.de required."
    )
    return Event(
        id=make_event_id(iso_date, venue_name, display_title_de),
        title_de=display_title_de,
        title_en=display_title_en,
        summary_de=summary_de,
        summary_en=summary_en,
        start_date=iso_date,
        end_date=end_date,
        start_time=start_time,
        end_time=end_time,
        venue_name=venue_name,
        address=address,
        city=detected_city,
        lat=None,
        lon=None,
        distance_km=None,
        categories=["behind_the_scenes_tour"],
        tags=tags,
        primary_source_url=event_url,
        source_urls=[event_url],
        confidence_score=0.92,
        last_checked_at=now_iso,
        schedule_type="dated",
        source_kind="recurring_instance",
        parent_tour_id=None,
        sector=sector,
    )


def _parse_mvhs_html_cards(
    raw_html: str,
    source_url: str,
    city_config: CityConfig,
    now_iso: str,
) -> Optional[list[Event]]:
    """Parse real `mvhs.de` HTML course cards (`div.course-item`) with genuine detail links."""
    if BeautifulSoup is None or "course-item" not in raw_html:
        return None
    soup = BeautifulSoup(raw_html, "html.parser")
    cards = soup.select("div.course-item")
    if not cards:
        return None

    events: list[Event] = []
    seen_keys: set[tuple[str, str]] = set()

    for card in cards:
        title_el = card.select_one(".course-title")
        if title_el is None:
            continue
        sub_el = title_el.select_one(".course-subtitle")
        subtitle = re.sub(r"\s+", " ", sub_el.get_text(" ", strip=True)) if sub_el else ""
        if sub_el is not None:
            sub_el.extract()
        main_title = re.sub(r"\s+", " ", title_el.get_text(" ", strip=True))
        title_de = f"{main_title} – {subtitle}" if (subtitle and subtitle.lower() not in main_title.lower()) else main_title
        title_de = re.sub(r"\s+", " ", title_de).strip(" –-:")
        if len(title_de) < 5 or _MVHS_NON_TOUR_TITLE_RE.search(title_de) or _MVHS_LOCKED_DOOR_REJECT_RE.search(title_de):
            continue

        link_el = card.find("a", href=re.compile(r"/kurse/.*-460-C-[A-Z]\d+", re.IGNORECASE))
        if link_el is None:
            link_el = card.select_one("a.card-list-item[href]")
        href = (link_el.get("href") or "").strip() if link_el else ""
        event_url = urljoin("https://www.mvhs.de", href) if href and not href.startswith("#") else source_url

        code_el = card.select_one(".course-id")
        code_text = code_el.get_text(" ", strip=True) if code_el else ""
        code_m = _MVHS_COURSE_CODE_RE.search(code_text) or _MVHS_HREF_CODE_RE.search(event_url)
        course_code = code_m.group(1).upper() if code_m else None

        date_el = card.select_one(".course-list-item-date")
        times_el = card.select_one(".course-list-item-dates")
        loc_el = card.select_one(".course-list-item-location")
        desc_el = card.select_one(".course-content")

        date_str = date_el.get_text(" ", strip=True) if date_el else ""
        times_str = times_el.get_text(" ", strip=True) if times_el else ""
        district_str = re.sub(r"\s+", " ", loc_el.get_text(" ", strip=True)) if loc_el else ""
        desc_str = re.sub(r"\s+", " ", desc_el.get_text(" ", strip=True)) if desc_el else ""

        event_type = ""
        fee_text: Optional[str] = None
        is_free = False
        for item in card.select(".list-group-item"):
            item_txt = re.sub(r"\s+", " ", item.get_text(" ", strip=True))
            if "veranstaltungstyp:" in item_txt.lower():
                event_type = item_txt.split(":", 1)[1].strip()
            elif "gebühr:" in item_txt.lower():
                fee_raw = item_txt.split(":", 1)[1].strip()
                if any(k in fee_raw.lower() for k in ("gebührenfrei", "kostenlos", "kostenfrei")):
                    is_free = True
                else:
                    fee_m = re.search(r"(\d{1,3}(?:[.,]\d{2})?)\s*€", fee_raw)
                    if fee_m:
                        fee_text = f"{fee_m.group(1)} €"

        # Exclude non-tour lectures/films/exhibitions unless explicitly a guided tour/behind-the-scenes visit.
        if event_type and _MVHS_NON_TOUR_TYPE_RE.search(event_type):
            if not re.search(r"f[üu]hrung|hinter\s+den\s+kulissen|atelierbesuch|offene\s+werkst[äa]tten", title_de, re.I):
                continue

        combined_card_text = f"{title_de}\n{desc_str}\n{event_type}"
        if _MVHS_LOCKED_DOOR_REJECT_RE.search(combined_card_text):
            continue
        if not _MVHS_BEHIND_SCENES_RE.search(combined_card_text):
            continue

        dates = extract_german_dates(date_str)
        if not dates:
            continue
        date_match = dates[0]
        iso_date = date_match.start_date.isoformat()
        dedup_key = (iso_date, course_code or title_de.lower())
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        start_time, end_time = extract_german_time_range(f"{times_str} {desc_str}")
        if not start_time:
            tm = re.search(r"\b(\d{1,2}):(\d{2})\s*Uhr", times_str, re.IGNORECASE)
            if tm:
                start_time = f"{int(tm.group(1)):02d}:{int(tm.group(2)):02d}"

        ext_city = _detect_external_city_in_title(title_de, city_config)
        # "Erzbistum München und Freising" is located in Munich Altstadt, not Freising.
        if ext_city and "erzbistum" in title_de.lower():
            ext_city = None

        if ext_city:
            venue_name = main_title
            address = None
            detected_city = ext_city
        else:
            known_match = None
            low_card = f"{title_de}\n{district_str}\n{desc_str}".lower()
            for needle, k_venue, k_addr, k_city in _KNOWN_MVHS_VENUES:
                if needle in low_card:
                    known_match = (k_venue, k_addr, k_city)
                    break

            if known_match is not None:
                venue_name, address, detected_city = known_match
            else:
                # Use the card's main title (or subtitle if main title is generic "Hinter den Kulissen").
                base_venue = (
                    subtitle
                    if (subtitle and main_title.strip().lower() in ("hinter den kulissen", "anlaufstelle in schwierigen lebenslagen"))
                    else main_title
                )
                venue_name = re.sub(
                    r"^(?:Hinter\s+den\s+Kulissen\s*[:–—-]\s*|Besuch\s+(?:im|des|der)\s+|kurz&gut:\s*)",
                    "",
                    base_venue,
                    flags=re.IGNORECASE,
                ).strip() or base_venue
                address = None
                detected_city = city_config.name_de
                if district_str and not district_str.lower().startswith("treffpunkt"):
                    dist_low = district_str.lower()
                    if dist_low in (
                        "grünwald",
                        "martinsried",
                        "sauerlach",
                        "garching",
                        "planegg",
                        "dachau",
                        "haar",
                        "ottobrunn",
                        "neubiberg",
                    ):
                        address = district_str
                        detected_city = "Planegg-Martinsried" if dist_low == "martinsried" else district_str
                    elif dist_low not in ("münchen", "muenchen", "munich"):
                        address = f"München-{district_str}"
                    else:
                        # Check if a Munich neighborhood is mentioned in the title (e.g., Freiham, Riem).
                        for nb in ("freiham", "riem", "bogenhausen", "pasing", "sendling", "schwabing", "haidhausen", "laim", "nymphenburg", "milbertshofen", "obergiesing"):
                            if nb in low_card:
                                address = f"München-{nb.capitalize()}"
                                break

        sector = _classify_mvhs_sector(combined_card_text, title_de, venue_name)
        kid_friendly = any(kw in combined_card_text.lower() for kw in ("kinder", "familien"))
        events.append(
            _build_mvhs_event(
                title_de=title_de,
                description_de=desc_str or title_de,
                event_url=event_url,
                course_code=course_code,
                fee_text=fee_text,
                is_free=is_free,
                iso_date=iso_date,
                end_date=(date_match.end_date or date_match.start_date).isoformat(),
                start_time=start_time,
                end_time=end_time,
                venue_name=venue_name,
                address=address,
                detected_city=detected_city,
                sector=sector,
                kid_friendly=kid_friendly,
                city_config=city_config,
                now_iso=now_iso,
            )
        )

    return events


def parse_mvhs_tour_listings(
    html_or_text: str,
    source_url: str,
    city_config: CityConfig,
) -> list[Event]:
    """Parse MVHS (`mvhs.de`) behind-the-scenes public tour listings into concrete Event records."""
    now_iso = _utc_now_iso()
    html_events = _parse_mvhs_html_cards(html_or_text, source_url, city_config, now_iso)
    if html_events is not None:
        return html_events

    cleaned_text, _, _ = clean_html_and_extract_jsonld(html_or_text)
    if not cleaned_text:
        return []

    events: list[Event] = []
    for block in _split_mvhs_course_blocks(cleaned_text):
        if _MVHS_LOCKED_DOOR_REJECT_RE.search(block):
            continue
        if not _MVHS_BEHIND_SCENES_RE.search(block):
            continue
        dates = extract_german_dates(block)
        if not dates:
            continue

        title_de, course_code, event_url = _extract_mvhs_title_and_url(block, source_url)
        if _MVHS_NON_TOUR_TITLE_RE.search(title_de) or _MVHS_LOCKED_DOOR_REJECT_RE.search(title_de):
            continue
        venue_name, address, detected_city = _infer_mvhs_venue_and_location(
            block, title_de, city_config
        )
        sector = _classify_mvhs_sector(block, title_de, venue_name)

        fee_m = re.search(r"(\d{1,3}(?:[.,]\d{2})?)\s*€", block)
        fee_text = f"{fee_m.group(1)} €" if fee_m else None
        low_block = block.lower()
        is_free = any(kw in low_block for kw in ("kostenlos", "kostenfrei", "eintritt frei", "gebührenfrei"))
        kid_friendly = any(kw in low_block for kw in ("kinder", "familien"))

        # Remove leading Markdown heading line from prose summary so `## Title` never leaks.
        body_lines = [ln for ln in block.splitlines() if not re.match(r"^\s*#{1,4}\s+", ln)]
        desc_de = " ".join(body_lines).strip() or block

        seen_dates: set[str] = set()
        for date_match in dates:
            iso_date = date_match.start_date.isoformat()
            if iso_date in seen_dates:
                continue
            seen_dates.add(iso_date)
            start_time, end_time = extract_german_time_range(block, date_match.span)
            events.append(
                _build_mvhs_event(
                    title_de=title_de,
                    description_de=desc_de,
                    event_url=event_url,
                    course_code=course_code,
                    fee_text=fee_text,
                    is_free=is_free,
                    iso_date=iso_date,
                    end_date=(date_match.end_date or date_match.start_date).isoformat(),
                    start_time=start_time,
                    end_time=end_time,
                    venue_name=venue_name,
                    address=address,
                    detected_city=detected_city,
                    sector=sector,
                    kid_friendly=kid_friendly,
                    city_config=city_config,
                    now_iso=now_iso,
                )
            )

    return events
