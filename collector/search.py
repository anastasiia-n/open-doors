"""Zero-quota, €0/month pluggable discovery providers.

Providers included:
- DirectSourceProvider: Official institutional pages, portals, RSS/Atom, and iCal (.ics) feeds.
- GoogleNewsRSSProvider: Free Google News RSS search (no API key required).
- DuckDuckGoProvider: Free web search via `ddgs` or DuckDuckGo HTML endpoint.
- CompositeZeroQuotaProvider: Combines Direct + Google News RSS + DuckDuckGo.
- FileSeedProvider: Offline JSON snapshot ingestion for deterministic runs and tests.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timezone
import html
import json
from pathlib import Path
import re
import time
from typing import Any, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, unquote, urlencode, urljoin, urlparse
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

from .health import SourceFetchRecord, compute_content_hash, detect_fetch_anomaly
from .models import CityConfig, DirectSource, RawCandidate
from .queries import DiscoveryQuery

DEFAULT_USER_AGENT = "OpenDoorsCollector/0.3 (+https://github.com/open-doors)"
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_DDG_LINK_RE = re.compile(
    r'<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
_DDG_SNIPPET_RE = re.compile(
    r'<a[^>]+class="[^"]*result__snippet[^"]*"[^>]*>(.*?)</a>|'
    r'<div[^>]+class="[^"]*result__snippet[^"]*"[^>]*>(.*?)</div>',
    re.IGNORECASE | re.DOTALL,
)
_ATOM_NS = "{http://www.w3.org/2005/Atom}"

_OPTIONAL_CANDIDATE_FIELDS = (
    "category_hint",
    "sector_hint",
    "booking_mode_hint",
    "schedule_summary_de",
    "schedule_summary_en",
    "price_info",
    "adapter",
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _strip_html(raw: str) -> str:
    return html.unescape(_HTML_TAG_RE.sub(" ", raw)).strip()


def _parse_rss_items(
    root: ET.Element,
    query: str,
    category_hint: Optional[str],
    provider: str,
    now_iso: str,
) -> list[RawCandidate]:
    candidates: list[RawCandidate] = []
    for item in root.findall(".//item"):
        link = (item.findtext("link") or "").strip()
        if not link:
            continue
        title = (item.findtext("title") or "").strip()
        desc = _strip_html(item.findtext("description") or "")
        candidates.append(
            RawCandidate(
                url=link,
                title=html.unescape(title),
                snippet=desc,
                raw_content="",
                content_type="text",
                query=query,
                category_hint=category_hint,
                provider=provider,
                fetched_at=now_iso,
            )
        )
    return candidates


def _parse_atom_entries(
    root: ET.Element,
    query: str,
    category_hint: Optional[str],
    provider: str,
    now_iso: str,
) -> list[RawCandidate]:
    candidates: list[RawCandidate] = []
    entries = root.findall(f".//{_ATOM_NS}entry") or root.findall(".//entry")
    for entry in entries:
        link_el = entry.find(f"{_ATOM_NS}link")
        if link_el is None:
            link_el = entry.find("link")
        link = (link_el.attrib.get("href", "") if link_el is not None else "").strip()
        if not link:
            continue
        title = (entry.findtext(f"{_ATOM_NS}title") or entry.findtext("title") or "").strip()
        summary = (
            entry.findtext(f"{_ATOM_NS}summary")
            or entry.findtext(f"{_ATOM_NS}content")
            or entry.findtext("summary")
            or ""
        )
        candidates.append(
            RawCandidate(
                url=link,
                title=html.unescape(title),
                snippet=_strip_html(summary),
                raw_content="",
                content_type="text",
                query=query,
                category_hint=category_hint,
                provider=provider,
                fetched_at=now_iso,
            )
        )
    return candidates


def parse_rss_or_atom_xml(
    xml_text: str,
    query: str = "",
    category_hint: Optional[str] = None,
    provider: str = "rss",
) -> list[RawCandidate]:
    """Parse RSS 2.0 or Atom XML into RawCandidate items using stdlib only.

    Args:
        xml_text: Raw XML document string.
        query: Discovery query or feed label for provenance.
        category_hint: Optional canonical category hint.
        provider: Provider name to attach to returned candidates.

    Returns:
        List of parsed RawCandidate records, or an empty list on invalid XML.
    """
    if not xml_text or not xml_text.strip():
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    now_iso = _utc_now_iso()
    candidates = _parse_rss_items(root, query, category_hint, provider, now_iso)
    if candidates:
        return candidates
    return _parse_atom_entries(root, query, category_hint, provider, now_iso)


def _format_ical_dt(raw: str) -> str:
    """Convert iCal `YYYYMMDD` or `YYYYMMDDTHHMMSS[Z]` into ISO `YYYY-MM-DD[THH:MM]`."""
    match = re.match(r"^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2}))?", raw.strip())
    if not match:
        return ""
    date_part = f"{match.group(1)}-{match.group(2)}-{match.group(3)}"
    if match.group(4) and match.group(5):
        return f"{date_part}T{match.group(4)}:{match.group(5)}"
    return date_part


def _parse_vevent_fields(block: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in block.splitlines():
        line = line.strip()
        if ":" not in line:
            continue
        raw_key, val = line.split(":", 1)
        key = raw_key.split(";", 1)[0].upper()
        fields[key] = (
            val.replace("\\n", "\n").replace("\\,", ",").replace("\\;", ";").strip()
        )
    return fields


def parse_ical_vevents(
    ics_text: str,
    source_url: str,
    category_hint: Optional[str] = None,
    provider: str = "ical",
) -> list[RawCandidate]:
    """Parse iCalendar (.ics) VEVENT blocks into structured RawCandidate items.

    Args:
        ics_text: Raw RFC 5545 iCalendar payload.
        source_url: Feed URL used as fallback when a VEVENT has no URL property.
        category_hint: Optional canonical category hint.
        provider: Provider name to attach to returned candidates.

    Returns:
        List of RawCandidate objects embedding schema.org Event JSON-LD.
    """
    if not ics_text or "BEGIN:VEVENT" not in ics_text:
        return []

    # RFC 5545 §3.1 allows long content lines to fold across CRLF/LF + single space/tab.
    unfolded = re.sub(r"\r?\n[ \t]", "", ics_text)
    now_iso = _utc_now_iso()
    candidates: list[RawCandidate] = []

    for block in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", unfolded, flags=re.DOTALL):
        fields = _parse_vevent_fields(block)
        summary = fields.get("SUMMARY", "").strip()
        dtstart = _format_ical_dt(fields.get("DTSTART", ""))
        if not summary or not dtstart:
            continue

        dtend = _format_ical_dt(fields.get("DTEND", ""))
        location = fields.get("LOCATION", "").strip()
        description = fields.get("DESCRIPTION", "").strip()
        event_url = fields.get("URL", "").strip() or source_url

        # Emit a schema.org/Event JSON-LD wrapper so extract.py reuses one structured path
        # for exact start/end timestamps and venue location without duplicating iCal logic.
        ld_event: dict[str, Any] = {
            "@context": "https://schema.org",
            "@type": "Event",
            "name": summary,
            "startDate": dtstart,
            "description": description or summary,
        }
        if dtend:
            ld_event["endDate"] = dtend
        if location:
            ld_event["location"] = {"@type": "Place", "name": location, "address": location}

        raw_html = (
            "<html><head>"
            f'<script type="application/ld+json">{json.dumps(ld_event, ensure_ascii=False)}</script>'
            f"</head><body><h1>{html.escape(summary)}</h1>"
            f"<p>{html.escape(dtstart)} {html.escape(location)}</p>"
            f"<p>{html.escape(description)}</p></body></html>"
        )
        candidates.append(
            RawCandidate(
                url=event_url,
                title=summary,
                snippet=f"{summary} — {dtstart} — {location}. {description[:240]}".strip(),
                raw_content=raw_html,
                content_type="html",
                query=f"ical:{source_url}",
                category_hint=category_hint,
                provider=provider,
                fetched_at=now_iso,
            )
        )

    return candidates


def _merge_candidate(store: dict[str, RawCandidate], incoming: RawCandidate) -> None:
    """Merge an incoming candidate into `store` keyed by normalized URL, keeping richest fields."""
    key = incoming.url.rstrip("/")
    existing = store.get(key)
    if existing is None:
        store[key] = incoming
        return

    if len(incoming.raw_content) > len(existing.raw_content):
        existing.raw_content = incoming.raw_content
        existing.content_type = incoming.content_type
    if len(incoming.snippet) > len(existing.snippet):
        existing.snippet = incoming.snippet
    if len(incoming.title) > len(existing.title):
        existing.title = incoming.title

    if incoming.schedule_hint and (not existing.schedule_hint or incoming.schedule_hint == "both"):
        existing.schedule_hint = incoming.schedule_hint
    if existing.recurrence_weekdays is None and incoming.recurrence_weekdays is not None:
        existing.recurrence_weekdays = list(incoming.recurrence_weekdays)

    for attr in _OPTIONAL_CANDIDATE_FIELDS:
        if not getattr(existing, attr) and getattr(incoming, attr):
            setattr(existing, attr, getattr(incoming, attr))


def _decode_http_bytes(raw_bytes: bytes, content_type_header: str, header_charset: Optional[str]) -> str:
    """Decode HTTP payload honoring declared charset before falling back to UTF-8 / Latin-1."""
    candidates: list[str] = []
    if header_charset:
        candidates.append(header_charset)
    charset_m = re.search(r"charset=([A-Za-z0-9._-]+)", content_type_header, re.IGNORECASE)
    if charset_m:
        candidates.append(charset_m.group(1))
    candidates.extend(("utf-8", "cp1252", "latin-1"))

    seen: set[str] = set()
    for enc in candidates:
        enc_l = enc.strip().lower()
        if not enc_l or enc_l in seen:
            continue
        seen.add(enc_l)
        try:
            return raw_bytes.decode(enc_l)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw_bytes.decode("utf-8", errors="replace")


def _http_get_text_with_status(
    url: str,
    timeout_s: float = 15.0,
    max_bytes: int = 1_200_000,
) -> tuple[str, str, int]:
    """Fetch a URL politely and return `(body_text, content_type, http_status)`."""
    req = Request(
        url,
        headers={
            "User-Agent": DEFAULT_USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml,text/calendar,*/*;q=0.8",
            "Accept-Language": "de-DE,de;q=0.9,en;q=0.7",
        },
    )
    with urlopen(req, timeout=timeout_s) as resp:
        status = int(getattr(resp, "status", 200) or 200)
        ctype = resp.headers.get("Content-Type", "").lower()
        header_charset = resp.headers.get_content_charset()
        raw_bytes = resp.read(max_bytes)
        body = _decode_http_bytes(raw_bytes, ctype, header_charset)
        return body, ctype, status


def _http_get_text(url: str, timeout_s: float = 15.0, max_bytes: int = 1_200_000) -> tuple[str, str]:
    """Fetch a URL politely and return `(body_text, content_type)`."""
    body, ctype, _ = _http_get_text_with_status(url, timeout_s=timeout_s, max_bytes=max_bytes)
    return body, ctype


def _schedule_hint_for_kind(kind: str) -> str:
    if kind == "recurring_tour":
        return "recurring"
    if kind == "both":
        return "both"
    return "dated"


class SearchProvider(ABC):
    """Abstract base class for pluggable discovery backends."""

    name: str = "base"

    def get_fetch_records(self) -> list[SourceFetchRecord]:
        """Return per-source fetch telemetry from the most recent search() call."""
        return list(getattr(self, "_fetch_records", []))

    @abstractmethod
    def search(
        self,
        queries: list[DiscoveryQuery],
        max_results_per_query: int = 10,
    ) -> list[RawCandidate]:
        """Execute discovery and return deduplicated raw candidates."""


class FileSeedProvider(SearchProvider):
    """Offline provider ingesting pre-fetched JSON snapshots for deterministic runs and tests."""

    name = "seed"

    def __init__(self, snapshot_path: str | Path) -> None:
        self.snapshot_path = Path(snapshot_path)

    def search(
        self,
        queries: list[DiscoveryQuery],
        max_results_per_query: int = 10,
    ) -> list[RawCandidate]:
        """Load and merge raw candidates from the configured snapshot JSON file.

        Raises:
            FileNotFoundError: If `snapshot_path` does not exist.
        """
        if not self.snapshot_path.exists():
            raise FileNotFoundError(f"Seed snapshot not found: {self.snapshot_path}")

        payload = json.loads(self.snapshot_path.read_text(encoding="utf-8"))
        candidates_by_url: dict[str, RawCandidate] = {}

        if isinstance(payload, list):
            for item in payload:
                cand = RawCandidate.from_dict(item)
                if cand.url:
                    _merge_candidate(candidates_by_url, cand)
            return list(candidates_by_url.values())

        for item in payload.get("candidates", []):
            cand = RawCandidate.from_dict(item)
            if cand.url:
                _merge_candidate(candidates_by_url, cand)

        self._ingest_search_blocks(payload, candidates_by_url)
        self._apply_extract_overrides(payload, candidates_by_url)
        return list(candidates_by_url.values())

    @staticmethod
    def _ingest_search_blocks(
        payload: dict[str, Any],
        candidates_by_url: dict[str, RawCandidate],
    ) -> None:
        default_ts = str(payload.get("generated_at") or _utc_now_iso())
        for search_block in payload.get("searches", []):
            query_str = str(search_block.get("query", ""))
            cat_hint = search_block.get("category_hint")
            for res in search_block.get("results", []):
                cand = RawCandidate(
                    url=str(res.get("url", "")).strip(),
                    title=str(res.get("title", "")).strip(),
                    snippet=str(res.get("content") or res.get("snippet") or "").strip(),
                    raw_content=str(res.get("raw_content") or "").strip(),
                    content_type=str(res.get("content_type") or "markdown"),
                    query=query_str,
                    category_hint=cat_hint,
                    provider="seed_snapshot",
                    fetched_at=default_ts,
                )
                if cand.url:
                    _merge_candidate(candidates_by_url, cand)

    @staticmethod
    def _apply_extract_overrides(
        payload: dict[str, Any],
        candidates_by_url: dict[str, RawCandidate],
    ) -> None:
        extract_map: dict[str, str] = {}
        for ext in payload.get("extracts", []):
            url = str(ext.get("url", "")).strip()
            raw = str(ext.get("raw_content") or "").strip()
            if url and raw:
                extract_map[url] = raw
                extract_map[url.rstrip("/")] = raw

        for url, cand in candidates_by_url.items():
            matched_raw = extract_map.get(url) or extract_map.get(url.rstrip("/"))
            if matched_raw and len(matched_raw) > len(cand.raw_content):
                cand.raw_content = matched_raw


_HUB_CHILD_LINK_RE = re.compile(
    r'<a\b[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
_HUB_OPEN_DOOR_RE = re.compile(
    r"(?:tag[-_\s]+der[-_\s]+offenen[-_\s]+t[üu]r|open[-_\s]+lab(?:[-_\s]+day)?|open[-_\s]+day|"
    r"open[-_\s]+doors|\btdot\b|hinter[-_\s]+d(?:ie|en)[-_\s]+kulissen|"
    r"tag[-_\s]+der[-_\s]+offenen[-_\s]+baustelle|baustellenf[üu]hrung)",
    re.IGNORECASE,
)
_HUB_SKIP_EXT_RE = re.compile(r"\.(?:pdf|jpe?g|png|gif|svg|webp|zip|mp4|mp3|ics|css|js)(?:\?|$)", re.I)
_HUB_SKIP_HOSTS = (
    "mvhs.de",
    "mvg.de",
    "domagkateliers.com",
    "tag-der-offenen-toepferei.de",
    "tag-der-schiene.de",
    "tag-der-staedtebaufoerderung.de",
    "wdrmaus.de",
    "byak.de",
    "vda.archiv.net",
    "forschungscampus-garching.de",
)


def extract_hub_child_urls(base_url: str, html_body: str, max_links: int = 5) -> list[str]:
    """Discover same-domain child event URLs matching open-doors keywords from a listing hub."""
    parsed_base = urlparse(base_url)
    base_host = parsed_base.netloc.lower().replace("www.", "")
    if not base_host or any(skip in base_host for skip in _HUB_SKIP_HOSTS):
        return []
    # Do not crawl children when the configured URL is already a dedicated open-doors leaf page.
    if _HUB_OPEN_DOOR_RE.search(parsed_base.path):
        return []

    norm_base = base_url.split("#")[0].rstrip("/")
    found: list[str] = []
    seen: set[str] = {norm_base}

    for match in _HUB_CHILD_LINK_RE.finditer(html_body):
        raw_href = html.unescape(match.group(1)).strip()
        if not raw_href or raw_href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        anchor_text = _strip_html(match.group(2))
        resolved = urljoin(base_url, raw_href).split("#")[0]
        if _HUB_SKIP_EXT_RE.search(resolved):
            continue
        parsed_child = urlparse(resolved)
        if parsed_child.scheme not in ("http", "https"):
            continue
        child_host = parsed_child.netloc.lower().replace("www.", "")
        if child_host != base_host:
            continue
        # Skip query-only variations of the same path (e.g. `?print=yes`).
        if parsed_child.path.rstrip("/") == parsed_base.path.rstrip("/"):
            continue
        norm_child = resolved.rstrip("/")
        if norm_child in seen:
            continue
        # Require open-doors signal in URL path or anchor text and prefer detail-like paths.
        if not _HUB_OPEN_DOOR_RE.search(f"{parsed_child.path} {anchor_text}"):
            continue
        if any(bad in parsed_child.path.lower() for bad in ("/suche", "/search", "/impressum", "/datenschutz")):
            continue
        seen.add(norm_child)
        found.append(resolved)
        if len(found) >= max_links:
            break
    return found


class DirectSourceProvider(SearchProvider):
    """Zero-quota fetcher for official municipal, university, research, and portal feeds."""

    name = "direct"

    def __init__(
        self,
        sources: tuple[DirectSource, ...] | list[DirectSource],
        delay_s: float = 0.5,
        timeout_s: float = 15.0,
        max_hub_children: int = 5,
    ) -> None:
        self.sources = list(sources)
        self.delay_s = delay_s
        self.timeout_s = timeout_s
        self.max_hub_children = max_hub_children

    def search(
        self,
        queries: list[DiscoveryQuery],
        max_results_per_query: int = 10,
    ) -> list[RawCandidate]:
        """Fetch every configured DirectSource and record per-source health telemetry."""
        candidates: dict[str, RawCandidate] = {}
        self._fetch_records: list[SourceFetchRecord] = []
        now_iso = _utc_now_iso()

        for idx, src in enumerate(self.sources):
            if idx > 0 and self.delay_s > 0:
                time.sleep(self.delay_s)
            parsed_items, record = self._fetch_single_source(src, now_iso)
            self._fetch_records.append(record)
            for cand in parsed_items:
                _merge_candidate(candidates, cand)

        return list(candidates.values())

    def _fetch_hub_children(
        self,
        src: DirectSource,
        parent_body: str,
        now_iso: str,
    ) -> list[RawCandidate]:
        if src.kind != "dated_event" or src.source_type != "html" or self.max_hub_children <= 0:
            return []
        child_urls = extract_hub_child_urls(src.url, parent_body, max_links=self.max_hub_children)
        children: list[RawCandidate] = []
        for c_url in child_urls:
            if self.delay_s > 0:
                time.sleep(min(self.delay_s, 0.3))
            try:
                c_body, c_ctype, c_status = _http_get_text_with_status(c_url, timeout_s=self.timeout_s)
            except (HTTPError, URLError, OSError):
                continue
            anom_status, _ = detect_fetch_anomaly(c_status, c_body, "html")
            if anom_status != "ok" or ("html" not in c_ctype and "<html" not in c_body.lower()):
                continue
            children.append(
                RawCandidate(
                    url=c_url,
                    title="",
                    snippet="",
                    raw_content=c_body,
                    content_type="html",
                    query=f"direct_hub:{src.name}",
                    category_hint=src.category_hint,
                    schedule_hint="dated",
                    sector_hint=src.sector,
                    provider="direct_html",
                    fetched_at=now_iso,
                )
            )
        return children

    def _fetch_single_source(
        self,
        src: DirectSource,
        now_iso: str,
    ) -> tuple[list[RawCandidate], SourceFetchRecord]:
        source_key = f"direct:{src.url.rstrip('/')}"
        try:
            body, ctype, http_status = _http_get_text_with_status(src.url, timeout_s=self.timeout_s)
        except HTTPError as exc:
            status, detail = detect_fetch_anomaly(exc.code, "", src.source_type, str(exc))
            return [], SourceFetchRecord(
                source_key=source_key,
                name=src.name,
                url=src.url,
                source_type=src.source_type,
                http_status=exc.code,
                status=status,
                detail=detail,
            )
        except (URLError, OSError) as exc:
            status, detail = detect_fetch_anomaly(None, "", src.source_type, str(exc))
            return [], SourceFetchRecord(
                source_key=source_key,
                name=src.name,
                url=src.url,
                source_type=src.source_type,
                http_status=None,
                status=status,
                detail=detail,
            )

        status, detail = detect_fetch_anomaly(http_status, body, src.source_type)
        parsed_items = (
            self._parse_direct_response(src, body, ctype, now_iso) if status == "ok" else []
        )
        if status == "ok":
            hub_children = self._fetch_hub_children(src, body, now_iso)
            if hub_children:
                # When a dated_event hub links directly to dedicated child event pages
                # (e.g. TUM Terminübersicht, LMU BMC Veranstaltungsübersicht), prefer the
                # dedicated child pages so overview hubs never mash up dates and venues.
                parsed_items = hub_children
        record = SourceFetchRecord(
            source_key=source_key,
            name=src.name,
            url=src.url,
            source_type=src.source_type,
            http_status=http_status,
            bytes_fetched=len(body.encode("utf-8", errors="ignore")),
            content_hash=compute_content_hash(body[:40000]),
            candidates_found=len(parsed_items),
            status=status,
            detail=detail,
        )
        return parsed_items, record

    @staticmethod
    def _parse_direct_response(
        src: DirectSource,
        body: str,
        ctype: str,
        now_iso: str,
    ) -> list[RawCandidate]:
        schedule_hint = _schedule_hint_for_kind(src.kind)
        if src.source_type == "rss" or "xml" in ctype or body.lstrip().startswith("<?xml"):
            items = parse_rss_or_atom_xml(
                body,
                query=f"direct:{src.name}",
                category_hint=src.category_hint,
                provider="direct_rss",
            )
            for cand in items:
                cand.schedule_hint = schedule_hint
                cand.sector_hint = src.sector
            return items

        if src.source_type == "ical" or "text/calendar" in ctype or "BEGIN:VCALENDAR" in body:
            items = parse_ical_vevents(
                body,
                source_url=src.url,
                category_hint=src.category_hint,
                provider="direct_ical",
            )
            for cand in items:
                cand.schedule_hint = "dated"
                cand.sector_hint = src.sector
            return items

        return [
            RawCandidate(
                url=src.url,
                title=src.name,
                snippet="",
                raw_content=body,
                content_type="html",
                query=f"direct:{src.name}",
                category_hint=src.category_hint,
                schedule_hint=schedule_hint,
                sector_hint=src.sector,
                provider="direct_html",
                fetched_at=now_iso,
            )
        ]


class GoogleNewsRSSProvider(SearchProvider):
    """Zero-quota, no-API-key German web & news discovery via Google News RSS."""

    name = "google_news_rss"
    ENDPOINT = "https://news.google.com/rss/search"

    def __init__(
        self,
        hl: str = "de",
        gl: str = "DE",
        ceid: str = "DE:de",
        delay_s: float = 0.6,
        timeout_s: float = 15.0,
    ) -> None:
        self.hl = hl
        self.gl = gl
        self.ceid = ceid
        self.delay_s = delay_s
        self.timeout_s = timeout_s

    def build_rss_url(self, query: str) -> str:
        """Build a Google News RSS search URL for the configured locale."""
        params = urlencode({"q": query, "hl": self.hl, "gl": self.gl, "ceid": self.ceid})
        return f"{self.ENDPOINT}?{params}"

    def search(
        self,
        queries: list[DiscoveryQuery],
        max_results_per_query: int = 10,
    ) -> list[RawCandidate]:
        """Run all discovery queries against Google News RSS and deduplicate hits."""
        candidates: dict[str, RawCandidate] = {}
        self._fetch_records: list[SourceFetchRecord] = []
        ok_queries = 0
        failed_queries = 0
        last_error = ""

        for idx, dq in enumerate(queries):
            if idx > 0 and self.delay_s > 0:
                time.sleep(self.delay_s)
            url = self.build_rss_url(dq.query)
            try:
                xml_body, _, _ = _http_get_text_with_status(url, timeout_s=self.timeout_s)
                ok_queries += 1
            except (HTTPError, URLError, OSError) as exc:
                failed_queries += 1
                last_error = str(exc)
                continue

            parsed = parse_rss_or_atom_xml(
                xml_body,
                query=dq.query,
                category_hint=dq.category_hint,
                provider=self.name,
            )
            for cand in parsed[:max_results_per_query]:
                _merge_candidate(candidates, cand)

        if queries:
            status = "ok" if ok_queries > 0 else "http_error"
            detail = (
                ""
                if ok_queries > 0
                else f"All {failed_queries} RSS queries failed ({last_error})"
            )
            self._fetch_records.append(
                SourceFetchRecord(
                    source_key="search:google_news_rss",
                    name="Google News RSS Search",
                    url=self.ENDPOINT,
                    source_type="search_engine",
                    http_status=200 if ok_queries > 0 else None,
                    candidates_found=len(candidates),
                    status=status,
                    detail=detail,
                )
            )

        return list(candidates.values())


class DuckDuckGoProvider(SearchProvider):
    """Zero-quota web search via `ddgs`/`duckduckgo_search` or the DuckDuckGo HTML endpoint."""

    name = "duckduckgo"
    HTML_ENDPOINT = "https://html.duckduckgo.com/html/"

    def __init__(
        self,
        region: str = "de-de",
        fetch_html_top_n: int = 12,
        delay_s: float = 1.0,
        timeout_s: float = 15.0,
    ) -> None:
        self.region = region
        self.fetch_html_top_n = fetch_html_top_n
        self.delay_s = delay_s
        self.timeout_s = timeout_s

    def _search_via_ddgs_lib(
        self,
        query: str,
        max_results: int,
    ) -> Optional[list[dict[str, str]]]:
        """Use `ddgs` or legacy `duckduckgo_search` if installed; return None otherwise."""
        ddgs_cls = None
        for mod_name in ("ddgs", "duckduckgo_search"):
            try:
                mod = __import__(mod_name, fromlist=["DDGS"])
                ddgs_cls = getattr(mod, "DDGS", None)
                if ddgs_cls is not None:
                    break
            except ImportError:
                continue
        if ddgs_cls is None:
            return None

        try:
            with ddgs_cls() as ddgs:
                rows = list(ddgs.text(query, region=self.region, max_results=max_results))
            return [
                {
                    "url": str(r.get("href") or r.get("link") or "").strip(),
                    "title": str(r.get("title") or "").strip(),
                    "snippet": str(r.get("body") or r.get("snippet") or "").strip(),
                }
                for r in rows
                if r.get("href") or r.get("link")
            ]
        except Exception:
            return None

    @staticmethod
    def parse_duckduckgo_html(html_body: str) -> list[dict[str, str]]:
        """Parse search results from DuckDuckGo's lightweight HTML page using stdlib only."""
        snippets = [
            html.unescape(_HTML_TAG_RE.sub("", m.group(1) or m.group(2) or "")).strip()
            for m in _DDG_SNIPPET_RE.finditer(html_body)
        ]
        results: list[dict[str, str]] = []
        for idx, match in enumerate(_DDG_LINK_RE.finditer(html_body)):
            raw_href = html.unescape(match.group(1)).strip()
            title = html.unescape(_HTML_TAG_RE.sub("", match.group(2))).strip()
            # DuckDuckGo wraps outbound links in `//duckduckgo.com/l/?uddg=<encoded_url>`.
            qs = parse_qs(urlparse(raw_href).query)
            final_url = unquote(qs["uddg"][0]) if "uddg" in qs else raw_href
            if final_url.startswith("//"):
                final_url = "https:" + final_url
            if not final_url.startswith("http"):
                continue
            snippet = snippets[idx] if idx < len(snippets) else ""
            results.append({"url": final_url, "title": title, "snippet": snippet})
        return results

    def _search_via_html(self, query: str, max_results: int) -> list[dict[str, str]]:
        params = urlencode({"q": query, "kl": self.region})
        req = Request(
            f"{self.HTML_ENDPOINT}?{params}",
            headers={"User-Agent": DEFAULT_USER_AGENT, "Accept": "text/html"},
        )
        try:
            with urlopen(req, timeout=self.timeout_s) as resp:
                body = resp.read(400_000).decode("utf-8", errors="ignore")
            return self.parse_duckduckgo_html(body)[:max_results]
        except (HTTPError, URLError, OSError):
            return []

    def search(
        self,
        queries: list[DiscoveryQuery],
        max_results_per_query: int = 10,
    ) -> list[RawCandidate]:
        """Run discovery queries on DuckDuckGo and enrich the top hits with raw HTML."""
        candidates: dict[str, RawCandidate] = {}
        self._fetch_records: list[SourceFetchRecord] = []
        now_iso = _utc_now_iso()

        for idx, dq in enumerate(queries):
            if idx > 0 and self.delay_s > 0:
                time.sleep(self.delay_s)
            rows = self._search_via_ddgs_lib(dq.query, max_results_per_query)
            if rows is None:
                rows = self._search_via_html(dq.query, max_results_per_query)
            for row in rows:
                cand = RawCandidate(
                    url=row["url"],
                    title=row["title"],
                    snippet=row["snippet"],
                    raw_content="",
                    content_type="html",
                    query=dq.query,
                    category_hint=dq.category_hint,
                    provider=self.name,
                    fetched_at=now_iso,
                )
                _merge_candidate(candidates, cand)

        cand_list = list(candidates.values())
        for cand in cand_list[: self.fetch_html_top_n]:
            try:
                body, ctype = _http_get_text(cand.url, timeout_s=self.timeout_s)
                if "html" in ctype or "<html" in body.lower():
                    cand.raw_content = body
                    cand.content_type = "html"
            except Exception:
                continue

        if queries:
            status = "ok" if cand_list else "bot_blocked"
            detail = (
                ""
                if cand_list
                else (
                    "DuckDuckGo returned 0 results across all queries "
                    "(possible rate limit or HTML change)"
                )
            )
            self._fetch_records.append(
                SourceFetchRecord(
                    source_key="search:duckduckgo",
                    name="DuckDuckGo Web Search",
                    url=self.HTML_ENDPOINT,
                    source_type="search_engine",
                    http_status=200 if cand_list else None,
                    candidates_found=len(cand_list),
                    status=status,
                    detail=detail,
                )
            )

        return cand_list


class CompositeZeroQuotaProvider(SearchProvider):
    """Default live €0/month provider combining Direct Sources, Google News RSS, and DuckDuckGo."""

    name = "free_composite"

    def __init__(self, city_config: CityConfig) -> None:
        self.providers: list[SearchProvider] = [
            DirectSourceProvider(city_config.direct_sources),
            GoogleNewsRSSProvider(),
            DuckDuckGoProvider(),
        ]
        self._fetch_records: list[SourceFetchRecord] = []

    def search(
        self,
        queries: list[DiscoveryQuery],
        max_results_per_query: int = 10,
    ) -> list[RawCandidate]:
        """Run all zero-quota child providers and merge their candidates and telemetry."""
        merged: dict[str, RawCandidate] = {}
        self._fetch_records = []
        for prov in self.providers:
            try:
                results = prov.search(queries, max_results_per_query=max_results_per_query)
            except Exception:
                continue
            self._fetch_records.extend(prov.get_fetch_records())
            for cand in results:
                _merge_candidate(merged, cand)
        return list(merged.values())
