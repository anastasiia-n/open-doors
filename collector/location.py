"""Address, PLZ/city extraction, venue name inference, and city-plugin location overrides."""

from __future__ import annotations

import re
from typing import Any, Optional
from urllib.parse import urlparse

from .models import CityConfig


_STREET_ADDR_RE = re.compile(
    r"(?:^|[\n,·•|(]\s*|\b(?:Uhr|Pflege|Berufsbildungswerk|Adresse:?|Treffpunkt:?|Ort:?|im|am|in\s+der)\s+|[A-ZÄÖÜ][a-zäöüß]+\s+)"
    r"((?:Am\s+|An\s+der\s+|Auf\s+dem\s+|Bei\s+der\s+)?[A-ZÄÖÜ][A-Za-zÄÖÜäöüß\-]+(?:\s+[A-ZÄÖÜ][A-Za-zÄÖÜäöüß\-]+){0,2}"
    r"(?:\s*(?:Str\.|Straße|Strasse|Platz|Allee|Ring|Weg|Damm|Gasse|Park)|"
    r"(?:str\.|straße|strasse|platz|allee|ring|weg|damm|gasse|park))\s*\d+[a-z]?)"
    r"\s*[,\n\-–·]\s*(\d{5})\s+"
    r"([A-ZÄÖÜ][A-Za-zÄÖÜäöüß\-]+(?:\s+(?:bei\s+[A-ZÄÖÜ][A-Za-zÄÖÜäöüß\-]+|b\.\s*[A-ZÄÖÜ][A-Za-zÄÖÜäöüß\-]+))?)",
)
_STREET_ONLY_RE = re.compile(
    r"(?:^|[\n,·•|(]\s*|\b(?:in\s+der|am|im|Adresse:?|Treffpunkt:?|Ort:?)\s+)"
    r"((?:Am\s+|An\s+der\s+)?[A-ZÄÖÜ][A-Za-zÄÖÜäöüß\-]+(?:\s+[A-ZÄÖÜ][A-Za-zÄÖÜäöüß\-]+){0,2}"
    r"(?:\s*(?:Str\.|Straße|Strasse|Platz|Allee|Ring|Weg|Damm|Gasse|Park)|"
    r"(?:str\.|straße|strasse|platz|allee|ring|weg|damm|gasse|park))\s*\d+[a-z]?)\b",
)
_FACILITY_STREET_PREFIX_RE = re.compile(
    r"^(?:Berufsbildungswerk|Integrationskindergarten|Kindergarten|Kinderkrippe|Kita|"
    r"Haus|Campus|Klinikum|Treffpunkt|Adresse|Standort|Ort|Bereich\s+Werkf[üu]hrung)\s+",
    re.IGNORECASE,
)
_PLZ_CITY_RE = re.compile(r"\b(\d{5})\s+([A-ZÄÖÜ][A-Za-zÄÖÜäöüß\-]+)")

# Major external cities that often appear in national search hits; checked (excluding the
# active target city) before target-city fallback so distant venues are rejected by radius.
KNOWN_EXTERNAL_CITIES: tuple[str, ...] = (
    "Berlin",
    "Hamburg",
    "Bremen",
    "München",
    "Munich",
    "Leipzig",
    "Dresden",
    "Meißen",
    "Meissen",
    "Bielefeld",
    "Minden",
    "Düsseldorf",
    "Duesseldorf",
    "Stuttgart",
    "Sindelfingen",
    "Rüsselsheim",
    "Ruesselsheim",
    "Erfurt",
    "Burghausen",
    "Kreuztal",
    "Heilbronn",
    "Prag",
    "Prague",
    "Wien",
    "Vienna",
    "Zürich",
    "Zurich",
    "Los Angeles",
    "Augsburg",
    "Nürnberg",
    "Nuernberg",
    "Regensburg",
    "Rosenheim",
    "Ingolstadt",
    "Landshut",
    "Köln",
    "Frankfurt",
    "Hannover",
    "Triesdorf",
    "Altötting",
)

