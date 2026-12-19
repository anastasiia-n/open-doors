"""Rotating German discovery query builder parameterized by CityConfig & date window."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

from .models import CityConfig

GERMAN_MONTHS: dict[int, str] = {
    1: "Januar",
    2: "Februar",
    3: "März",
    4: "April",
    5: "Mai",
    6: "Juni",
    7: "Juli",
    8: "August",
    9: "September",
    10: "Oktober",
    11: "November",
    12: "Dezember",
}

ROTATION_SLOT_COUNT = 3


@dataclass(frozen=True)
class DiscoveryQuery:
    """A single search query with its category hint and rotation group."""

    query: str
    category_hint: str
    label: str
    rotation_group: int


def _window_months_and_years(from_date: date, horizon_days: int) -> tuple[list[str], list[int]]:
    """Return ordered German month names and unique years covered by the discovery window."""
    end_date = from_date + timedelta(days=horizon_days)
    months: list[str] = []
    years: list[int] = []
    cur = date(from_date.year, from_date.month, 1)

    while cur <= end_date:
        month_name = GERMAN_MONTHS[cur.month]
        if month_name not in months:
            months.append(month_name)
        if cur.year not in years:
            years.append(cur.year)
        if cur.month == 12:
            cur = date(cur.year + 1, 1, 1)
        else:
            cur = date(cur.year, cur.month + 1, 1)

    return months, years


def _format_or_clause(terms: tuple[str, ...] | list[str]) -> str:
    """Format search terms into an OR-joined clause, quoting multi-word phrases."""
    formatted = [f'"{term}"' if " " in term else term for term in terms if term.strip()]
    return " OR ".join(formatted)


def _plugin_extra_queries(city: CityConfig, primary_year: int) -> list[DiscoveryQuery]:
    """Load optional city-specific query templates from the registered `CityPlugin`."""
    from cities import try_get_city_plugin

    plugin = try_get_city_plugin(city.slug)
    if plugin is None or not plugin.landmark_queries:
        return []
    return [
        DiscoveryQuery(
            query=template.format(year=primary_year, city_de=city.name_de, city_en=city.name_en),
            category_hint=category_hint,
            label=label,
            rotation_group=rotation_group,
        )
        for template, category_hint, label, rotation_group in plugin.landmark_queries
    ]


def build_discovery_queries(
    city: CityConfig,
    from_date: date,
    horizon_days: int = 90,
    rotation_slot: Optional[int] = None,
    max_queries: Optional[int] = None,
) -> list[DiscoveryQuery]:
    """Build rotating German discovery queries for a CityConfig and date window.

    Queries are split into 3 rotation groups (0..2) so frequent scheduled runs can
    cycle through a subset per execution to stay polite to free search endpoints.

    Args:
        city: Target metro configuration (name, surrounding towns, and landmark terms).
        from_date: Inclusive start date of the discovery window.
        horizon_days: Length of the discovery window in days.
        rotation_slot: Optional slot index (modulo 3) to run only one group.
        max_queries: Optional cap on the number of returned queries.

    Returns:
        Ordered list of DiscoveryQuery objects.
    """
    months, years = _window_months_and_years(from_date, horizon_days)
    primary_year = years[-1]
    year_clause = f"({' OR '.join(str(y) for y in years)})" if len(years) > 1 else str(primary_year)
    upcoming_months = months[-3:] if len(months) > 3 else months
    month_clause = " OR ".join(upcoming_months)

    core_towns = city.surrounding_towns[:8]
    extra_towns = city.surrounding_towns[8:16]
    town_clause_a = " OR ".join(core_towns) if core_towns else city.name_de
    town_clause_b = " OR ".join(extra_towns) if extra_towns else city.name_de

    landmark_terms = city.landmark_terms or (
        "Oper",
        "Rundfunk",
        f"Flughafen {city.name_de}",
        "Verkehrsbetriebe",
        "Forschungszentrum",
    )
    landmark_clause = _format_or_clause(landmark_terms)

    all_queries: list[DiscoveryQuery] = [
        # Group 0: Classic open doors, emergency services, utilities/science & inner surrounding ring.
        DiscoveryQuery(
            query=f'"Tag der offenen Tür" {city.name_de} ({month_clause}) {primary_year}',
            category_hint="open_doors_classic",
            label="classic_core_months",
            rotation_group=0,
        ),
        DiscoveryQuery(
            query=(
                f'"Tag der offenen Tür" {city.name_de} '
                '("Freiwillige Feuerwehr" OR Feuerwehr OR Polizei OR THW '
                f"OR Klinikum OR Forschung OR Bauernhof) {primary_year}"
            ),
            category_hint="open_doors_classic",
            label="classic_emergency_civic",
            rotation_group=0,
        ),
        DiscoveryQuery(
            query=(
                "(Betriebsbesichtigung OR Werksführung OR Kanalführung "
                "OR Sternwarte OR Forschungszentrum OR Kraftwerk) "
                f"({city.name_de} OR {town_clause_a}) {primary_year}"
            ),
            category_hint="behind_the_scenes_tour",
            label="utilities_science_backstage",
            rotation_group=0,
        ),
        DiscoveryQuery(
            query=f'"Tag der offenen Tür" ({town_clause_a}) {primary_year}',
            category_hint="open_doors_classic",
            label="classic_surrounding_ring_1",
            rotation_group=0,
        ),
        # Group 1: Water/energy infrastructure, factories, breweries & backstage landmarks.
        DiscoveryQuery(
            query=(
                "(Klärwerk OR Wasserwerk OR Heizkraftwerk OR Stadtentwässerung "
                'OR Stadtwerke) (Führung OR Besichtigung OR "Tag der offenen Tür") '
                f"{city.name_de} {primary_year}"
            ),
            category_hint="behind_the_scenes_tour",
            label="infra_water_energy",
            rotation_group=1,
        ),
        DiscoveryQuery(
            query=(
                "(Werksführung OR Betriebsführung OR Brauereiführung "
                'OR "Blick hinter die Kulissen" OR Besichtigung) '
                f"{city.name_de} {primary_year}"
            ),
            category_hint="behind_the_scenes_tour",
            label="factory_brewery_backstage",
            rotation_group=1,
        ),
        DiscoveryQuery(
            query=(
                '("Führung" "hinter die Kulissen" OR "Tag der offenen Tür") '
                f"({landmark_clause}) {primary_year}"
            ),
            category_hint="behind_the_scenes_tour",
            label="backstage_landmarks",
            rotation_group=1,
        ),
        *_plugin_extra_queries(city, primary_year),
        DiscoveryQuery(
            query=(
                '("Tag des offenen Denkmals" OR "Lange Nacht der Museen" '
                'OR "Lange Nacht der Wissenschaft" OR "Offene Ateliers" '
                f'OR "Offene Werkstätten") {city.name_de} {year_clause}'
            ),
            category_hint="city_wide_open_event",
            label="city_wide_specials",
            rotation_group=1,
        ),
        # Group 2: Construction/ephemeral infra, architecture/archives/craft & outer surrounding ring.
        DiscoveryQuery(
            query=(
                '(Baustellenführung OR "Tag der offenen Baustelle" '
                'OR "Tag der Schiene" OR Probebetrieb) '
                f"{city.name_de} {year_clause}"
            ),
            category_hint="behind_the_scenes_tour",
            label="construction_ephemeral_infra",
            rotation_group=2,
        ),
        DiscoveryQuery(
            query=(
                '(Architektouren OR "Tag der Architektur" OR "Tag der Archive" '
                'OR "Türen auf mit der Maus" OR "Tag der offenen Töpferei" '
                f'OR "Offene Ateliers") {city.name_de} {year_clause}'
            ),
            category_hint="city_wide_open_event",
            label="architecture_archives_craft",
            rotation_group=2,
        ),
        DiscoveryQuery(
            query=f'"Tag der offenen Tür" ({town_clause_b}) {primary_year}',
            category_hint="open_doors_classic",
            label="classic_surrounding_ring_2",
            rotation_group=2,
        ),
    ]

    if rotation_slot is not None:
        slot = rotation_slot % ROTATION_SLOT_COUNT
        selected = [q for q in all_queries if q.rotation_group == slot]
    else:
        selected = all_queries

    if max_queries is not None and max_queries > 0:
        return selected[:max_queries]

    return selected
