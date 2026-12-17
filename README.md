# Flat Finder

3D building-level housing explorer and floor-plan intelligence pipeline for the **Ahmedabad–Gandhinagar** corridor (Ahmedabad AUDA, Gandhinagar GUDA, and GIFT City).

Filter societies by verified bedroom dimensions, carpet/super built-up area, BHK, buy/rent budget, builder amenities, and walking distance to parks, metro, rail, schools, and hospitals. Every metric links back to its primary source—missing fields remain empty rather than guessed.

![Python](https://img.shields.io/badge/Python-3.11+-1f2937?style=flat-square)
![MapLibre GL](https://img.shields.io/badge/MapLibre_GL-3D_Map-1f2937?style=flat-square)
![Vite](https://img.shields.io/badge/Vite-Frontend-1f2937?style=flat-square)
![Tests](https://img.shields.io/badge/Tests-41_Pytest_%7C_34_Vitest-0f766e?style=flat-square)
![MCP](https://img.shields.io/badge/MCP-Cloudflare_Functions-1f2937?style=flat-square)

---

## Dataset (`ahmedabad-gandhinagar`)

| Metric | Value | Scope |
| --- | ---: | --- |
| Mapped societies | 871 | `889` Magicbricks projects indexed, `883` geolocated across Ahmedabad, Gandhinagar & GIFT City |
| OSM building footprints | 143,794 | `308` locality polygons & `1,770` POIs (parks, metro, rail, schools, hospitals, shopping) |
| Plan-read & verified units | 416 | `1,646` floor plans & `25` brochures OCR'd + `9` hand-verified plans (`784` with bedroom bounds) |
| Dated market listings | 6,606 | `4,094` sale listings & `2,512` rent listings (with typo outlier filtering) |

---

## Map Legend

- **Bright:** Confirmed match across every active bedroom size, area, BHK, budget, amenity, and proximity filter.
- **Amber:** Likely match—all bedrooms read so far pass, though not every bedroom on the plan has been read.
- **Faint outline:** Unchecked—no bedroom sizes verified yet (neither a pass nor a fail).
- **Dark:** Does not match the active filters.

Building polygons come from OpenStreetMap where mapped. Where footprints are unavailable, procedural towers are generated from listed tower counts and labelled **"approximate shape"** on the society card (visual only; metrics are never estimated).

---

## Architecture & Workflow

### 1. End-to-End Data & OCR Pipeline

```mermaid
flowchart TB
    subgraph Ingest["1. Data Ingestion"]
        OSM["osm_fetch.py — Geofabrik PBF (Areas, 143K Buildings, POIs)"]
        MB["mb_crawl.py — Magicbricks Index, Project Pages & Listings"]
        DOCS["Floor Plans, Brochures & GujRERA Filings"]
    end

    subgraph Extract["2. Dimension Extraction & Verification"]
        OCR["plan_ocr.py & brochure_ocr.py — macOS Vision Word-Box Pairing"]
        JEV["jev_reader.py — 2-inch Cross-Check & Fallback"]
        HAND["data/verified/ — Hand-Checked Citations"]
        DOCS --> OCR --> JEV
    end

    subgraph Build["3. Spatial & Pricing Build (build_city.py)"]
        PARSE["mb_parse.py — Units, Amenities & Typo Flagging"]
        GEO["geo.py — Building Footprints & Nearest POI Distances"]
        PRICE["pricing.py — Dated Medians & Locality Rental Yield"]
        MB --> PARSE --> GEO
        OSM --> GEO
        JEV --> PRICE
        HAND --> PRICE
        GEO --> PRICE
        PRICE --> OUT["web/public/data/ — JSON, 3D GeoJSON & CSV Exports"]
    end

    subgraph Serve["4. Multi-Surface Delivery"]
        WEB["MapLibre 3D Web App (web/src/)"]
        CLI["Terminal CLI (cli/flatfinder.mjs)"]
        MCP["MCP Connector (web/functions/mcp.js)"]
        OUT --> WEB
        OUT --> CLI
        OUT --> MCP
    end
```

### 2. Search & Map Classification Flow

```mermaid
flowchart LR
    QUERY["User Filters (BHK, Size, Min Bedroom, Budget, Amenities, POI Distance)"] --> NONROOM{"Passes Non-Room Filters?"}
    NONROOM -- "No" --> DARK["Dark (Excluded)"]
    NONROOM -- "Yes" --> ROOMS{"Has Bedroom Data?"}
    ROOMS -- "No" --> FAINT["Faint Outline (Unchecked)"]
    ROOMS -- "Yes" --> CHECK{"All Bedrooms Checked & Pass?"}
    CHECK -- "All Pass" --> BRIGHT["Bright (Confirmed Match)"]
    CHECK -- "Partial Pass" --> AMBER["Amber (Likely Match)"]
    CHECK -- "Fails Min Width" --> DARK
```

---

## Bedroom Dimension Extraction

Dimensions are resolved using a strict four-tier trust hierarchy, with each unit row citing its exact source:

1. **Checked by hand ([`data/verified/ahmedabad-gandhinagar.json`](data/verified/ahmedabad-gandhinagar.json)):** Dimensions transcribed directly from official brochures or GujRERA filings with source URL and page citations.
2. **Floor plan OCR ([`pipeline/plan_ocr.py`](pipeline/plan_ocr.py)):** Local macOS Vision framework extracts word bounding boxes, pairs room labels with printed dimensions (`'` / `"` / `mm`), drops `< 8 ft` mis-pairings, and skips 3D renders. Cross-checked within `2"` where Jev also read the plan.
3. **Brochures & RERA plans ([`pipeline/brochure_ocr.py`](pipeline/brochure_ocr.py)):** Same extraction over multi-page brochure PDFs and RERA building plans (capped at `"likely"` since a single sheet can hold multiple unit layouts).
4. **Jev fallback ([`pipeline/jev_reader.py`](pipeline/jev_reader.py)):** Typed multiple-choice / yes-no vision model used as a cross-check and fallback (capped at `"likely"`).

---

## Pricing & Yield Estimation

- **Listings:** Society cards display median buy prices and monthly rents per BHK from dated Magicbricks listings. Suspect typo outliers are flagged with a reason and excluded from filtering.
- **Imputed values (`~`):** Missing buy or rent values are estimated from measured **locality rental yield** (requiring at least `4` paired society+BHK samples in that locality), or `unit size × project price/sq ft`, and always show their derivation basis.
- **Exports & Context:** Cards include category ratings, review snippets, 5-year price/sq ft trends, Google Maps/directions links, and downloadable CSVs ([societies](web/public/data/ahmedabad-gandhinagar-societies.csv) · [units](web/public/data/ahmedabad-gandhinagar-units.csv) · filtered exports).

---

## Usage

### Web App

```bash
cd web
npm install
npm run dev
```

Keyboard shortcut: press `/` to search societies; toggle **Streets** or **Light** basemaps from the map controls. Query params: `?city=ahmedabad-gandhinagar`, `?map=streets`, `?map=light`, `?preset=example`, `?open=<society_id>`, `?nointro`.

### Terminal CLI

```bash
# 3–4 BHKs with every bedroom >= 11'3" x 12'3", >= 1620 sq ft, and squash court
npx github:MaYankk055/Flat-Finder- --city ahmedabad-gandhinagar --bhk 3,4 --min-bedroom "11'3x12'3" --min-sqft 1620 --amenity squash --likely

# 3 BHK rentals under ₹80k/month with swimming pool
npx github:MaYankk055/Flat-Finder- --city ahmedabad-gandhinagar --bhk 3 --max-rent 80k --amenity pool
```

### Claude MCP Connector & Skill

- **MCP endpoint:** `https://flat-finder.pages.dev/mcp` ([`web/functions/mcp.js`](web/functions/mcp.js)) — exposes `search_societies`, `breakdown`, `list_localities`, `get_society`, and `compare_societies` (up to 200 matches per call).
- **Claude Code skill:** Copy [`skills/flat-finder/SKILL.md`](skills/flat-finder/SKILL.md) into `~/.claude/skills/flat-finder/` for primary-source-first apartment verification.

---

## Rebuilding the Dataset & Running Tests

```bash
# 1. Fetch OpenStreetMap boundaries, buildings & POIs
cd pipeline
python3 osm_fetch.py ahmedabad-gandhinagar

# 2. Crawl Magicbricks project index & details
python3 mb_crawl.py list ahmedabad-gandhinagar
python3 mb_crawl.py projects ahmedabad-gandhinagar

# 3. Build web JSON, GeoJSON & CSV assets
python3 build_city.py ahmedabad-gandhinagar
```

```bash
# Python pipeline suite (41 tests)
cd pipeline && python3 -m pytest

# Web & CLI suite (34 tests)
cd web && npx vitest run --root .. cli web/src
```

---

## Project Layout

```text
flat-finder/
├── cli/          # Terminal search CLI & tests
├── data/         # City configuration (cities.json) & verified/OCR JSON records
├── pipeline/     # OSM PBF parser, Magicbricks crawler, Vision OCR, spatial & pricing builder
├── skills/       # Claude Code skill definition
└── web/          # Vite + MapLibre GL 3D UI, static datasets & Cloudflare Pages MCP endpoint
```

City bounding boxes are configured in [`data/cities.json`](data/cities.json) and represent a data-selection extent rather than statutory AUDA/GUDA boundaries. Official GujRERA API responses can be imported cleanly via `python3 pipeline/gujrera.py <response.json> --source-url <official-gujrera-url>`.

---

## Sources

- [Magicbricks](https://www.magicbricks.com/) — project pages, dated buy/rent listings, unit specs, amenities, ratings, and reviews
- [OpenStreetMap](https://www.openstreetmap.org/copyright) (ODbL) — building footprints, locality polygons, parks, transit, schools, hospitals, shopping
- [GujRERA](https://gujrera.gujarat.gov.in/), [AUDA RDP 2021](https://auda.org.in/rdp), [GUDA Development Plan 2024](https://guda.gujarat.gov.in/)
- Builder brochures and floor plan images (hand-verified or OCR-extracted with citations)