# Generic non-regional postal overrides (city-specific PLZs come from `CityPlugin.postal_city_map`).
GENERIC_POSTAL_CITY_MAP: dict[str, str] = {
    "28309": "Bremen",
    "28325": "Bremen",
}

_HQ_ADDR_CONTEXT_MARKERS = (
    "geschäftsstelle",
    "impressum",
    "kreisverband",
    "hauptverwaltung",
    "sitz des vereins",
    "postanschrift",
    "service für schulen",
    "herausgeber",
)


def _get_city_plugin_optional(city_config: CityConfig) -> Any:
    from cities import try_get_city_plugin

    return try_get_city_plugin(city_config.slug)


def _extract_jsonld_location(
    jsonld_location: Optional[dict[str, Any]],
) -> tuple[str, Optional[str], str]:
    if not isinstance(jsonld_location, dict):
        return "", None, ""

    venue_name = str(jsonld_location.get("name") or "").strip()
    address: Optional[str] = None
    detected_city = ""
    addr_obj = jsonld_location.get("address")

    if isinstance(addr_obj, str):
        address = addr_obj.strip()
    elif isinstance(addr_obj, dict):
        street = str(addr_obj.get("streetAddress") or "").strip()
        postal = str(addr_obj.get("postalCode") or "").strip()
        locality = str(addr_obj.get("addressLocality") or "").strip()
        parts = [p for p in (street, f"{postal} {locality}".strip()) if p]
        if parts:
            address = ", ".join(parts)
        if locality:
            detected_city = locality

    return venue_name, address, detected_city


def _extract_german_street_address(
    text: str,
    postal_city_map: dict[str, str],
) -> tuple[Optional[str], str]:
    # Skip addresses immediately after office/legal footer markers ("Geschäftsstelle", "Impressum",
    # "Kreisverband") so headquarters banners do not override the actual event location.
    for match in _STREET_ADDR_RE.finditer(text):
        ctx = text[max(0, match.start() - 100) : match.start()].lower()
        if any(marker in ctx for marker in _HQ_ADDR_CONTEXT_MARKERS):
            continue
        street = re.sub(r"\s+", " ", match.group(1)).strip(" ,-\n")
        street = _FACILITY_STREET_PREFIX_RE.sub("", street).strip(" ,-\n")
        plz = match.group(2)
        city_tok = match.group(3).strip()
        return f"{street}, {plz} {city_tok}", postal_city_map.get(plz, city_tok)
    return None, ""


def _extract_street_without_plz(text: str) -> Optional[str]:
    """Extract a standalone German street + house number when PLZ is absent."""
    for match in _STREET_ONLY_RE.finditer(text[:6000]):
        ctx = text[max(0, match.start() - 100) : match.start()].lower()
        if any(marker in ctx for marker in _HQ_ADDR_CONTEXT_MARKERS):
            continue
        street = re.sub(r"\s+", " ", match.group(1)).strip(" ,-\n")
        street = _FACILITY_STREET_PREFIX_RE.sub("", street).strip(" ,-\n")
        if len(street) >= 6:
            return street
    return None


def _extract_postal_city(
    text: str,
    postal_city_map: dict[str, str],
) -> tuple[Optional[str], str]:
    for match in _PLZ_CITY_RE.finditer(text):
        ctx = text[max(0, match.start() - 90) : match.start()].lower()
        if any(marker in ctx for marker in _HQ_ADDR_CONTEXT_MARKERS):
            continue
        plz, city_tok = match.group(1), match.group(2)
        city = postal_city_map.get(plz, city_tok)
        return f"{plz} {city}", city
    return None, ""


def _normalize_surrounding_town(town: str, town_aliases: dict[str, str]) -> str:
    return town_aliases.get(town.lower(), town)


