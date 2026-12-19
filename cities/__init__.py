"""City plugin registry and auto-discovery for Open Doors.

Adding a new city requires creating a package under `cities/<slug>/` that exports
a `CITY_PLUGIN: CityPlugin` instance—no edits to `collector/` are needed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import importlib
import pkgutil
import re
from typing import Callable, Optional

from collector.models import CityConfig, Event, RawCandidate

ConcreteAdapterFn = Callable[[str, str, CityConfig], list[Event]]
AdapterMatcherFn = Callable[[RawCandidate], Optional[str]]
LocationOverrideFn = Callable[
    [str, str, str, Optional[str], str, CityConfig],
    tuple[Optional[str], str],
]


@dataclass(frozen=True)
class CityPlugin:
    """Self-contained regional configuration and parsing hooks for one city.

    Attributes:
        config: Core geographic, postal, landmark, and direct-source configuration.
        aliases: Case-insensitive CLI/lookup aliases (e.g. "muenchen", "münchen").
        known_coordinates: Offline venue, postal-code, and surrounding-town `(lat, lon)` table.
        adapters: Named concrete-date parsers `(raw_text, source_url, city_config) -> list[Event]`.
        adapter_matcher: Optional callable mapping a `RawCandidate` to an adapter name.
        tour_link_hints: Organizer keyword groups used to link concrete dates to parent tours.
        landmark_queries: Optional city-specific query templates
            `(query_template, category_hint, label, rotation_group)` supporting `{year}`.
        tour_location_overrides: Optional hook correcting address/city for known regional tours.
        event_location_overrides: Optional hook correcting address/city for known regional events.
        postal_city_map: Optional 5-digit postal code to canonical town name overrides.
        priority_surrounding_towns: Lowercase town names prioritized when disambiguating addresses.
        town_aliases: Lowercase town alias to canonical display name mapping.
        specific_venue_patterns: Compiled regexes extracting official regional venue names.
        venue_url_overrides: URL substring to canonical venue name mapping.
        local_location_tokens: Extra neighborhood/district tokens belonging to the core city.
        aggregator_domains: Regional event aggregator domains ranked below official organizers.
    """

    config: CityConfig
    aliases: tuple[str, ...] = ()
    known_coordinates: dict[str, tuple[float, float]] = field(default_factory=dict)
    adapters: dict[str, ConcreteAdapterFn] = field(default_factory=dict)
    adapter_matcher: Optional[AdapterMatcherFn] = None
    tour_link_hints: tuple[tuple[str, tuple[str, ...]], ...] = ()
    landmark_queries: tuple[tuple[str, str, str, int], ...] = ()
    tour_location_overrides: Optional[LocationOverrideFn] = None
    event_location_overrides: Optional[LocationOverrideFn] = None
    postal_city_map: dict[str, str] = field(default_factory=dict)
    priority_surrounding_towns: frozenset[str] = field(default_factory=frozenset)
    town_aliases: dict[str, str] = field(default_factory=dict)
    specific_venue_patterns: tuple[re.Pattern[str], ...] = ()
    venue_url_overrides: dict[str, str] = field(default_factory=dict)
    local_location_tokens: tuple[str, ...] = ()
    aggregator_domains: tuple[str, ...] = ()

    def city_name_tokens(self) -> set[str]:
        """Return all lowercase tokens identifying the core city itself."""
        tokens = {
            self.config.slug.strip().lower(),
            self.config.name_de.strip().lower(),
            self.config.name_en.strip().lower(),
        }
        tokens.update(alias.strip().lower() for alias in self.aliases if alias.strip())
        return {tok for tok in tokens if tok}


_PLUGINS_BY_SLUG: dict[str, CityPlugin] = {}
_ALIASES_TO_SLUG: dict[str, str] = {}
_DISCOVERED = False


def register_city_plugin(plugin: CityPlugin) -> None:
    """Register a `CityPlugin` under its canonical slug and all configured aliases."""
    slug = plugin.config.slug.strip().lower()
    _PLUGINS_BY_SLUG[slug] = plugin
    for key in (
        slug,
        plugin.config.name_de.strip().lower(),
        plugin.config.name_en.strip().lower(),
        *(alias.strip().lower() for alias in plugin.aliases),
    ):
        if key:
            _ALIASES_TO_SLUG[key] = slug


def _ensure_discovered() -> None:
    """Auto-import every subpackage under `cities/` that exports `CITY_PLUGIN`."""
    global _DISCOVERED
    if _DISCOVERED:
        return
    # Set early so nested imports inside city modules cannot recurse infinitely.
    _DISCOVERED = True
    for module_info in pkgutil.iter_modules(__path__):
        if module_info.name.startswith("_"):
            continue
        mod = importlib.import_module(f"{__name__}.{module_info.name}")
        plugin = getattr(mod, "CITY_PLUGIN", None)
        if isinstance(plugin, CityPlugin):
            register_city_plugin(plugin)


def list_cities() -> list[CityPlugin]:
    """Return all registered `CityPlugin` instances sorted by canonical slug."""
    _ensure_discovered()
    return [_PLUGINS_BY_SLUG[slug] for slug in sorted(_PLUGINS_BY_SLUG)]


def list_city_slugs() -> list[str]:
    """Return all registered canonical city slugs in sorted order."""
    _ensure_discovered()
    return sorted(_PLUGINS_BY_SLUG)


def get_city_plugin(slug: str) -> CityPlugin:
    """Look up a registered `CityPlugin` by case-insensitive slug or alias.

    Args:
        slug: City slug or alias such as "munich", "muenchen", or "München".

    Returns:
        The matching `CityPlugin`.

    Raises:
        ValueError: If no city plugin is registered under `slug`.
    """
    _ensure_discovered()
    key = slug.strip().lower()
    canonical = _ALIASES_TO_SLUG.get(key)
    if canonical is None:
        available = ", ".join(sorted(_PLUGINS_BY_SLUG))
        raise ValueError(f"Unknown city '{slug}'. Available cities: {available}")
    return _PLUGINS_BY_SLUG[canonical]


def try_get_city_plugin(slug: str) -> Optional[CityPlugin]:
    """Return the registered `CityPlugin` for `slug`, or `None` for ad-hoc configs."""
    try:
        return get_city_plugin(slug)
    except ValueError:
        return None


def get_city_config(slug: str) -> CityConfig:
    """Look up the `CityConfig` for a registered city slug or alias."""
    return get_city_plugin(slug).config


__all__ = [
    "AdapterMatcherFn",
    "CityPlugin",
    "ConcreteAdapterFn",
    "LocationOverrideFn",
    "get_city_config",
    "get_city_plugin",
    "list_cities",
    "list_city_slugs",
    "register_city_plugin",
    "try_get_city_plugin",
]
