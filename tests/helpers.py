"""Shared test factories for Open Doors collector unit tests."""

from __future__ import annotations

from collector.models import Event


def _make_event(**overrides) -> Event:
    base = dict(
        id="evt_test",
        title_de="Tag der offenen Tür – Test",
        title_en="Open Doors Day – Test",
        summary_de="Einblicke hinter die Kulissen.",
        summary_en="Behind-the-scenes open doors event.",
        start_date="2027-02-20",
        end_date="2027-02-20",
        start_time="10:00",
        end_time="16:00",
        venue_name="Biomedizinisches Centrum (BMC)",
        address="Großhaderner Str. 9, 82152 Planegg-Martinsried",
        city="Planegg-Martinsried",
        lat=48.1097,
        lon=11.4596,
        distance_km=9.1,
        categories=["open_doors_classic"],
        tags=["free_entry"],
        primary_source_url="https://www.med.lmu.de/bmc/event",
        source_urls=["https://www.med.lmu.de/bmc/event"],
        confidence_score=0.85,
        last_checked_at="2026-12-18T18:00:00+00:00",
    )
    base.update(overrides)
    return Event(**base)