def _match_surrounding_town(
    title: str,
    url: str,
    text: str,
    address: Optional[str],
    city_config: CityConfig,
    plugin: Any = None,
) -> Optional[str]:
    # Check title + URL before body text so the event's own town beats incidental body mentions.
    title_lead_low = f"{title} {text[:600]}".lower()
    head_low = f"{title} {url} {text[:800]}".lower()
    sorted_towns = sorted(city_config.surrounding_towns, key=len, reverse=True)
    priority_towns = (
        plugin.priority_surrounding_towns
        if (plugin is not None and plugin.priority_surrounding_towns)
        else frozenset(t.lower() for t in city_config.surrounding_towns)
    )
    town_aliases = plugin.town_aliases if plugin is not None else {}

    for scope_text in (f"{title}\n{url}", text[:1000]):
        for town in sorted_towns:
            town_l = town.lower()
            if town_l not in priority_towns:
                continue
            if not re.search(rf"\b{re.escape(town)}\b", scope_text, re.IGNORECASE):
                continue
            if (
                not address
                or town_l in address.lower()
                or "campus" in title_lead_low
                or (town_l in town_aliases and town_l in head_low)
            ):
                return _normalize_surrounding_town(town, town_aliases)
    return None


def _extract_address_and_city(
    text: str,
    title: str,
    url: str,
    city_config: CityConfig,
    jsonld_location: Optional[dict[str, Any]] = None,
) -> tuple[str, Optional[str], str]:
    """Extract `(venue_name, address, city_name)` from JSON-LD or German text."""
    plugin = _get_city_plugin_optional(city_config)
    postal_city_map = dict(GENERIC_POSTAL_CITY_MAP)
    if plugin is not None and plugin.postal_city_map:
        postal_city_map.update(plugin.postal_city_map)

    venue_name, address, detected_city = _extract_jsonld_location(jsonld_location)

    if not address:
        street_addr, street_city = _extract_german_street_address(text, postal_city_map)
        if street_addr:
            address = street_addr
            detected_city = street_city

    if not detected_city:
        plz_addr, plz_city = _extract_postal_city(text, postal_city_map)
        if plz_city:
            detected_city = plz_city
            if not address:
                address = plz_addr

    lead_and_title = f"{title}\n{url}\n{text[:900]}"
    title_and_url = f"{title}\n{url}"
    target_tokens = (
        plugin.city_name_tokens()
        if plugin is not None
        else {city_config.slug.lower(), city_config.name_de.lower(), city_config.name_en.lower()}
    )
    local_tokens = list(target_tokens)
    if plugin is not None and plugin.local_location_tokens:
        local_tokens.extend(plugin.local_location_tokens)
    target_alt = "|".join(re.escape(tok) for tok in dict.fromkeys(local_tokens) if tok)
    has_strong_local_signal = bool(
        target_alt and re.search(rf"\b(?:{target_alt})\b", title_and_url, re.IGNORECASE)
    )

    if not detected_city:
        # Check external cities in title/URL always; only check body text if title/URL has no
        # strong local-city signal (prevents Munich venues mentioning Hamburg in body copy
        # from being falsely tagged as Hamburg).
        ext_scope = title_and_url if has_strong_local_signal else lead_and_title
        for ext_city in KNOWN_EXTERNAL_CITIES:
            if ext_city.lower() in target_tokens:
                continue
            if re.search(rf"\b{re.escape(ext_city)}\b", ext_scope, re.IGNORECASE):
                detected_city = ext_city
                break

    if not detected_city or detected_city.lower() in target_tokens:
        matched_town = _match_surrounding_town(title, url, text, address, city_config, plugin)
        if matched_town:
            detected_city = matched_town

    if plugin is not None and plugin.event_location_overrides is not None:
        address, detected_city = plugin.event_location_overrides(
            title, url, text, address, detected_city, city_config
        )

    if not detected_city:
        detected_city = (
            city_config.name_de
            if (target_alt and re.search(rf"\b(?:{target_alt})\b", lead_and_title, re.IGNORECASE))
            else "Unknown"
        )

    if not address and detected_city and detected_city != "Unknown":
        street_only = _extract_street_without_plz(text)
        if street_only:
            address = f"{street_only}, {detected_city}"

    if not venue_name:
        venue_name = _infer_venue_name(title, text, url, detected_city, city_config=city_config)

    return venue_name, address, detected_city


