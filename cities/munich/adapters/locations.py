"""Munich tour-linking hints and regional venue/address override rules."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from collector.models import CityConfig


# Distinctive Munich organizer fingerprints used to link concrete dated instances to parent tours.
MUNICH_TOUR_LINK_HINTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("mvg museum", ("mvg museum", "mvg.de/ueber/mvg-museum", "mvg.de/ueber-die-mvg/mvg-museum")),
    ("swm", ("swm", "stadtwerke münchen", "geothermie", "isarwerk")),
    ("klärwerk", ("klärwerk", "großlappen", "stadtentwässerung", "abwasserentsorgung-muenchen")),
    (
        "bayerischer rundfunk",
        ("bayerischer rundfunk", "bayerischen rundfunk", "br-campus", "floriansmühlstraße", "besucherservice-freimann"),
    ),
    ("bmw", ("bmw werk", "bmw group werk", "bmw-welt")),
    ("man truck", ("man truck", "man-stammwerk")),
    ("giesinger", ("giesinger bräu",)),
    ("spaten", ("spaten-franziskaner", "löwenbräu")),
    ("flughafen münchen", ("flughafen münchen", "airport-tour")),
    ("staatsoper", ("staatsoper", "nationaltheater")),
    ("bayerischer landtag", ("bayerischer landtag", "maximilianeum", "bayern.landtag.de")),
    ("residenztheater", ("residenztheater", "residenztheater.de")),
    ("gasteig hp8", ("gasteig hp8", "gasteig.de", "isarphilharmonie")),
    ("2. stammstrecke", ("2. stammstrecke", "stammstrecke-muenchen.de")),
    ("u-bahn-bau", ("u-bahn-bau", "ubahnbau-muenchen.de", "verlängerung der u5")),
    ("volkssternwarte", ("volkssternwarte", "sternwarte-muenchen.de")),
    ("ipp garching", ("plasmaphysik", "ipp.mpg.de", "asdex upgrade")),
    ("frm ii", ("frm ii", "mlz-garching.de", "heinz maier-leibnitz")),
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def apply_munich_event_location_overrides(
    title: str,
    url: str,
    combined_text: str,
    address: Optional[str],
    detected_city: str,
    city_config: CityConfig,
) -> tuple[Optional[str], str]:
    """Correct address/city for known Munich-region institutional event pages."""
    low_all = f"{title}\n{url}\n{combined_text[:1500]}".lower()
    if "biomedizinische" in low_all and "bmc" in low_all:
        return address or "Großhaderner Str. 9, 82152 Planegg-Martinsried", "Planegg-Martinsried"
    if "awo-kvmucl" in low_all or ("abenteuerland" in low_all and "gustav-heinemann-ring" in (address or "").lower()):
        # AWO Kreisverband München-Land puts its Neuperlach HQ in the footer; Abenteuerland is in Neubiberg.
        return "85579 Neubiberg", "Neubiberg"
    if "vinzentius-zv.de" in low_all:
        return address or "Westendstraße 147, 80339 München", city_config.name_de
    if "bszg.lmu-klinikum.de" in low_all:
        return address or "Pettenkoferstraße 9a, 80336 München", city_config.name_de
    if "hff-muenchen.de" in low_all:
        return address or "Bernd-Eichinger-Platz 1, 80333 München", city_config.name_de
    if "lmu.de/campustag" in low_all:
        return address or "Geschwister-Scholl-Platz 1, 80539 München", city_config.name_de
    if "bi.mpg.de" in low_all:
        return address or "Am Klopferspitz 18, 82152 Planegg-Martinsried", "Planegg-Martinsried"
    if "forschungscampus-garching.de" in low_all or "tag-der-offenen-tuer-garching" in low_all:
        return address or "Boltzmannstraße, 85748 Garching bei München", "Garching bei München"
    if "lrz.de" in low_all:
        return address or "Boltzmannstraße 1, 85748 Garching bei München", "Garching bei München"
    if "2.stammstrecke-muenchen.de" in low_all:
        return address or "Landschaftstraße 7, 80331 München", city_config.name_de
    if "bayern.landtag.de" in low_all:
        return "Max-Planck-Straße 1, 81675 München", city_config.name_de
    if "residenztheater.de" in low_all:
        return "Max-Joseph-Platz 1, 80539 München", city_config.name_de
    if "gasteig.de" in low_all:
        return "Hans-Preißinger-Straße 8, 81379 München", city_config.name_de
    if "domagkateliers.com" in low_all:
        return "Domagkstraße 33, 80807 München", city_config.name_de
    if "openwestend.de" in low_all:
        return "80339 München-Westend", city_config.name_de
    if "kunst-im-karree.de" in low_all:
        return "Georgenstraße 84, 80799 München", city_config.name_de
    if "kunst-in-sendling.de" in low_all and "tutzing" not in low_all:
        return "81369 München-Sendling", city_config.name_de
    if any(
        needle in low_all
        for needle in (
            "tag-der-offenen-toepferei.de",
            "byak.de/planen-und-bauen/architektur-baukultur/architektouren",
            "tag-der-schiene.de",
            "wdrmaus.de/tuer_oeffner_tag",
            "tag-der-staedtebaufoerderung.de",
            "vda.archiv.net/tag-der-archive",
        )
    ):
        return "Diverse Orte in München & Region", city_config.name_de
    return address, detected_city


def apply_munich_tour_location_overrides(
    title: str,
    url: str,
    combined_text: str,
    address: Optional[str],
    detected_city: str,
    city_config: CityConfig,
) -> tuple[Optional[str], str]:
    """Correct address/city for known Munich-region year-round tour pages."""
    low_all = f"{title}\n{url}\n{combined_text[:1500]}".lower()
    if "munich-airport.de" in low_all or "flughafen münchen" in low_all:
        return "Nordallee 25, 85356 München-Flughafen", "Flughafen München"
    if "weihenstephan" in low_all and "brauerei" in low_all:
        return address, "Freising"
    if "erdinger" in low_all and "brauerei" in low_all:
        return address, "Erding"
    if "staatsoper.de" in low_all or "nationaltheater" in low_all:
        return "Max-Joseph-Platz 2, 80539 München", city_config.name_de
    if "residenztheater.de" in low_all:
        return "Max-Joseph-Platz 1, 80539 München", city_config.name_de
    if "gasteig.de" in low_all:
        return "Hans-Preißinger-Straße 8, 81379 München", city_config.name_de
    if "bayern.landtag.de" in low_all:
        return "Max-Planck-Straße 1, 81675 München", city_config.name_de
    if "sternwarte-muenchen.de" in low_all:
        return "Rosenheimer Straße 145h, 81671 München", city_config.name_de
    if "2.stammstrecke-muenchen.de" in low_all:
        return "Landschaftstraße 7, 80331 München", city_config.name_de
    if "ubahnbau-muenchen.de" in low_all:
        return "Willibaldstraße 70, 80689 München", city_config.name_de
    if "mlz-garching.de" in low_all:
        return "Lichtenbergstraße 1, 85748 Garching bei München", "Garching bei München"
    if "ipp.mpg.de" in low_all:
        return "Boltzmannstraße 2, 85748 Garching bei München", "Garching bei München"
    if "maker-space.de" in low_all:
        return "Lichtenbergstraße 6, 85748 Garching bei München", "Garching bei München"
    if "fablab-muenchen.de" in low_all:
        return "Gollierstraße 70, 80339 München", city_config.name_de
    if "br.de" in low_all:
        return "Floriansmühlstraße 60, 80939 München", city_config.name_de
    if "abwasserentsorgung-muenchen" in low_all or "klärwerk gut großlappen" in low_all:
        return "Freisinger Landstraße 187, 80939 München", city_config.name_de
    if "swm.de" in low_all:
        # Avoid SWM corporate HQ (Emmy-Noether-Str. 2) overriding Isarwerk 2 location.
        if not address or "emmy-noether" in address.lower():
            return "Isarwerk 2, 81379 München", city_config.name_de
        return address, city_config.name_de
    if "bmw-welt.com" in low_all:
        return "Am Olympiapark 1, 80809 München", city_config.name_de
    if "man.eu" in low_all:
        return "Dachauer Str. 570, 80995 München", city_config.name_de
    if "mvg.de" in low_all:
        return "Ständlerstraße 20, 81549 München", city_config.name_de
    return address, detected_city
