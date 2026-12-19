"""HTML cleaning, JSON-LD extraction, and German/English date & time range parsing."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from html.parser import HTMLParser
import json
import re
from typing import Any, Optional

try:
    from bs4 import BeautifulSoup  # type: ignore
except ImportError:  # pragma: no cover
    BeautifulSoup = None


MONTH_NAME_MAP: dict[str, int] = {
    # German full + abbreviated
    "januar": 1,
    "jänner": 1,
    "jan": 1,
    "februar": 2,
    "feb": 2,
    "märz": 3,
    "maerz": 3,
    "mär": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "mai": 5,
    "juni": 6,
    "jun": 6,
    "juli": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sept": 9,
    "sep": 9,
    "oktober": 10,
    "okt": 10,
    "november": 11,
    "nov": 11,
    "dezember": 12,
    "dez": 12,
    # English full + abbreviated
    "january": 1,
    "february": 2,
    "march": 3,
    "may": 5,
    "june": 6,
    "july": 7,
    "october": 10,
    "oct": 10,
    "december": 12,
    "dec": 12,
}

_MONTH_ALT = "|".join(sorted(MONTH_NAME_MAP.keys(), key=len, reverse=True))

_DATE_RANGE_NAMED_RE = re.compile(
    rf"\b(\d{{1,2}})\.?\s*(?:und|bis|[–—/-])\s*(\d{{1,2}})\.?\s*({_MONTH_ALT})\.?\s*(\d{{4}})\b",
    re.IGNORECASE,
)
_DATE_SINGLE_NAMED_RE = re.compile(
    rf"\b(\d{{1,2}})\\?\.?\s+({_MONTH_ALT})\.?\s+(\d{{4}})\b",
    re.IGNORECASE,
)
_DATE_EN_MDY_RE = re.compile(
    rf"\b({_MONTH_ALT})\.?\s+(\d{{1,2}}),?\s+(\d{{4}})\b",
    re.IGNORECASE,
)
_DATE_DOTTED_RE = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b")
_DATE_ISO_RE = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b")
_DATE_US_SLASH_RE = re.compile(
    r"\b(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+"
    r"(\d{1,2})/(\d{1,2})/(\d{4})\b",
    re.IGNORECASE,
)

_TIME_AMPM_RANGE_RE = re.compile(
    r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\s*(?:[–—-]|to|bis)\s*"
    r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b",
    re.IGNORECASE,
)
_TIME_DE_RANGE_RE = re.compile(
    r"\b(\d{1,2})[:.](\d{2})(?!\.\d{2,4})\s*(?:Uhr)?\s*(?:bis|[–—-]|–\s*bis)\s*"
    r"(\d{1,2})[:.](\d{2})(?!\.\d{2,4})\s*(?:Uhr)?\b",
    re.IGNORECASE,
)
_TIME_DE_HOUR_RANGE_RE = re.compile(
    r"\b(\d{1,2})\s*(?:Uhr)?\s*(?:bis|[–—-])\s*(\d{1,2})\s*Uhr\b",
    re.IGNORECASE,
)
_TIME_DE_SINGLE_RE = re.compile(
    r"(?:\b(?:ab|um|beginn:?)\s*(\d{1,2})(?::(\d{2})|\.(?=\d{2}\s*Uhr)(\d{2}))?\s*(?:Uhr)?(?!\.\d{2,4})\b|"
    r"\|\s*(\d{1,2}):(\d{2})\b)",
    re.IGNORECASE,
)

# Negative date context markers (application deadlines, office relocations, recaps, copyright).
NEGATIVE_DATE_CONTEXT = re.compile(
    r"(?:einsendeschluss|einreichfrist|bewerbungsfrist|aufnahmeverfahren|bewerbungsaufgaben|"
    r"gesch[äa]ftsstelle|sozialservice|umzug|rückblick|so\s+war\s+der\s+tag|archiv|"
    r"copyright|©|stand:|published:|ver[öo]ffentlicht|gegr[üu]ndet|osterferien|ende\s+des\s+unterrichts|"
    r"stundenplan\s+ab|karrieretag\s+f[üu]r\s+pflege|weihnachtsvorlesung|"
    r"das\s+k[öo]nnte\s+sie\s+auch\s+interessieren)",
    re.IGNORECASE,
)

POSITIVE_DATE_CONTEXT = re.compile(
    r"(?:tag\s+der\s+offenen\s+(?:t[üu]r|t[öo]pferei|baustelle)|tag\s+des\s+offenen\s+denkmals|"
    r"architektouren|tag\s+der\s+(?:schiene|archive|st[äa]dtebauf[öo]rderung)|"
    r"t[üu]r[öo]ffner-?tag|open\s+lab\s+day|offene\s+ateliers|openwestend|"
    r"campustag|open\s+campus|studieninfotag|hochschultag|lange\s+nacht|blick\s+hinter\s+die\s+kulissen|"
    r"termin\s*:|datum\s*:|wann\s*:|findet\s+am|findet\s+unser|öffnet\s+am|öffnen\s+am|"
    r"lädt\s+am|veranstalten\s+am|am\s+(?:montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag))",
    re.IGNORECASE,
)

TBD_DATE_PATTERNS = re.compile(
    r"(?:verschoben\s+auf\s+\d{4}|termin\s+steht\s+noch\s+nicht\s+fest|"
    r"datum\s+folgt|termin\s+folgt|noch\s+nicht\s+bekannt)",
    re.IGNORECASE,
)

_SOFT_404_TEXT_RE = re.compile(
    r"(?:seite\s+nicht\s+gefunden|404\s*[-–—:]\s*error|page\s+not\s+found|fehler\s*404|404\s+not\s+found)",
    re.IGNORECASE,
)

_SVG_REMNANT_RE = re.compile(
    r"(?:data:image/svg\+xml[^\s)\"']*|['\"]?/%3[eE]%3[cC]/svg%3[eE]\)?)",
    re.IGNORECASE,
)
_SKIP_NAV_PHRASE_RE = re.compile(
    r"\b(?:Zum\s+Inhalt\s+springen|Direkt\s+zum\s+Inhalt|Zur\s+Navigation\s+springen|"
    r"Skip\s+to\s+(?:main\s+)?content)\b",
    re.IGNORECASE,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class _SimpleHTMLTextExtractor(HTMLParser):
    """Fallback stdlib HTML text & JSON-LD extractor when BeautifulSoup is unavailable."""

    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._in_ld_json = False
        self._ld_chunks: list[str] = []
        self.json_ld_blocks: list[str] = []
        self.text_parts: list[str] = []
        self.title: str = ""
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        tag_l = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if tag_l == "script" and "ld+json" in attr_map.get("type", "").lower():
            self._in_ld_json = True
            self._ld_chunks = []
            return
        if tag_l in ("script", "style", "noscript", "svg", "nav", "footer", "aside"):
            self._skip_depth += 1
        elif tag_l == "title":
            self._in_title = True
        elif tag_l in ("p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "tr"):
            self.text_parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l == "script" and self._in_ld_json:
            self._in_ld_json = False
            self.json_ld_blocks.append("".join(self._ld_chunks).strip())
            self._ld_chunks = []
            return
        if tag_l in ("script", "style", "noscript", "svg", "nav", "footer", "aside") and self._skip_depth > 0:
            self._skip_depth -= 1
        elif tag_l == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_ld_json:
            self._ld_chunks.append(data)
            return
        if self._skip_depth > 0:
            return
        if self._in_title and not self.title:
            self.title = data.strip()
        self.text_parts.append(data)


def clean_html_and_extract_jsonld(raw_html: str) -> tuple[str, list[dict[str, Any]], str]:
    """Extract cleaned visible text, schema.org Event JSON-LD blocks, and HTML `<title>`.

    Args:
        raw_html: Raw HTML document, Markdown string, or plain text.

    Returns:
        Tuple `(cleaned_text, json_ld_events, html_title)`.
    """
    if not raw_html:
        return "", [], ""

    low_html = raw_html.lower()
    looks_like_html = any(tok in low_html for tok in ("<html", "</script>", "<body", "<div"))
    if not looks_like_html:
        return _normalize_whitespace(raw_html), [], ""

    json_ld_raw: list[str] = []
    html_title = ""
    cleaned_text = ""

    if BeautifulSoup is not None:
        soup = BeautifulSoup(raw_html, "html.parser")
        if soup.title and soup.title.string:
            html_title = soup.title.string.strip()
        for script in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.IGNORECASE)}):
            content = script.string or script.get_text() or ""
            if content.strip():
                json_ld_raw.append(content.strip())
        for tag in soup(["script", "style", "noscript", "svg", "nav", "footer", "aside"]):
            tag.decompose()
        for hdr in list(soup.find_all("header")):
            if hdr.find("h1") is None:
                hdr.decompose()
        for chrome in list(
            soup.find_all(
                attrs={
                    "role": re.compile(r"^(?:navigation|contentinfo|banner)$", re.IGNORECASE),
                }
            )
        ):
            if chrome.find("h1") is None:
                chrome.decompose()
        cleaned_text = soup.get_text("\n")
    else:
        parser = _SimpleHTMLTextExtractor()
        parser.feed(raw_html)
        json_ld_raw = parser.json_ld_blocks
        html_title = parser.title
        cleaned_text = "".join(parser.text_parts)

    return _normalize_whitespace(cleaned_text), _parse_json_ld_events(json_ld_raw), html_title


def _parse_json_ld_events(blocks: list[str]) -> list[dict[str, Any]]:
    """Extract schema.org Event objects from raw JSON-LD script blocks."""
    found: list[dict[str, Any]] = []

    def _walk(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                _walk(item)
            return
        if not isinstance(node, dict):
            return
        node_type = node.get("@type")
        types = node_type if isinstance(node_type, list) else ([node_type] if node_type else [])
        type_names = {str(t).split("/")[-1].lower() for t in types}
        if any(t == "event" or t.endswith("event") for t in type_names):
            found.append(node)
        if "@graph" in node:
            _walk(node["@graph"])
        for val in node.values():
            if isinstance(val, (dict, list)):
                _walk(val)

    for block in blocks:
        try:
            parsed = json.loads(block)
        except json.JSONDecodeError:
            continue
        _walk(parsed)
    return found


def _normalize_whitespace(text: str) -> str:
    text = (
        text.replace("\u00a0", " ")
        .replace("\u202f", " ")
        .replace("\u200b", "")
        .replace("\u00ad", "")
    )
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = _SVG_REMNANT_RE.sub(" ", text)
    text = _SKIP_NAV_PHRASE_RE.sub(" ", text)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


@dataclass
class ParsedDateMatch:
    """A full calendar date (or date range) matched in body text with a context relevance score."""

    start_date: date
    end_date: Optional[date]
    span: tuple[int, int]
    score: float
    raw_text: str


def _safe_date(year: int, month: int, day: int) -> Optional[date]:
    if not (2000 <= year <= 2035 and 1 <= month <= 12 and 1 <= day <= 31):
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _overlaps_existing(span: tuple[int, int], existing: list[ParsedDateMatch]) -> bool:
    return any(not (span[1] <= item.span[0] or span[0] >= item.span[1]) for item in existing)


def _append_date_match(
    matches: list[ParsedDateMatch],
    text: str,
    span: tuple[int, int],
    raw_text: str,
    start_d: Optional[date],
    end_d: Optional[date] = None,
) -> None:
    if start_d is None:
        return
    if end_d is not None and end_d < start_d:
        return
    matches.append(ParsedDateMatch(start_d, end_d, span, _score_date_context(text, span), raw_text))


def extract_german_dates(text: str) -> list[ParsedDateMatch]:
    """Parse explicit full dates (day + month + year) from German/English text with context scores.

    Only body/title dates are extracted (never URL slugs), so pages that recycle an older
    URL slug (e.g. `.../tag-der-offenen-tuer-2026`) after updating the body to 2027 remain valid.

    Args:
        text: Cleaned event title, snippet, and body text.

    Returns:
        List of ParsedDateMatch sorted highest context score first, then earliest position.
    """
    if not text:
        return []

    matches: list[ParsedDateMatch] = []

    for match in _DATE_RANGE_NAMED_RE.finditer(text):
        month = MONTH_NAME_MAP.get(match.group(3).lower())
        if month:
            year = int(match.group(4))
            _append_date_match(
                matches,
                text,
                match.span(),
                match.group(0),
                _safe_date(year, month, int(match.group(1))),
                _safe_date(year, month, int(match.group(2))),
            )

    for match in _DATE_SINGLE_NAMED_RE.finditer(text):
        if _overlaps_existing(match.span(), matches):
            continue
        month = MONTH_NAME_MAP.get(match.group(2).lower())
        if month:
            _append_date_match(
                matches,
                text,
                match.span(),
                match.group(0),
                _safe_date(int(match.group(3)), month, int(match.group(1))),
            )

    for match in _DATE_EN_MDY_RE.finditer(text):
        if _overlaps_existing(match.span(), matches):
            continue
        month = MONTH_NAME_MAP.get(match.group(1).lower())
        if month:
            _append_date_match(
                matches,
                text,
                match.span(),
                match.group(0),
                _safe_date(int(match.group(3)), month, int(match.group(2))),
            )

    for match in _DATE_DOTTED_RE.finditer(text):
        if _overlaps_existing(match.span(), matches):
            continue
        _append_date_match(
            matches,
            text,
            match.span(),
            match.group(0),
            _safe_date(int(match.group(3)), int(match.group(2)), int(match.group(1))),
        )

    for match in _DATE_ISO_RE.finditer(text):
        if _overlaps_existing(match.span(), matches):
            continue
        _append_date_match(
            matches,
            text,
            match.span(),
            match.group(0),
            _safe_date(int(match.group(1)), int(match.group(2)), int(match.group(3))),
        )

    for match in _DATE_US_SLASH_RE.finditer(text):
        if _overlaps_existing(match.span(), matches):
            continue
        _append_date_match(
            matches,
            text,
            match.span(),
            match.group(0),
            _safe_date(int(match.group(3)), int(match.group(1)), int(match.group(2))),
        )

    matches.sort(key=lambda x: (-x.score, x.span[0]))
    return matches


def _score_date_context(text: str, span: tuple[int, int]) -> float:
    start, end = span
    before_tight = text[max(0, start - 65) : start]
    after_tight = text[end : min(len(text), end + 50)]
    window = text[max(0, start - 140) : min(len(text), end + 140)]
    tight_window = text[max(0, start - 65) : min(len(text), end + 65)]
    score = 1.0

    # Dates near the title / H1 / intro are strongly indicative of the primary event date.
    if start < 220:
        score += 1.5
    elif start < 600:
        score += 0.6

    # In German notices, the open-doors phrase usually precedes the date ("Tag der offenen Tür
    # Samstag, 20. Februar 2027" or "Termin: 20. Februar 2027").
    if POSITIVE_DATE_CONTEXT.search(before_tight):
        score += 3.8
    elif POSITIVE_DATE_CONTEXT.search(after_tight):
        if re.search(
            r"^\s*,?\s*(?:vormittags|nachmittags|ganztägig)\b", after_tight, re.IGNORECASE
        ):
            score += 0.5
        else:
            score += 2.2
    elif POSITIVE_DATE_CONTEXT.search(window):
        score += 1.4

    if NEGATIVE_DATE_CONTEXT.search(tight_window):
        score -= 4.5
    elif NEGATIVE_DATE_CONTEXT.search(window):
        score -= 2.0

    return score


def extract_german_time_range(
    text: str,
    anchor_span: Optional[tuple[int, int]] = None,
) -> tuple[Optional[str], Optional[str]]:
    """Extract `(start_time, end_time)` in `HH:MM` 24-hour format near an event date."""
    if not text:
        return None, None

    if anchor_span is not None:
        start, end = anchor_span
        local = text[max(0, start - 80) : min(len(text), end + 220)]
        local_res = _extract_time_from_chunk(local)
        if local_res != (None, None):
            return local_res

    return _extract_time_from_chunk(text[:1500])


def _fmt_hhmm(hour: int, minute: int) -> Optional[str]:
    if 0 <= hour <= 23 and 0 <= minute <= 59:
        return f"{hour:02d}:{minute:02d}"
    return None


def _to_24h(hour: int, meridiem: str) -> int:
    mer = meridiem.lower()
    if mer == "pm" and hour != 12:
        return hour + 12
    if mer == "am" and hour == 12:
        return 0
    return hour


def _extract_time_from_chunk(chunk: str) -> tuple[Optional[str], Optional[str]]:
    match = _TIME_AMPM_RANGE_RE.search(chunk)
    if match:
        h1 = _to_24h(int(match.group(1)), match.group(3))
        h2 = _to_24h(int(match.group(4)), match.group(6))
        return _fmt_hhmm(h1, int(match.group(2) or 0)), _fmt_hhmm(h2, int(match.group(5) or 0))

    match = _TIME_DE_RANGE_RE.search(chunk)
    if match:
        return (
            _fmt_hhmm(int(match.group(1)), int(match.group(2))),
            _fmt_hhmm(int(match.group(3)), int(match.group(4))),
        )

    match = _TIME_DE_HOUR_RANGE_RE.search(chunk)
    if match:
        return _fmt_hhmm(int(match.group(1)), 0), _fmt_hhmm(int(match.group(2)), 0)

    match = _TIME_DE_SINGLE_RE.search(chunk)
    if match:
        if match.group(1) is not None:
            hour_val = int(match.group(1))
            min_val = int(match.group(2) or match.group(3) or 0)
            # Avoid bogus early-morning matches from stray numbers ("ab 1. Januar" etc.).
            if hour_val >= 6 or "uhr" in match.group(0).lower():
                return _fmt_hhmm(hour_val, min_val), None
        if match.group(4) is not None:
            return _fmt_hhmm(int(match.group(4)), int(match.group(5))), None

    return None, None


def _parse_iso_datetime(value: str) -> tuple[Optional[str], Optional[str]]:
    """Parse ISO-8601 date or datetime string into `(YYYY-MM-DD, HH:MM)`."""
    if not value:
        return None, None
    match = re.match(r"^(\d{4}-\d{2}-\d{2})(?:[T\s](\d{2}:\d{2}))?", value.strip())
    if not match:
        return None, None
    date_str = match.group(1)
    try:
        date.fromisoformat(date_str)
    except ValueError:
        return None, None
    return date_str, match.group(2)


@dataclass
class _JsonLdEventData:
    raw: Optional[dict[str, Any]] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    is_free: Optional[bool] = None


def _extract_jsonld_event_data(jsonld_events: list[dict[str, Any]]) -> _JsonLdEventData:
    for item in jsonld_events:
        start_d, start_t = _parse_iso_datetime(str(item.get("startDate") or ""))
        if not start_d:
            continue
        end_d, end_t = _parse_iso_datetime(str(item.get("endDate") or ""))
        lat: Optional[float] = None
        lon: Optional[float] = None
        loc = item.get("location")
        if isinstance(loc, dict) and isinstance(loc.get("geo"), dict):
            try:
                lat = float(loc["geo"].get("latitude"))
                lon = float(loc["geo"].get("longitude"))
            except (TypeError, ValueError):
                pass
        is_free: Optional[bool] = True if item.get("isAccessibleForFree") is True else None
        offers = item.get("offers")
        if isinstance(offers, dict) and str(offers.get("price", "")).strip() in ("0", "0.0", "0.00"):
            is_free = True
        return _JsonLdEventData(
            raw=item,
            start_date=start_d,
            end_date=end_d,
            start_time=start_t,
            end_time=end_t,
            lat=lat,
            lon=lon,
            is_free=is_free,
        )
    return _JsonLdEventData()