def _normalize_venue_name(name: str) -> str:
    cleaned = re.sub(r"\s+", " ", name).strip(" *#:,-|")
    cleaned = re.sub(
        r"\bBiomedizinische[sn]?\s+Centrum\b",
        "Biomedizinisches Centrum",
        cleaned,
        flags=re.IGNORECASE,
    )
    # Fix ALL-CAPS venue names like "INTEGRATIONSKINDERGARTEN SCHATZKISTE" without breaking acronyms.
    alpha_chars = [c for c in cleaned if c.isalpha()]
    if len(alpha_chars) >= 12 and all(c.isupper() for c in alpha_chars):
        cleaned = " ".join(w.capitalize() if len(w) > 3 else w for w in cleaned.split())
    return cleaned


def _infer_venue_name(
    title: str,
    text: str,
    url: str,
    city: str,
    city_config: Optional[CityConfig] = None,
) -> str:
    plugin = _get_city_plugin_optional(city_config) if city_config is not None else None
    combined = f"{title}\n{text[:15000]}"
    if plugin is not None and plugin.venue_url_overrides:
        low_url = url.lower()
        for url_needle, override_venue in plugin.venue_url_overrides.items():
            if url_needle in low_url:
                return override_venue

    if plugin is not None:
        for pattern in plugin.specific_venue_patterns:
            match = pattern.search(combined)
            if match:
                cand = _normalize_venue_name(match.group(1))
                if 3 <= len(cand) <= 100 and not cand.lower().startswith("http"):
                    return cand

    # Negative lookbehind prevents matching German "vor Ort:" ("on site:") as a venue label.
    loc_label_re = re.compile(
        r"(?<!vor\s)\b(?:Veranstaltungsort|Event\s+location|Ort)\s*[:\n]+\s*([^\n]{3,90})",
        re.IGNORECASE,
    )
    match = loc_label_re.search(combined[:4000])
    if match:
        cand = _normalize_venue_name(match.group(1))
        low_cand = cand.lower()
        if (
            3 <= len(cand) <= 90
            and not cand.startswith("©")
            and not any(bad in low_cand for bad in ("weiterlesen", "anmelden", "passwort", "http", "..."))
        ):
            return cand

    generic_title_tokens = [
        "tag der offenen",
        "startseite",
        "termine",
        "veranstaltung",
        "2026",
        "2027",
    ]
    if city_config is not None:
        generic_title_tokens.extend([city_config.name_de.lower(), city_config.name_en.lower()])
    for sep in (" | ", " – ", " - ", ": "):
        if sep not in title:
            continue
        parts = [p.strip() for p in title.split(sep) if p.strip()]
        for part in reversed(parts):
            low = part.lower()
            if 3 <= len(part) <= 90 and not any(g in low for g in generic_title_tokens):
                return _normalize_venue_name(part)

    host = urlparse(url).netloc.replace("www.", "")
    return host or f"Veranstaltungsort {city}"


def _apply_known_tour_location_overrides(
    title: str,
    url: str,
    combined_text: str,
    address: Optional[str],
    detected_city: str,
    city_config: CityConfig,
) -> tuple[Optional[str], str]:
    plugin = _get_city_plugin_optional(city_config)
    if plugin is not None and plugin.tour_location_overrides is not None:
        return plugin.tour_location_overrides(
            title, url, combined_text, address, detected_city, city_config
        )
    return address, detected_city
