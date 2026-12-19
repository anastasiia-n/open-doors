"""Optional Gemini LLM extractor with persistent caching, RPM throttling, and pre-filtering."""

from __future__ import annotations

from datetime import date
import hashlib
import json
import os
from pathlib import Path
import time
from typing import Any, Callable, Optional

from .classification import (
    NON_EVENT_REJECT_PATTERNS,
    NO_PUBLIC_TOURS_PATTERNS,
    OPEN_DOOR_POSITIVE_PATTERNS,
    _LOCKED_DOOR_RESEARCH_EXEMPT_RE,
    _SCHOOL_KITA_EXCLUDE_RE,
    _classify_event_sector,
    _translate_title_to_en,
)
from .date_parsing import _utc_now_iso
from .location import _infer_venue_name
from .models import (
    CANONICAL_CATEGORIES,
    CANONICAL_TAGS,
    CityConfig,
    Event,
    RawCandidate,
    RejectedCandidate,
    make_event_id,
)


class GeminiExtractor:
    """Optional Gemini LLM extractor with persistent content-hash cache and RPM throttling.

    Caching by `(model, window_bucket, url, sha256(text))` and pacing calls with
    `min_interval_seconds` keeps scheduled runs safely within Gemini's free-tier quotas.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = "gemini-3.5-flash-lite",
        cache_path: Optional[str | Path] = None,
        min_interval_seconds: float = 4.5,
        max_retries: int = 2,
        sleep_fn: Callable[[float], None] = time.sleep,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self.api_key = api_key if api_key is not None else os.getenv("GEMINI_API_KEY", "").strip()
        self.model = model
        self.cache_path = Path(cache_path) if cache_path else None
        self.min_interval_seconds = max(0.0, float(min_interval_seconds))
        self.max_retries = max(0, int(max_retries))
        self._sleep = sleep_fn
        self._clock = clock_fn
        self._last_call_ts: Optional[float] = None
        self._client = None
        self._cache: dict[str, dict[str, Any]] = {}
        self.calls_made: int = 0
        self.cache_hits: int = 0
        self.prefilter_skips: int = 0
        self.errors_count: int = 0
        self.last_error: Optional[str] = None
        self._disabled_reason: Optional[str] = None
        self._consecutive_rate_limits: int = 0
        if self.cache_path and self.cache_path.exists():
            self._load_cache()

    def _load_cache(self) -> None:
        if not self.cache_path:
            return
        try:
            data = json.loads(self.cache_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self._cache = data
        except (OSError, json.JSONDecodeError):
            self._cache = {}

    def save_cache(self) -> None:
        """Persist cached LLM extraction responses to disk if `cache_path` is set."""
        if not self.cache_path:
            return
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(
            json.dumps(self._cache, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    def _make_cache_key(
        self,
        url: str,
        cleaned_text: str,
        from_date: date,
        horizon_days: int,
    ) -> str:
        text_sig = hashlib.sha256(cleaned_text[:4000].encode("utf-8", errors="ignore")).hexdigest()[:16]
        window_bucket = f"{from_date.year}-{from_date.month:02d}:{horizon_days}"
        return f"{self.model}|{window_bucket}|{url.rstrip('/')}|{text_sig}"

    def _throttle(self) -> None:
        if self.min_interval_seconds <= 0:
            return
        now = self._clock()
        if self._last_call_ts is not None:
            wait = self.min_interval_seconds - (now - self._last_call_ts)
            if wait > 0:
                self._sleep(wait)
        self._last_call_ts = self._clock()

    def is_available(self) -> bool:
        """Return True if an API key and the `google-genai` client (or injected stub) are ready."""
        if not self.api_key:
            return False
        if self._client is not None:
            return True
        try:
            import google.genai  # type: ignore  # noqa: F401
            return True
        except ImportError:
            return False

    def _get_client(self) -> Any:
        if self._client is None:
            from google import genai  # type: ignore
            self._client = genai.Client(api_key=self.api_key)
        return self._client

    def _build_prompt(
        self,
        candidate: RawCandidate,
        cleaned_text: str,
        city_config: CityConfig,
        from_date: date,
        horizon_days: int,
    ) -> str:
        return (
            "You are a strict event verification and extraction engine for German "
            "'Tag der offenen Tür' (open doors / behind-the-scenes) events.\n"
            f"Target metro area: {city_config.name_de} ({city_config.name_en}), "
            f"within {city_config.radius_km} km.\n"
            f"Discovery window: {from_date.isoformat()} + {horizon_days} days.\n"
            "Rules:\n"
            "1. Only mark is_valid_open_doors_event=true if this page describes a real public "
            "open-doors event, behind-the-scenes tour, or city-wide open event at a place "
            "normally closed to walk-in visitors (infrastructure, factories, labs, civic/backstage, "
            "studios). Reject schools, Kitas, music schools, and student-recruitment info fairs.\n"
            "2. Extract ONLY an explicit full calendar date (YYYY-MM-DD) for the event itself. "
            "Do NOT use application deadlines, copyright years, or vague '2027' placeholders. "
            "If no explicit date exists, set start_date=null.\n"
            "3. Preserve original title_de and summary_de, and provide accurate, natural English "
            "title_en and summary_en.\n"
            "4. Categories must be a subset of: open_doors_classic, city_wide_open_event, "
            "behind_the_scenes_tour.\n"
            "5. Tags must be a subset of: registration_required, free_entry, kid_friendly, "
            "city_wide_event.\n"
            "Return strict JSON with keys: is_valid_open_doors_event (bool), "
            "rejection_reason (string|null), title_de, title_en, summary_de, summary_en, "
            "start_date (YYYY-MM-DD|null), end_date (YYYY-MM-DD|null), start_time (HH:MM|null), "
            "end_time (HH:MM|null), venue_name, address (string|null), city, categories (array), "
            "tags (array), confidence_score (0..1).\n\n"
            f"URL: {candidate.url}\n"
            f"TITLE: {candidate.title}\n"
            f"SNIPPET: {candidate.snippet}\n"
            f"PAGE TEXT:\n{cleaned_text[:6000]}"
        )

    def extract(
        self,
        candidate: RawCandidate,
        cleaned_text: str,
        city_config: CityConfig,
        from_date: date,
        horizon_days: int,
    ) -> Optional[dict[str, Any]]:
        """Extract structured event JSON via Gemini, consulting cache and retrying HTTP 429s."""
        if not self.is_available() or self._disabled_reason:
            return None

        cache_key = self._make_cache_key(candidate.url, cleaned_text, from_date, horizon_days)
        cached = self._cache.get(cache_key)
        if isinstance(cached, dict) and isinstance(cached.get("result"), dict):
            self.cache_hits += 1
            return cached["result"]

        prompt = self._build_prompt(candidate, cleaned_text, city_config, from_date, horizon_days)
        client = self._get_client()

        for attempt in range(self.max_retries + 1):
            self._throttle()
            try:
                self.calls_made += 1
                resp = client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config={"response_mime_type": "application/json", "temperature": 0.0},
                )
                parsed = json.loads(resp.text)
                if isinstance(parsed, dict):
                    self._consecutive_rate_limits = 0
                    self._cache[cache_key] = {
                        "url": candidate.url,
                        "cached_at": _utc_now_iso(),
                        "result": parsed,
                    }
                    self.save_cache()
                    return parsed
                return None
            except Exception as exc:
                msg = str(exc).lower()
                is_rate_limit = "429" in msg or "resource_exhausted" in msg or "quota" in msg
                if is_rate_limit and attempt < self.max_retries:
                    backoff = max(self.min_interval_seconds, 10.0) * (attempt + 1)
                    self._sleep(backoff)
                    continue
                self.errors_count += 1
                self.last_error = f"{type(exc).__name__}: {str(exc)[:220]}"
                if self.errors_count <= 5:
                    print(
                        f"[Gemini] error #{self.errors_count} on {self.model}: {self.last_error}",
                        flush=True,
                    )
                if any(
                    fatal in msg
                    for fatal in (
                        "404",
                        "not_found",
                        "not found",
                        "api_key_invalid",
                        "api key not valid",
                        "permission_denied",
                        "403",
                    )
                ):
                    self._disabled_reason = self.last_error
                    print(
                        f"[Gemini] disabling LLM for remainder of run (fatal error): {self._disabled_reason}",
                        flush=True,
                    )
                elif is_rate_limit:
                    self._consecutive_rate_limits += 1
                    if "perday" in msg or "daily" in msg or self._consecutive_rate_limits >= 3:
                        self._disabled_reason = self.last_error
                        print(
                            f"[Gemini] quota exhausted; falling back to rules for remainder of run.",
                            flush=True,
                        )
                return None
        return None


def _passes_llm_prefilter(title: str, combined_text: str) -> tuple[bool, Optional[str]]:
    """Cheap deterministic gate so Gemini free-tier quota is never spent on obvious non-events."""
    head = f"{title}\n{combined_text[:1500]}"
    for reject_reason, reject_pat in NON_EVENT_REJECT_PATTERNS:
        if reject_pat.search(head):
            return False, reject_reason
    if NO_PUBLIC_TOURS_PATTERNS.search(combined_text[:15000]):
        return False, "no_public_tours"
    if not any(pat.search(combined_text[:30000]) for pat in OPEN_DOOR_POSITIVE_PATTERNS):
        return False, "not_open_doors_event"
    return True, None


def _extract_event_via_llm(
    candidate: RawCandidate,
    title: str,
    combined_text: str,
    city_config: CityConfig,
    from_date: date,
    horizon_days: int,
    llm_extractor: GeminiExtractor,
    now_iso: str,
) -> tuple[bool, Optional[Event], Optional[RejectedCandidate]]:
    """Attempt LLM extraction; returns `(handled, event, rejection)`."""
    ok_for_llm, prefilter_reason = _passes_llm_prefilter(title, combined_text)
    if not ok_for_llm:
        llm_extractor.prefilter_skips += 1
        return (
            True,
            None,
            RejectedCandidate(
                candidate.url,
                title,
                prefilter_reason or "not_open_doors_event",
                "Skipped LLM call via cheap pre-filter",
            ),
        )

    llm_data = llm_extractor.extract(candidate, combined_text, city_config, from_date, horizon_days)
    if not isinstance(llm_data, dict):
        return False, None, None

    if not llm_data.get("is_valid_open_doors_event", False):
        return (
            True,
            None,
            RejectedCandidate(
                candidate.url,
                title,
                "llm_rejected_non_event",
                str(llm_data.get("rejection_reason") or "Not an open-doors event"),
            ),
        )

    start_d = llm_data.get("start_date")
    if not start_d:
        return (
            True,
            None,
            RejectedCandidate(candidate.url, title, "no_explicit_date", "LLM found no explicit date"),
        )

    venue = str(llm_data.get("venue_name") or "").strip() or _infer_venue_name(
        title, combined_text, candidate.url, city_config.name_de, city_config=city_config
    )
    title_de = str(llm_data.get("title_de") or title).strip()
    title_en = str(
        llm_data.get("title_en") or _translate_title_to_en(title_de, venue, city_config)
    ).strip()
    cats = [c for c in llm_data.get("categories", []) if c in CANONICAL_CATEGORIES] or [
        "open_doors_classic"
    ]
    tags = [t for t in llm_data.get("tags", []) if t in CANONICAL_TAGS]

    event_sector = _classify_event_sector(
        f"{title_de}\n{venue}\n{combined_text[:2500]}", cats, candidate.sector_hint
    )

    title_venue_block = f"{title_de}\n{venue}"
    is_locked_door_exempt = event_sector in (
        "water_energy_infra",
        "factory_industry",
        "brewery_food",
        "aviation_transit",
        "emergency_civic",
    ) or bool(_LOCKED_DOOR_RESEARCH_EXEMPT_RE.search(title_venue_block))
    if not is_locked_door_exempt and (
        _SCHOOL_KITA_EXCLUDE_RE.search(title_venue_block)
        or cats == ["school_uni_info_day"]
    ):
        return (
            True,
            None,
            RejectedCandidate(
                candidate.url,
                title_de,
                "school_or_kita_excluded",
                "Excluded by Locked-Door policy (school, Kita, or applicant info day)",
            ),
        )

    event = Event(
        id=make_event_id(start_d, venue, title_de),
        title_de=title_de,
        title_en=title_en,
        summary_de=str(llm_data.get("summary_de") or "").strip(),
        summary_en=str(llm_data.get("summary_en") or "").strip(),
        start_date=start_d,
        end_date=llm_data.get("end_date") or start_d,
        start_time=llm_data.get("start_time"),
        end_time=llm_data.get("end_time"),
        venue_name=venue,
        address=llm_data.get("address"),
        city=str(llm_data.get("city") or city_config.name_de).strip(),
        lat=None,
        lon=None,
        distance_km=None,
        categories=cats,
        tags=tags,
        primary_source_url=candidate.url,
        source_urls=[candidate.url],
        confidence_score=float(llm_data.get("confidence_score", 0.8)),
        last_checked_at=now_iso,
        sector=event_sector,
    )
    return True, event, None
