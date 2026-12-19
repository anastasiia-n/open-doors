"""Category, tag, sector classification, Locked-Door guards, and German/English text helpers."""

from __future__ import annotations

import html as _html
import re
from typing import Optional

from .date_parsing import _normalize_whitespace
from .location import _get_city_plugin_optional
from .models import (
    CANONICAL_CATEGORIES,
    CANONICAL_SECTORS,
    CANONICAL_TAGS,
    CityConfig,
)


OPEN_DOOR_POSITIVE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"tag(?:e|es|en)?\s+der\s+offenen\s+t[üu]r", re.IGNORECASE),
    re.compile(r"tag(?:e|es|en)?\s+der\s+offenen\s+(?:baustelle|t[öo]pferei)", re.IGNORECASE),
    re.compile(r"tag\s+des\s+offenen\s+denkmals", re.IGNORECASE),
    re.compile(
        r"architektouren|tag\s+der\s+(?:architektur|schiene|archive|st[äa]dtebauf[öo]rderung)|"
        r"t[üu]r[öo]ffner-?tag|t[üu]ren\s+auf\s+mit\s+der\s+maus",
        re.IGNORECASE,
    ),
    re.compile(r"offene[rn]?\s+(?:t[üu]r(?:en)?|ateliers?|werkst[äa]tten|labore|campus)", re.IGNORECASE),
    re.compile(r"open\s+campus|open\s+day|open\s+doors|open\s+lab\s+day|openwestend", re.IGNORECASE),
    re.compile(r"campustag|studieninfotag|hochschultag", re.IGNORECASE),
    re.compile(r"blick\s+hinter\s+die\s+kulissen|hinter\s+die\s+kulissen|hinter\s+den\s+bauzaun", re.IGNORECASE),
    re.compile(r"lange\s+nacht\s+der\s+(?:[a-zäöüß]+\s+)?(?:museen|wissenschaft)", re.IGNORECASE),
    re.compile(
        r"werksf[üu]hrung|betriebsf[üu]hrung|baustellenf[üu]hrung|backstage[-\s]?f[üu]hrung|"
        r"theaterf[üu]hrung|feierabend-?f[üu]hrung|airport[-\s]?tour|kunstsonntag|domagkateliertage",
        re.IGNORECASE,
    ),
    re.compile(r"[öo]ffnet\s+.*?\bt[üu]ren\b|[öo]ffnen\s+.*?\bt[üu]ren\b", re.IGNORECASE),
)

