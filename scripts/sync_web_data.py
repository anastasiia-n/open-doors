#!/usr/bin/env python3
"""Sync per-city collector outputs (`data/<slug>/events.json`) into `web/data/`.

Validates and copies each discovered city's `events.json` into
`web/data/<slug>/events.json` and generates the `web/data/cities.json` manifest
consumed by the static frontend.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys
from typing import Any, Optional


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_and_validate_events_payload(source: Path) -> dict[str, Any]:
    """Read and validate a collector `events.json` payload.

    Args:
        source: Path to a city's `events.json`.

    Returns:
        Parsed JSON payload dictionary.

    Raises:
        FileNotFoundError: If `source` does not exist.
        ValueError: If `source` does not contain a valid `events` JSON object.
    """
    if not source.exists():
        raise FileNotFoundError(f"Source events file not found: {source}")

    with source.open("r", encoding="utf-8") as fh:
        payload = json.load(fh)

    if not isinstance(payload, dict) or not isinstance(payload.get("events"), list):
        raise ValueError(f"Invalid events.json structure in {source}")
    return payload


def sync_events(source: Path, destination: Path) -> dict[str, Any]:
    """Validate and copy a single city's `events.json` payload into `web/data/<slug>/`."""
    payload = load_and_validate_events_payload(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    return payload


def load_and_validate_annual_anchors_payload(source: Path) -> dict[str, Any]:
    """Read and validate an optional `cities/<slug>/annual_anchors.json` payload.

    Args:
        source: Path to a city's `annual_anchors.json`.

    Returns:
        Parsed JSON payload dictionary.

    Raises:
        FileNotFoundError: If `source` does not exist.
        ValueError: If `source` does not contain a valid `anchors` list structure.
    """
    if not source.exists():
        raise FileNotFoundError(f"Annual anchors file not found: {source}")

    with source.open("r", encoding="utf-8") as fh:
        payload = json.load(fh)

    if not isinstance(payload, dict) or not isinstance(payload.get("anchors"), list):
        raise ValueError(f"Invalid annual_anchors.json structure in {source}")

    for idx, anchor in enumerate(payload["anchors"]):
        if not isinstance(anchor, dict):
            raise ValueError(f"Invalid anchor entry at index {idx} in {source}")
        month = anchor.get("month")
        if not isinstance(month, int) or month < 1 or month > 12:
            raise ValueError(f"Invalid month {month!r} at anchor index {idx} in {source}")
        if not anchor.get("id") or not (anchor.get("title_en") or anchor.get("title_de")):
            raise ValueError(f"Missing id or title at anchor index {idx} in {source}")
    return payload


def sync_annual_anchors(source: Path, destination: Path) -> dict[str, Any]:
    """Validate and copy a city's `annual_anchors.json` into `web/data/<slug>/`."""
    payload = load_and_validate_annual_anchors_payload(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    return payload


def discover_city_event_files(data_dir: Path) -> dict[str, Path]:
    """Return a sorted `{slug: events_json_path}` map for all `data/<slug>/events.json`."""
    discovered: dict[str, Path] = {}
    if not data_dir.exists():
        return discovered
    for entry in sorted(data_dir.iterdir()):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        events_file = entry / "events.json"
        if events_file.is_file():
            discovered[entry.name.lower()] = events_file
    return discovered


def build_city_manifest_entry(
    slug: str,
    payload: dict[str, Any],
    annual_anchors_payload: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Build one city summary record for `web/data/cities.json`."""
    city = payload.get("city") if isinstance(payload.get("city"), dict) else {}
    canonical_slug = str(city.get("slug") or slug).strip().lower()
    entry: dict[str, Any] = {
        "slug": canonical_slug,
        "name_de": str(city.get("name_de") or canonical_slug.title()),
        "name_en": str(city.get("name_en") or canonical_slug.title()),
        "center_name": str(city.get("center_name") or ""),
        "radius_km": float(city.get("radius_km") or 30.0),
        "dated_events_count": len(payload.get("events", [])),
        "recurring_tours_count": len(payload.get("recurring_tours", [])),
        "data_path": f"./data/{canonical_slug}/events.json",
        "generated_at": payload.get("generated_at"),
    }
    if annual_anchors_payload is not None and isinstance(
        annual_anchors_payload.get("anchors"), list
    ):
        entry["annual_anchors_path"] = f"./data/{canonical_slug}/annual_anchors.json"
        entry["annual_anchor_count"] = len(annual_anchors_payload["anchors"])
    return entry


def sync_all_cities(
    data_dir: Path,
    web_data_dir: Path,
    cities: Optional[list[str]] = None,
    default_city: Optional[str] = None,
    cities_dir: Optional[Path] = None,
) -> dict[str, Any]:
    """Sync one or all cities from `data/<slug>/events.json` (and optional
    `cities/<slug>/annual_anchors.json`) into `web/data/` and write `cities.json`.

    Args:
        data_dir: Root directory containing per-city `data/<slug>/events.json` folders.
        web_data_dir: Target static web data directory (`web/data/`).
        cities: Optional subset of city slugs to copy; if None, syncs every discovered city.
        default_city: Optional preferred default city slug for `cities.json`.
        cities_dir: Optional root directory containing per-city plugin folders
            (`cities/<slug>/annual_anchors.json`); defaults to `data_dir.parent / "cities"`.

    Returns:
        The written `cities.json` manifest dictionary.
    """
    discovered = discover_city_event_files(data_dir)
    if cities:
        target_slugs = [c.strip().lower() for c in cities if c.strip()]
        missing = [slug for slug in target_slugs if slug not in discovered]
        if missing:
            raise FileNotFoundError(
                f"No events.json found under {data_dir} for city slug(s): {', '.join(missing)}"
            )
    else:
        target_slugs = sorted(discovered.keys())
        if not target_slugs:
            raise FileNotFoundError(f"No data/<city>/events.json files found under {data_dir}")

    resolved_cities_dir = cities_dir if cities_dir is not None else (data_dir.parent / "cities")

    web_data_dir.mkdir(parents=True, exist_ok=True)
    # Remove any legacy root-level web/data/events.json left over from single-city layout.
    stale_root = web_data_dir / "events.json"
    if stale_root.exists():
        stale_root.unlink()

    synced_payloads: dict[str, dict[str, Any]] = {}
    synced_anchors: dict[str, dict[str, Any]] = {}
    for slug in target_slugs:
        src = discovered[slug]
        dst = web_data_dir / slug / "events.json"
        synced_payloads[slug] = sync_events(src, dst)

        anchors_src = resolved_cities_dir / slug / "annual_anchors.json"
        anchors_dst = web_data_dir / slug / "annual_anchors.json"
        if anchors_src.is_file():
            synced_anchors[slug] = sync_annual_anchors(anchors_src, anchors_dst)

    # Rebuild the manifest across all currently synced cities under web/data/<slug>/events.json
    # so syncing a single --city updates its metadata without dropping other cities.
    manifest_cities: list[dict[str, Any]] = []
    for slug, events_path in sorted(discover_city_event_files(web_data_dir).items()):
        payload = synced_payloads.get(slug) or load_and_validate_events_payload(events_path)
        anchors_payload = synced_anchors.get(slug)
        if anchors_payload is None:
            existing_anchors = web_data_dir / slug / "annual_anchors.json"
            if existing_anchors.is_file():
                anchors_payload = load_and_validate_annual_anchors_payload(existing_anchors)
        manifest_cities.append(build_city_manifest_entry(slug, payload, anchors_payload))

    slugs_in_manifest = [entry["slug"] for entry in manifest_cities]
    chosen_default = (
        default_city.strip().lower()
        if (default_city and default_city.strip().lower() in slugs_in_manifest)
        else ("munich" if "munich" in slugs_in_manifest else slugs_in_manifest[0])
    )

    manifest: dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at": _utc_now_iso(),
        "default_city": chosen_default,
        "cities": manifest_cities,
    }
    manifest_path = web_data_dir / "cities.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return manifest


def main(argv: Optional[list[str]] = None) -> int:
    """CLI entrypoint returning 0 on success or 1 on error."""
    repo_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(
        description=(
            "Copy data/<city>/events.json into web/data/<city>/events.json and "
            "generate web/data/cities.json."
        )
    )
    parser.add_argument(
        "--city",
        action="append",
        dest="cities",
        default=None,
        help="Specific city slug to sync (repeatable; default: sync all discovered cities)",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=repo_root / "data",
        help="Source data directory containing <city>/events.json (default: data/)",
    )
    parser.add_argument(
        "--web-data-dir",
        type=Path,
        default=repo_root / "web" / "data",
        help="Destination web data directory (default: web/data/)",
    )
    parser.add_argument(
        "--cities-dir",
        type=Path,
        default=repo_root / "cities",
        help="Source city plugins directory containing <city>/annual_anchors.json (default: cities/)",
    )
    parser.add_argument(
        "--default-city",
        default=None,
        help="Preferred default_city slug for web/data/cities.json",
    )
    args = parser.parse_args(argv)

    try:
        manifest = sync_all_cities(
            data_dir=args.data_dir,
            web_data_dir=args.web_data_dir,
            cities=args.cities,
            default_city=args.default_city,
            cities_dir=args.cities_dir,
        )
    except Exception as exc:
        print(f"Error syncing web data: {exc}", file=sys.stderr)
        return 1

    for entry in manifest["cities"]:
        anchors_suffix = (
            f", {entry['annual_anchor_count']} annual anchors"
            if entry.get("annual_anchor_count")
            else ""
        )
        print(
            f"Synced {entry['slug']} -> {entry['data_path']} "
            f"({entry['dated_events_count']} dated events, "
            f"{entry['recurring_tours_count']} recurring tours{anchors_suffix})"
        )
    print(
        f"Wrote manifest: {args.web_data_dir / 'cities.json'} "
        f"(default_city={manifest['default_city']}, total={len(manifest['cities'])})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
