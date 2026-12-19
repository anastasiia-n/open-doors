# Open Doors

**Discover behind-the-scenes tours and occasional open days at places normally closed to the public.**

[Browse the live site →](https://anastasiia-n.github.io/open-doors/)

Open Doors collects upcoming public visits to working factories, research labs, transit depots, infrastructure facilities, backstage theatres, civic buildings, and open studios — the kinds of places that rarely appear on regular event calendars.

---

## Features

- **Calendar, List & Map Views** — Explore upcoming dated visits, filter by topic or distance (`km`), and export events to Apple or Google Calendar.
- **Year-Round Visits** — Browse venues that offer regular bookable behind-the-scenes tours throughout the year.
- **12-Month Season Radar** — See major annual and biennial open days across the whole year, with one-click early reminders ahead of registration windows.
- **Bilingual Interface** — Switch between English and the local language while keeping original venue names visible for booking and wayfinding.

### Available Cities

| City | Coverage |
|---|---|
| **Munich** | Within `30 km` of Marienplatz — ~50 official institutional, science, infrastructure, culture & studio sources, plus 14 annual Season Radar events |

The project is built around modular city folders (`cities/<city>/`), making it straightforward to add more cities without changing the core collector or web app.

---

## How It Works

A scheduled GitHub Actions workflow checks official institutional websites, feeds, and calendars twice a week, verifies dates and locations, and publishes the updated static site to GitHub Pages.

---

## Run Locally

**Preview the web app:**
```bash
python3 -m http.server 8080 --directory web
# Open http://localhost:8080
```

**Refresh data and sync to `web/`:**
```bash
python3 -m collector --city munich --provider free --allow-nominatim
python3 scripts/sync_web_data.py
```

**Run tests:**
```bash
python3 -m unittest discover -s tests -v
node --test web/tests/frontend.test.mjs
```

---

## Adding a City

1. Create a folder under `cities/<city-slug>/` with your city's center coordinates, radius, official sources, and optional `annual_anchors.json` for the Season Radar.
2. Run the collector and `scripts/sync_web_data.py` for the new city.
3. Push your changes — the city switcher and scheduled refresh workflow detect new cities automatically.

---

## License

See [LICENSE](LICENSE).