NON_EVENT_REJECT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "job_or_internship",
        re.compile(
            r"\b(?:volunteers?\s*\(m/w/d\)|stellenangebot|vollzeit\s+befristet|"
            r"praktikantenprogramm|vierw[öo]chiges\s+praktikum)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "scholarship_or_admin",
        re.compile(
            r"\b(?:stipendium|promos\s+\d{4}|academic\s+calendar|ferpa|registrar|"
            r"course\s+curriculum)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "generic_roundup_or_travel",
        re.compile(
            r"\b(?:top-events\s+\d{4}|10\s+dinge\s+auf\s+die\s+ihr|gruppenreise|"
            r"programmvorschlag|silvesterparty\s+auf\s+dem\s+tollwood|"
            r"alle\s+highlights\s+im\s+[üu]berblick)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "non_open_door_market_or_party",
        re.compile(
            r"\b(?:second-hand-basar|flohmarkt|christmas\s+single\s+party|date\.dance\.love)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "post_event_recap_only",
        re.compile(
            r"\b(?:besuchten\s+uns\s+rund|über\s+[\d.]+\s+g[äa]ste\s+beim\s+tag\s+der\s+offenen\s+t[üu]r|"
            r"hat\s+menschen\s+und\s+redaktionen\s+zusammengebracht)\b",
            re.IGNORECASE,
        ),
    ),
    ("venue_directory_page", re.compile(r":\s*kurse\s*&\s*programm\b", re.IGNORECASE)),
)

NO_PUBLIC_TOURS_PATTERNS = re.compile(
    r"(?:keine\s+(?:öffentlichen\s+|klassischen\s+öffentlichen\s+|regulären\s+)?(?:werks)?f[üu]hrungen|"
    r"f[üu]hrungen\s+(?:werden\s+)?(?:derzeit\s+)?nicht\s+angeboten|"
    r"nicht\s+f[üu]r\s+die\s+[öo]ffentlichkeit\s+zug[äa]nglich|"
    r"no\s+public\s+(?:plant\s+)?tours)",
    re.IGNORECASE,
)

_SCHOOL_UNI_RE = re.compile(
    r"(?:\b(?:schule|schulen|gymnasium|fachoberschule|realschule|berufsfachschule|"
    r"berufsbildungswerk|kita|kindergarten|kinderkrippe|kinderh[äa]user|kinderhaus|"
    r"campustag|open\s+campus|studieninfotag|hochschultag|hochschule|universit[äa]t|"
    r"filmhochschule|musikzentrum|musikschule|studieninteressierte|lyc[ée]e|ausbildung)\b|"
    r"fachhochschule)",
    re.IGNORECASE,
)

# Locked-Door collector guard: reject schools, Kitas, music schools, and student-recruitment
# info days before they reach events.json (while preserving genuine research labs & archives).
_SCHOOL_KITA_EXCLUDE_RE = re.compile(
    r"\b(?:kita|kindergarten|integrationskindergarten|kinderkrippe|kindertageseinrichtungen?|"
    r"kinderhaus|kinderh[äa]user|kinderladen|elterninitiative|tagespflege|kinderschutz|zwergerl|hort|"
    r"grundschule|realschule|gymnasium|fachoberschule|berufsschule|berufsfachschule|"
    r"berufsbildungswerk|montessori|schulkalender|lyc[eé]e|musikschule|freies\s+musikzentrum|"
    r"campustag|open\s+campus|studieninfotag|hochschultag)\b",
    re.IGNORECASE,
)

_LOCKED_DOOR_RESEARCH_EXEMPT_RE = re.compile(
    r"\b(?:biomedizin|max-planck|fraunhofer|dlr|forschungs|neutronen|plasmaphysik|"
    r"supermuc|archiv|sternwarte|labor)\b",
    re.IGNORECASE,
)

_ABBREV_DOT_RE = re.compile(
    r"\b(z\.\s*B|u\.\s*a|i\.\s*d\.\s*R|u\.\s*v\.\s*m|e\.\s*V|inkl|ca|bzw|Str|St|Nr|Dr|Prof|"
    r"Min|Std|Tel|Mio|ggf|evtl|max|mind|Mo|Di|Mi|Do|Fr|Sa|So|"
    r"Jan|Feb|Mär|Apr|Jun|Jul|Aug|Sep|Sept|Okt|Nov|Dez)\.",
    re.IGNORECASE,
)
_ORDINAL_DOT_RE = re.compile(r"\b(\d{1,2})\.(?=\s+(?:[A-ZÄÖÜa-zäöüß]|\d))")
_DOT_SENTINEL = "\u2024"

_SUMMARY_BOILERPLATE_PHRASES = (
    "cookie",
    "datenschutz",
    "impressum",
    "farb-modi",
    "navigation",
    "hauptnavigation",
    "menü",
    "benutzer",
    "passwort",
    "our tool for managing your permission",
    "website currently not fully available",
    "alle rechte vorbehalten",
    "zum inhalt springen",
)


def _classify_categories(
    text: str,
    category_hint: Optional[str] = None,
    is_recurring_tour: bool = False,
) -> list[str]:
    low = text.lower()
    cats: list[str] = []

    if not is_recurring_tour and (
        any(
            kw in low
            for kw in (
                "tag des offenen denkmals",
                "lange nacht der museen",
                "lange nacht der wissenschaft",
                "offene ateliers",
                "architektouren",
                "tag der architektur",
                "tag der schiene",
                "tag der archive",
                "tag der städtebauförderung",
                "tag der offenen töpferei",
                "türöffner-tag",
                "türen auf mit der maus",
                "openwestend",
                "kunst im karrée",
                "kunst in sendling",
                "domagkateliertage",
                "diverse orte",
            )
        )
        or re.search(r"lange\s+nacht\s+der\s+[a-zäöüß]+\s+museen", low)
    ):
        cats.append("city_wide_open_event")

    # Strip "Volkshochschule" so adult-education partner mentions never trigger school_uni_info_day.
    # Also avoid tagging year-round facility/museum/power-plant tours as school_uni_info_day just
    # because they also welcome school classes.
    if not is_recurring_tour:
        school_check_text = re.sub(r"\bvolkshochschulen?\b", " ", low)
        if _SCHOOL_UNI_RE.search(school_check_text):
            cats.append("school_uni_info_day")

    if any(
        kw in low
        for kw in (
            "blick hinter die kulissen",
            "hinter die kulissen",
            "hinter den bauzaun",
            "werksführung",
            "betriebsführung",
            "baustellenführung",
            "theaterführung",
            "abendführung",
            "feierabend-führung",
            "feierabendführung",
            "besucherführung",
            "backstage",
            "airport-tour",
            "führung durch das nationaltheater",
            "bühnenbereich",
            "klärwerk",
            "wasserwerk",
        )
    ):
        cats.append("behind_the_scenes_tour")

    if any(
        kw in low
        for kw in (
            "feuerwehr",
            "polizei",
            "thw",
            "forschung",
            "biomedizin",
            "max-planck",
            "fraunhofer",
            "dlr",
            "labor",
            "klinik",
            "brauerei",
            "bauernhof",
            "rathaus",
            "bundesbank",
            "werkstatt",
            "museum",
            "manufaktur",
            "verein",
            "zentrum",
            "zentralverein",
            "stiftung",
        )
    ):
        cats.append("open_doors_classic")

    if not cats:
        cats.append(category_hint if category_hint in CANONICAL_CATEGORIES else "open_doors_classic")

    return [c for c in CANONICAL_CATEGORIES if c in cats]


def _classify_tags(
    text: str,
    categories: list[str],
    jsonld_free: Optional[bool] = None,
) -> list[str]:
    low = text.lower()
    tags: list[str] = []

    no_reg = bool(
        re.search(
            r"(?:keine\s+anmeldung\s+(?:erforderlich|n[öo]tig|notwendig)|ohne\s+(?:vor)?anmeldung|"
            r"anmeldung\s+(?:ist\s+)?nicht\s+(?:erforderlich|n[öo]tig))",
            low,
        )
    )
    needs_reg = bool(
        re.search(
            r"(?:anmeldung\s+(?:erforderlich|notwendig|erbeten)|jetzt\s+registrieren|register\s+now|"
            r"bitte\s+anmelden|melden\s+sie\s+sich\s+.*?\ban\b|terminvereinbarung|tickets?\s+kaufen|"
            r"online-vorteilspreis|voranmeldung)",
            low,
        )
    )
    if needs_reg and not no_reg:
        tags.append("registration_required")

    has_price = bool(
        re.search(r"(?:€\s*\d+|\d+\s*€|\d+\s*eur\b|tickets?\s+kaufen|eintrittspreis)", low)
    )
    explicit_free = bool(
        re.search(
            r"(?:eintritt\s+frei|kostenlos|kostenfrei|teilnahme\s+kostenlos|"
            r"free\s+(?:entry|admission)|gratis)",
            low,
        )
    )
    if jsonld_free is True or (explicit_free and not has_price):
        tags.append("free_entry")
    elif (
        not has_price
        and ("school_uni_info_day" in categories or "open_doors_classic" in categories)
        and no_reg
    ):
        tags.append("free_entry")

    if re.search(
        r"(?:kinder|familien|groß\s+und\s+klein|kinderprogramm|kita|kindergarten|"
        r"krippe|vorschule|mitmach)",
        low,
    ):
        tags.append("kid_friendly")

    if "city_wide_open_event" in categories or re.search(
        r"(?:diverse\s+orte|stadtweit|über\s+100\s+museen|bundesweit)",
        low,
    ):
        tags.append("city_wide_event")

    return [t for t in CANONICAL_TAGS if t in tags]


def _classify_event_sector(
    text: str,
    categories: list[str],
    sector_hint: Optional[str] = None,
) -> str:
    if sector_hint in CANONICAL_SECTORS:
        return sector_hint
    low = text.lower()
    if any(
        kw in low
        for kw in (
            "klärwerk",
            "stadtentwässerung",
            "wasserwerk",
            "geothermie",
            "isarwerk",
            "heizkraftwerk",
            "swm",
            "abwasser",
        )
    ):
        return "water_energy_infra"
    if any(
        kw in low
        for kw in (
            "filmhochschule",
            "hff",
            "staatsoper",
            "nationaltheater",
            "residenztheater",
            "gasteig",
            "isarphilharmonie",
            "rundfunk",
            "musikzentrum",
            "museum",
            "atelier",
            "domagkateliers",
            "openwestend",
            "kunst im karrée",
            "kunst in sendling",
            "töpferei",
            "keramik",
            "architektouren",
            "denkmal",
            "archiv",
        )
    ):
        return "media_culture"
    if any(
        kw in low
        for kw in (
            "bmw",
            "man truck",
            "werksführung",
            "werkführung",
            "montagelinie",
            "manufaktur",
            "makerspace",
            "fablab",
        )
    ):
        return "factory_industry"
    if any(kw in low for kw in ("brauerei", "bräu", "bäckerei", "hofpfisterei", "bauernhof")):
        return "brewery_food"
    if any(
        kw in low
        for kw in (
            "flughafen",
            "airport",
            "mvg",
            "tram",
            "u-bahn",
            "s-bahn",
            "stammstrecke",
            "schiene",
        )
    ):
        return "aviation_transit"
    if any(
        kw in low
        for kw in (
            "feuerwehr",
            "feuerwache",
            "rettungsdienst",
            "polizei",
            "thw",
            "blaulicht",
            "rathaus",
            "landtag",
            "maximilianeum",
            "staatskanzlei",
            "justizpalast",
            "bundesbank",
            "baureferat",
            "baumschule",
            "städtebauförderung",
        )
    ):
        return "emergency_civic"
    if any(
        kw in low
        for kw in (
            "biomedizin",
            "max-planck",
            "maxlab",
            "fraunhofer",
            "dlr",
            "forschung",
            "tum open campus",
            "campus garching",
            "neutronenquelle",
            "frm ii",
            "mlz",
            "plasmaphysik",
            "asdex",
            "rechenzentrum",
            "lrz",
            "supermuc",
            "naturkundemuseum",
            "laboratoriumsanalytik",
            "mt-l",
            "helmholtz",
            "sternwarte",
        )
    ):
        return "science_research"
    return "education_community"


def _classify_sector(text: str, sector_hint: Optional[str] = None) -> str:
    if sector_hint in CANONICAL_SECTORS:
        return sector_hint
    low = text.lower()
    if any(
        kw in low
        for kw in (
            "klärwerk",
            "stadtentwässerung",
            "wasserwerk",
            "geothermie",
            "isarwerk",
            "heizkraftwerk",
            "swm",
            "abwasser",
            "energieanlage",
        )
    ):
        return "water_energy_infra"
    if any(
        kw in low
        for kw in (
            "bmw",
            "man truck",
            "werk münchen",
            "stammwerk",
            "werksführung",
            "werkführung",
            "montagelinie",
            "etruck",
            "produktion",
            "manufaktur",
            "makerspace",
            "fablab",
        )
    ):
        return "factory_industry"
    if any(
        kw in low
        for kw in (
            "brauerei",
            "bräu",
            "sudhaus",
            "bier",
            "spaten",
            "löwenbräu",
            "franziskaner",
            "giesinger",
            "weihenstephan",
            "erdinger",
        )
    ):
        return "brewery_food"
    if any(
        kw in low
        for kw in (
            "flughafen",
            "airport",
            "vorfeld",
            "mvg",
            "tram",
            "u-bahn",
            "s-bahn",
            "stammstrecke",
            "verkehrsgesellschaft",
        )
    ):
        return "aviation_transit"
    if any(
        kw in low
        for kw in (
            "staatsoper",
            "nationaltheater",
            "residenztheater",
            "gasteig",
            "isarphilharmonie",
            "bayerischer rundfunk",
            "rundfunk",
            "studio",
            "theater",
            "oper",
            "museum",
            "film",
        )
    ):
        return "media_culture"
    if any(kw in low for kw in ("feuerwehr", "polizei", "thw", "blaulicht", "rathaus", "landtag", "maximilianeum")):
        return "emergency_civic"
    return "science_research"


def _clean_title_de(title: str, venue_name: str, text: str) -> str:
    cleaned = _html.unescape(title)
    cleaned = re.sub(r"^[🎶🏰🔬🎭📅🏺\s]+|[🎶🏰🔬🎭📅🏺\s]+$", "", cleaned).strip()
    if cleaned.lower().startswith("startseite") or len(cleaned) < 6:
        match = re.search(r"^#{1,3}\s+(.{8,140})$", text, re.MULTILINE)
        if match:
            cleaned = match.group(1).strip(" #*")
    if cleaned.lower().startswith("bewerbung") and re.search(r"tag\s+der\s+offenen\s+t[üu]r", text, re.I):
        if venue_name:
            cleaned = f"Tag der offenen Tür – {venue_name}"
    if cleaned.lower() in ("tag der offenen tür", "tag der offenen tür (allgemein)", "campustag"):
        if venue_name and venue_name.lower() not in cleaned.lower():
            cleaned = f"{cleaned} – {venue_name}"
    return cleaned[:160]


def _translate_city_name_to_en(city: str, city_config: Optional[CityConfig] = None) -> str:
    if city_config is not None:
        plugin = _get_city_plugin_optional(city_config)
        tokens = (
            plugin.city_name_tokens()
            if plugin is not None
            else {city_config.slug.lower(), city_config.name_de.lower(), city_config.name_en.lower()}
        )
        if city.strip().lower() in tokens:
            return city_config.name_en
    return city


def _translate_title_to_en(
    title_de: str,
    venue_name: str,
    city_config: Optional[CityConfig] = None,
) -> str:
    """Deterministic German-to-English title translation for offline fallback."""
    translated = title_de
    replacements: list[tuple[str, str]] = [
        (r"Deutschlands\s+gr[öo]ßtes\s+Keramik-Ereignis", "Germany's Largest Ceramics Event"),
        (r"Tage\s+der\s+offenen\s+T[üu]r", "Open Doors Days"),
        (r"Tag\s+der\s+[Oo]ffenen\s+T[üu]r", "Open Doors Day"),
        (r"Tag\s+der\s+offenen\s+T[öo]pferei", "Open Pottery Studios Day"),
        (r"Tag\s+der\s+offenen\s+Baustelle", "Open Construction Site Day"),
        (r"Tag\s+des\s+offenen\s+Denkmals", "Open Monument Day"),
        (r"Tag\s+der\s+Schiene", "Rail Open Doors Day"),
        (r"Tag\s+der\s+Archive", "Open Archives Day"),
        (r"Tag\s+der\s+St[äa]dtebauf[öo]rderung", "Urban Development Open Day"),
        (r"T[üu]ren\s+auf\s+mit\s+der\s+Maus", "Open Doors with the Mouse"),
        (r"Architektouren", "Open Architecture Weekend"),
        (r"Forschungscampus", "Research Campus"),
        (r"Bayerischer\s+Landtag", "Bavarian Parliament"),
        (r"Lange\s+Nacht\s+der\s+Museen", "Long Night of Museums"),
        (r"Studieninfotage?", "University Study Info Day"),
        (r"Campustag", "Campus Open Day"),
        (r"Feierabend-?f[üu]hrung\s+durch\s+den\s+", "After-Work Behind-the-Scenes Tour of "),
        (r"Feierabend-?f[üu]hrung(?:en)?", "After-Work Behind-the-Scenes Tour"),
        (r"Wir\s+schauen\s+hinter\s+die\s+B[üu]hne", "Behind the Stage"),
        (r"Baustellenf[üu]hrung(?:en)?", "Construction Site Tours"),
        (r"Besucherf[üu]hrung(?:en)?", "Visitor Guided Tours"),
        (r"Theaterf[üu]hrung(?:en)?", "Backstage Theatre Tour"),
        (r"Abendf[üu]hrung(?:en)?", "Evening Guided Tours"),
        (r"Offene\s+Ateliers", "Open Studios"),
        (r"Offene\s+Werkstatt", "Open Workshop"),
        (r"[Öö]ffentliche\s+F[üu]hrung", "Public Guided Tour"),
        (r"Neutronenquelle", "Neutron Research Reactor"),
        (r"Blick\s+hinter\s+die\s+Kulissen\s+der\s+Bio-B[äa]ckerei", "Behind-the-Scenes Tour of the Organic Bakery"),
        (r"Blick\s+hinter\s+die\s+Kulissen", "Behind-the-Scenes Tour"),
        (r"Hinter\s+den\s+Kulissen", "Behind the Scenes"),
        (r"Hinter\s+die\s+Kulissen", "Behind the Scenes"),
        (r"F[üu]hrung\s+durch\s+die\s+inklusive\s+AWO-Brauerei", "Guided Tour of the Inclusive AWO Brewery"),
        (r"F[üu]hrung\s+durch\s+das\s+SWM\s+Geothermie-Heizkraftwerk", "Guided Tour of the SWM Geothermal Power Plant"),
        (r"F[üu]hrung\s+durch\s+das\s+", "Guided Tour of "),
        (r"F[üu]hrung\s+durch\s+die\s+", "Guided Tour of "),
        (r"F[üu]hrung\s+durch\s+den\s+", "Guided Tour of "),
        (r"F[üu]hrung\s+im\s+", "Guided Tour at "),
        (r"Besuch\s+im\s+", "Visit to "),
        (r"Besuch\s+des\s+", "Visit to "),
        (r"Atelierbesuch\s+bei\s+", "Studio Visit with "),
        (r"Werks?f[üu]hrung(?:en)?", "Factory Plant Tour"),
        (r"Werks?besichtigung(?:en)?", "Factory Plant Tour"),
        (r"Brauereif[üu]hrung(?:en)?", "Brewery Tour"),
        (r"Brauereibesichtigung(?:en)?", "Brewery Tour"),
        (r"Studio-?\s*(?:&\s*Campus)?f[üu]hrung(?:en)?", "Studio & Campus Tour"),
        (r"Kraftwerks-?\s*&\s*Geothermiebesichtigungen", "Power & Geothermal Plant Visits"),
        (r"Geothermie-Heizkraftwerk", "Geothermal Power Plant"),
        (r"Kl[äa]rwerk", "Wastewater Treatment Plant"),
        (r"Bio-B[äa]ckerei", "Organic Bakery"),
        (r"Mikrobrauerei", "Microbrewery"),
        (r"Brauerei", "Brewery"),
        (r"Offene\s+Werkst[äa]tten", "Open Workshops"),
        (r"[Öö]ffnungstage", "Public Open Sundays"),
        (r"[Öö]ffnungstag", "Public Open Day"),
        (r"F[üu]hrungen", "Guided Tours"),
        (r"F[üu]hrung", "Guided Tour"),
        (r"Besichtigungen?", "Guided Visits"),
        (r"Flughafen\s+M[üu]nchen\s+Airport-Touren", "Munich Airport Behind-the-Scenes Tours"),
        (r"Flughafen\s+Munich\s+Airport-Touren", "Munich Airport Behind-the-Scenes Tours"),
        (r"Airport-Touren", "Airport Behind-the-Scenes Tours"),
        (r"Flughafen", "Airport"),
        (r"\bWerk\s+(\d+)\b", r"Plant \1"),
        (r"\bBMW\s+Group\s+Werk\b", "BMW Group Plant"),
        (r"\bWerk\s+M[üu]nchen\b", "Munich Plant"),
        (r"\bWerk\s+Munich\b", "Munich Plant"),
        (r"\b\(Allgemein\)", "(General)"),
        (r"\bSchulkalender\b", "School Calendar"),
        (r"\bNaturkundemuseum\s+Bayern\b", "Bavarian Natural History Museum"),
        (r"\bM[üu]nchens\b", "Munich's"),
        (r"Vor\s+Ort\s+und\s+online:", "On-site & Online:"),
        (r"\bJanuar\b", "January"),
        (r"\bFebruar\b", "February"),
        (r"\bMärz\b", "March"),
        (r"\bMai\b", "May"),
        (r"\bJuni\b", "June"),
        (r"\bJuli\b", "July"),
        (r"\bOktober\b", "October"),
        (r"\bDezember\b", "December"),
        (r"\bam\s+(?=\d|Montag|Dienstag|Mittwoch|Donnerstag|Freitag|Samstag|Sonntag)", "on "),
        (r"\ban\s+der\b", "at"),
        (r"\bvon\s+(?=\d)", "from "),
        (r"(?<=\d)\s+bis\s+(?=\d)", " to "),
        (r"\bUhr\b", ""),
    ]
    if city_config is not None and city_config.name_de.lower() != city_config.name_en.lower():
        replacements.insert(0, (rf"\b{re.escape(city_config.name_de)}\b", city_config.name_en))
    for pat, repl in replacements:
        translated = re.sub(pat, repl, translated, flags=re.IGNORECASE)
    translated = re.sub(r"\s+", " ", translated).strip(" -–:,")

    venue_en = venue_name
    if city_config is not None and city_config.name_de.lower() != city_config.name_en.lower():
        venue_en = re.sub(
            rf"\b{re.escape(city_config.name_de)}\b",
            city_config.name_en,
            venue_en,
            flags=re.IGNORECASE,
        )
    if (
        venue_en
        and venue_en.lower() not in translated.lower()
        and venue_name.lower() not in translated.lower()
        and "open" in translated.lower()
        and len(translated) < 40
    ):
        translated = f"{translated} – {venue_en}"
    return translated[:160]


def _clean_summary_text(text: str) -> str:
    """Strip Markdown syntax, SVG/nav fragments, and emojis before sentence extraction."""
    cleaned = _normalize_whitespace(text)
    cleaned = re.sub(r"(?m)^#{1,6}\s+", "", cleaned)
    cleaned = re.sub(r"\s#{1,6}\s+", " ", cleaned)
    cleaned = re.sub(r"\*{1,3}([^*]+)\*{1,3}", r"\1", cleaned)
    cleaned = re.sub(r"[🎶🏰🔬🎭📅✨👉👉🏼⬇️➡️]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _split_german_sentences(text: str) -> list[str]:
    """Split German/English text into clean sentences without breaking on abbreviations or dates."""
    cleaned = _clean_summary_text(text)
    if not cleaned:
        return []
    protected = _ABBREV_DOT_RE.sub(lambda m: m.group(0).replace(".", _DOT_SENTINEL), cleaned)
    protected = _ORDINAL_DOT_RE.sub(rf"\1{_DOT_SENTINEL}", protected)
    raw_sents = re.split(r"(?<=[.!?])\s+", protected)
    out: list[str] = []
    seen: set[str] = set()
    for sent in raw_sents:
        restored = sent.replace(_DOT_SENTINEL, ".").strip(" #*-•|")
        restored = re.sub(r"\s+", " ", restored).strip()
        if not restored:
            continue
        norm_key = restored.lower()
        if norm_key in seen:
            continue
        seen.add(norm_key)
        out.append(restored)
    return out


def _build_summaries(
    title_de: str,
    text: str,
    venue_name: str,
    city: str,
    start_date_str: str,
    start_time: Optional[str],
    end_time: Optional[str],
    categories: list[str],
    tags: list[str],
    city_config: Optional[CityConfig] = None,
) -> tuple[str, str]:
    """Generate concise German & English summaries without requiring an LLM."""
    primary_keywords = (
        "offenen tür",
        "türen",
        "kulissen",
        "campustag",
        "open campus",
        "einblick",
        "führung",
    )
    secondary_keywords = (
        "studien",
        "schnupper",
        "vorstellung",
        "beratung",
        "anmeldung",
        "eintritt",
        "workshop",
        "programm",
        "kennenlernen",
        "besucher",
        "experiment",
    )

    sentences = _split_german_sentences(text)
    primary_de: list[str] = []
    secondary_de: list[str] = []
    for sent in sentences:
        if not (35 <= len(sent) <= 280):
            continue
        low = sent.lower()
        if any(skip in low for skip in _SUMMARY_BOILERPLATE_PHRASES):
            continue
        if any(kw in low for kw in primary_keywords):
            primary_de.append(sent)
        elif any(kw in low for kw in secondary_keywords):
            secondary_de.append(sent)
    good_de = (primary_de + secondary_de)[:2]

    if good_de:
        summary_de = " ".join(good_de)[:380]
    else:
        time_part = (
            f" ({start_time}–{end_time} Uhr)"
            if start_time and end_time
            else (f" (ab {start_time} Uhr)" if start_time else "")
        )
        summary_de = f"{title_de} bei {venue_name} in {city} am {start_date_str}{time_part}."

    cat_labels = {
        "open_doors_classic": "open doors event",
        "city_wide_open_event": "city-wide open doors event",
        "behind_the_scenes_tour": "behind-the-scenes tour",
        "school_uni_info_day": "open campus / education info day",
    }
    primary_cat = cat_labels.get(categories[0], "open doors event") if categories else "open doors event"
    time_en = (
        f" from {start_time} to {end_time}"
        if start_time and end_time
        else (f" starting at {start_time}" if start_time else "")
    )
    city_en = _translate_city_name_to_en(city, city_config)

    tag_notes: list[str] = []
    if "free_entry" in tags:
        tag_notes.append("free entry")
    tag_notes.append(
        "registration required" if "registration_required" in tags else "no registration noted"
    )
    if "kid_friendly" in tags:
        tag_notes.append("family/kid-friendly")

    summary_en = (
        f"Public {primary_cat} at {venue_name} ({city_en}) on {start_date_str}{time_en}. "
        f"Visitors can explore the venue and meet staff or hosts ({'; '.join(tag_notes)})."
    )
    return summary_de, summary_en


def _compute_confidence(
    has_jsonld: bool,
    date_score: float,
    has_time: bool,
    has_address: bool,
    has_raw_content: bool,
    open_door_hits: int,
) -> float:
    score = 0.45
    if has_jsonld:
        score += 0.25
    if date_score >= 3.5:
        score += 0.20
    elif date_score >= 2.0:
        score += 0.12
    elif date_score < 0:
        score -= 0.20
    if has_time:
        score += 0.08
    if has_address:
        score += 0.08
    if has_raw_content:
        score += 0.05
    if open_door_hits >= 2:
        score += 0.07
    return round(max(0.05, min(0.99, score)), 2)
